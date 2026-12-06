import hashlib
import csv
import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_wrecks
from course_compile import validate_design
from course_wrecks import map_surface_pose
from verify_course_wrecks import inspect_controllers, observe_spawns


ORIGINAL = [[0, 0, 0], [10, 0, 0], [10, 0, 100], [0, 0, 100]]
CHANGED = [[point[0] + point[2] * 0.2, point[1], point[2]] for point in ORIGINAL]


@pytest.mark.parametrize("yaw", [0, 8192, 16384, 32768, 51184, 65535])
def test_surface_pose_preserves_native_quad_coordinates_and_heading(yaw):
    position, heading = map_surface_pose([3, -0.1, 50], yaw, ORIGINAL, CHANGED)
    assert position == pytest.approx([13, -0.1, 50])
    angle = yaw * math.tau / 65536
    expected = math.atan2(math.sin(angle) + 0.2 * math.cos(angle), math.cos(angle)) % math.tau
    actual = heading * math.tau / 65536
    assert abs((actual - expected + math.pi) % math.tau - math.pi) <= math.pi / 65536


def test_surface_mapping_handles_near_boundary_without_crossing_it():
    position, _ = map_surface_pose([0.0001, 0, 99.999], 0, ORIGINAL, CHANGED)
    assert position[0] > position[2] * 0.2
    assert map_surface_pose([3, 0, 50], 1234, ORIGINAL, ORIGINAL) == ([3, 0, 50], 1234)
    with pytest.raises(ValueError, match="outside"):
        map_surface_pose([-1, 0, 50], 0, ORIGINAL, CHANGED)
    with pytest.raises(ValueError, match="four-corner"):
        map_surface_pose([3, 0, 50], 0, ORIGINAL[:3] + [ORIGINAL[2]], CHANGED)
    with pytest.raises(ValueError, match="collapses"):
        map_surface_pose([3, 0, 50], 0, ORIGINAL, [[0, 0, 0]] * 4)


@pytest.fixture
def source(monkeypatch):
    original = bytearray(0x800000)
    surface_ids = set()
    for controller, descriptor, table, controller_surface, surfaces in course_wrecks.GROUPS:
        struct.pack_into(">3f2I", original, 0x600000 + controller + 8, 3, 0, 50, 0x5C110, descriptor)
        struct.pack_into(">I", original, 0x600000 + descriptor + 4, table)
        for index in range(2):
            struct.pack_into(">3f4H", original, 0x600000 + table + index * 20,
                             3 + index, 0, 50 + index, 0, 32768, 0, 23 + index)
        struct.pack_into(">H", original, 0x600000 + table + 58, 65535)
        surface_ids.update((controller_surface, *surfaces))
    monkeypatch.setattr(course_wrecks, "CROM_SHA256", hashlib.sha256(original).hexdigest())
    old_course = {"surfaces": {surface: {"vertices": ORIGINAL} for surface in surface_ids}}
    new_course = {"surfaces": {surface: {"vertices": CHANGED} for surface in surface_ids}}
    monkeypatch.setattr(course_wrecks, "decode_course", lambda data, *args: new_course if data[0] else old_course)
    compiled = bytearray(original)
    compiled[0] = 1
    design = {"game": "daytona2", "course": 1, "wrecks": {"type": "native-surface-wrecks-v1"}}
    return bytes(original), bytes(compiled), design


def test_wreck_compiler_changes_only_authored_positions_and_yaw(source):
    original, compiled, design = source
    changed, report = course_wrecks.compile_wrecks(*source)
    assert len(report["groups"]) == 3 and changed[0] == 1
    allowed = set()
    for group in report["groups"]:
        for record in group["records"]:
            offset = record["position_ram"] + 0x600000
            allowed.update(range(offset, offset + 12))
            assert list(struct.unpack_from(">3f", changed, offset)) == record["position"]
            assert record["position"][0] == pytest.approx(record["original_position"][0] + 0.2 * record["original_position"][2])
            if record["kind"] == "wreck":
                allowed.update(range(offset + 14, offset + 16))
                assert struct.unpack_from(">H", changed, offset + 14)[0] == record["yaw"]
    assert all(offset in allowed for offset, (before, after) in enumerate(zip(compiled, changed)) if before != after)
    unchanged, _ = course_wrecks.compile_wrecks(original, original, design)
    assert unchanged == original


