import hashlib
import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_local_props
from course_compile import deformation, validate_design
from verify_course_local_props import inspect_objects


@pytest.fixture
def source(monkeypatch):
    original = bytearray(0x800000)
    for index in range(8):
        offset = course_local_props.LIST_START + index * 32
        struct.pack_into(">BBHI3f3I", original, offset, 0, index * 20, 0x8000, 0,
                         -147.5, 30, -14 if index == 0 else 40 + index * 9,
                         0x54AC8 if index < 5 else 0x57868, 0xC095E, index)
    struct.pack_into(">I", original, course_local_props.LIST_END, 0xFFFFFFFF)
    monkeypatch.setattr(course_local_props, "CROM_SHA256", hashlib.sha256(original).hexdigest())
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1,
              "warp": {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170,
                       "amplitude": 22, "speed_factor": 1}, "local_props": {"type": "native-rigid-props-v1"}}
    return bytes(original), design


def test_local_placement_changes_only_position_and_yaw(source):
    original, design = source
    changed, report = course_local_props.compile_local_props(original, original, design)
    assert len(report["records"]) == 8 and report["changed_records"] == 7
    allowed = set()
    for record in report["records"]:
        offset = record["record_ram"] + 0x600000
        allowed.update(range(offset + 2, offset + 4))
        allowed.update(range(offset + 8, offset + 20))
        displacement, derivative, _ = deformation(record["position"][2], design["warp"])
        assert record["position"][0] == pytest.approx(-147.5 + displacement, abs=1e-5)
        assert record["position"][1:] == record["original_position"][1:]
        angle = record["yaw"] * math.tau / 65536
        expected = math.atan2(-derivative, -1) % math.tau
        assert abs((angle - expected + math.pi) % math.tau - math.pi) <= math.pi / 65536
        assert struct.unpack_from(">H", changed, offset + 2)[0] == record["yaw"]
        assert list(struct.unpack_from(">3f", changed, offset + 8)) == record["position"]
    assert all(offset in allowed for offset, (before, after) in enumerate(zip(original, changed)) if before != after)


def test_identity_and_disjoint_warps_preserve_objects(source):
    original, design = source
    for warp in (dict(design["warp"], amplitude=0), dict(design["warp"], start_z=250, end_z=450)):
        changed, report = course_local_props.compile_local_props(original, original, dict(design, warp=warp))
        assert changed == original and report["changed_records"] == 0


def test_existing_course_changes_outside_object_regions_are_preserved(source):
    original, design = source
    compiled = bytearray(original)
    compiled[0x372FF0] = 123
    changed, _ = course_local_props.compile_local_props(original, compiled, design)
    assert changed[0x372FF0] == 123


def test_unknown_source_and_prechanged_native_regions_are_rejected(source):
    original, design = source
    with pytest.raises(ValueError, match="verified BOTE"):
        course_local_props.compile_local_props(bytes(100), original, design)
    changed = bytearray(original)
    changed[0] ^= 1
    with pytest.raises(ValueError, match="verified BOTE"):
        course_local_props.compile_local_props(changed, original, design)
    for offset in (course_local_props.LIST_START, course_local_props.LIST_END,
                   *(start for start, _ in course_local_props.CODE_RANGES)):
        changed = bytearray(original)
        changed[offset] ^= 1
        with pytest.raises(ValueError, match="already changed"):
            course_local_props.compile_local_props(original, changed, design)


@pytest.mark.parametrize("field,value,message", [(0, 1, "flags"), (4, 1, "flags"),
                                                (21, 0, "counts"), (32 * 119, 0, "terminator")])
def test_loader_layout_guards(source, monkeypatch, field, value, message):
    original, design = source
    changed = bytearray(original)
    changed[course_local_props.LIST_START + field] = value
    monkeypatch.setattr(course_local_props, "CROM_SHA256", hashlib.sha256(changed).hexdigest())
    with pytest.raises(ValueError, match=message):
        course_local_props.compile_local_props(changed, changed, design)


def test_local_policy_is_explicit(source):
    original, design = source
    validate_design(design)
    for policy in (None, {}, {"type": "all-objects"}, {"type": "native-rigid-props-v1", "all": True}):
        with pytest.raises(ValueError, match="local-prop"):
            validate_design(dict(design, local_props=policy))
        with pytest.raises(ValueError, match="local-prop"):
            course_local_props.compile_local_props(original, original, dict(design, local_props=policy))


@pytest.fixture
def snapshots(source):
    original, design = source
    _, report = course_local_props.compile_local_props(original, original, design)
    before = bytearray(0x800000)
    head = 0x538F00
    struct.pack_into(">I", before, 0x1058C4, head)
    for index in range(119):
        struct.pack_into(">I", before, head + index * 128 + 8, 128)
    for record in report["records"]:
        index = (record["record_ram"] - (course_local_props.LIST_START - 0x600000)) // 32
        address = head + index * 128
        struct.pack_into(">H", before, address + 6, 12 + index)
        struct.pack_into(">I", before, address + 12, {0x54AC8: 0x54B38, 0x57868: 0x578A0}[record["function"]])
        struct.pack_into(">3f", before, address + 28, *record["original_position"])
        struct.pack_into(">H", before, address + 42, record["original_yaw"])
    after = bytearray(before)
    for record in report["records"]:
        index = (record["record_ram"] - (course_local_props.LIST_START - 0x600000)) // 32
        address = head + index * 128
        struct.pack_into(">3f", after, address + 28, *record["position"])
        struct.pack_into(">H", after, address + 42, record["yaw"])
    return bytes(before), bytes(after), report["records"]


def test_native_audit_accepts_only_expected_poses(snapshots):
    report = inspect_objects(*snapshots)
    assert len(report) == 8
    assert [entry["animation_frame"] for entry in report] == list(range(12, 20))


@pytest.mark.parametrize("offset", [6, 8, 12, 20, 28, 42, 127, 118 * 128 + 6])
def test_native_audit_rejects_animation_code_pose_and_unselected_object_changes(snapshots, offset):
    before, after, records = snapshots
    changed = bytearray(after)
    changed[0x538F00 + offset] ^= 1
    with pytest.raises(ValueError, match="expected pose"):
        inspect_objects(before, changed, records)


def test_native_audit_rejects_invalid_snapshots_and_source_objects(snapshots):
    before, after, records = snapshots
    with pytest.raises(ValueError, match="complete"):
        inspect_objects(before[:-1], after, records)
    with pytest.raises(ValueError, match="eight distinct"):
        inspect_objects(before, after, records[:-1])
    for offset in (0x538F00 + 12, 0x538F00 + 28, 0x538F00 + 42):
        changed = bytearray(before)
        changed[offset] ^= 1
        with pytest.raises(ValueError, match="Reference object"):
            inspect_objects(changed, after, records)
    changed = bytearray(before)
    struct.pack_into(">I", changed, 0x538F00 + 8, 0)
    with pytest.raises(ValueError, match="stride"):
        inspect_objects(changed, after, records)
    changed = bytearray(after)
    struct.pack_into(">I", changed, 0x1058C4, 0x7FFFF0)
    with pytest.raises(ValueError, match="pool moved"):
        inspect_objects(before, changed, records)
    with pytest.raises(ValueError, match="outside valid RAM"):
        inspect_objects(changed, changed, records)