def test_wreck_compiler_rejects_unknown_source_and_modified_code_tables(source):
    original, compiled, design = source
    with pytest.raises(ValueError, match="verified BOTE"):
        course_wrecks.compile_wrecks(bytes(10), compiled, design)
    for start, _ in course_wrecks.GUARDED_RANGES:
        changed = bytearray(compiled)
        changed[start] ^= 1
        with pytest.raises(ValueError, match="already changed"):
            course_wrecks.compile_wrecks(original, changed, design)


@pytest.mark.parametrize("offset,message", [(0x6BB6DC + 20, "controller descriptor"),
                                           (0x6C15AC + 4, "spawn table"), (0x6C160C + 12, "non-level"),
                                           (0x6C160C + 58, "terminator")])
def test_wreck_layout_guards(source, monkeypatch, offset, message):
    original, compiled, design = source
    changed_original, changed_compiled = bytearray(original), bytearray(compiled)
    changed_original[offset] ^= 1
    changed_compiled[offset] ^= 1
    monkeypatch.setattr(course_wrecks, "CROM_SHA256", hashlib.sha256(changed_original).hexdigest())
    with pytest.raises(ValueError, match=message):
        course_wrecks.compile_wrecks(changed_original, changed_compiled, design)


def test_wreck_policy_is_explicit():
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1,
              "warp": {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 1},
              "wrecks": {"type": "native-surface-wrecks-v1"}}
    validate_design(design)
    for policy in (None, {}, {"type": "disable-wrecks"}, {"type": "native-surface-wrecks-v1", "skip": True}):
        with pytest.raises(ValueError, match="wreck policy"):
            validate_design(dict(design, wrecks=policy))


def test_native_controller_audit_rejects_pose_and_unrelated_state_changes(source):
    _, report = course_wrecks.compile_wrecks(*source)
    before = bytearray(0x800000)
    head = 0x538F00
    struct.pack_into(">I", before, 0x1058C4, head)
    for index in range(119):
        struct.pack_into(">I", before, head + index * 128 + 8, 128)
    for group in report["groups"]:
        address = head + (group["controller_ram"] - 0xBA8DC) // 32 * 128
        struct.pack_into(">3f", before, address + 28, *group["records"][0]["original_position"])
        struct.pack_into(">I", before, address + 12, 0x5C110)
    after = bytearray(before)
    for group in report["groups"]:
        address = head + (group["controller_ram"] - 0xBA8DC) // 32 * 128
        struct.pack_into(">3f", after, address + 28, *group["records"][0]["position"])
    audited = inspect_controllers(before, after, report["groups"])
    assert len(audited) == 3 and all(record["task"] == 0x5C110 for record in audited)
    for offset in (head + 112 * 128 + 28, head + 112 * 128 + 0x72, head + 12):
        changed = bytearray(after)
        changed[offset] ^= 1
        with pytest.raises(ValueError, match="expected controller placement"):
            inspect_controllers(before, changed, report["groups"])
    with pytest.raises(ValueError, match="full native"):
        inspect_controllers(before[:-1], after, report["groups"])
    with pytest.raises(ValueError, match="Unexpected native wreck controllers"):
        inspect_controllers(before, after, report["groups"][:2])


def test_spawn_observation_distinguishes_native_tasks_players_and_positions(tmp_path):
    trace = tmp_path / "cars.csv"
    fields = ["slot", "task", "address", "frame", "x", "z"]
    base = {"slot": 0, "task": 0x28834, "address": 0x502080, "frame": 100, "x": 12.5, "z": 50}
    with trace.open("w") as output:
        writer = csv.DictWriter(output, fieldnames=fields)
        writer.writeheader()
        writer.writerows([dict(base, task=0x28A7C, frame=10), dict(base, slot=-1, frame=20),
                          dict(base, x=12.6, frame=30), base, dict(base, frame=106)])
    records = [{"kind": "wreck", "position": [12.5, 0, 50], "position_ram": 0xC160C}]
    assert observe_spawns(trace, records) == [{"table_record": 0xC160C, "car": 0x502080, "first_frame": 100}]
