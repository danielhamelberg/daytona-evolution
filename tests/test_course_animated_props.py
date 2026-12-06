import hashlib
import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_animated_props
from course_animated_props import encode_animated_model, from_world, rotate, to_world
from course_compile import deformation, transform_heading, transform_normal, transform_point, validate_design
from course_scene import decode_model, radius_decode, radius_encode, signed
from verify_course_animated_props import inspect_geometry


WARP = {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 1}


def placement(yaw=0x8000, anchor=None):
    anchor = anchor or [-147.5, 30, 50]
    return {"function": 0x54AC8, "original_position": anchor, "original_yaw": yaw,
            "position": transform_point(anchor, WARP), "yaw": transform_heading(yaw, anchor[2], WARP)}


@pytest.mark.parametrize("yaw", [0, 0x4000, 0x8000, 0xA321, 0xFFFF])
def test_native_yaw_coordinates_round_trip(yaw):
    local, anchor = [12.5, -17.25, 30.75], [-147.5, 30, 50]
    assert from_world(to_world(local, anchor, yaw), anchor, yaw) == pytest.approx(local)
    if yaw == 0x4000:
        assert rotate([1, 0, 0], yaw) == pytest.approx([0, 0, -1], abs=1e-12)


@pytest.mark.parametrize("yaw", [0, 0x4000, 0x8000, 0xA321])
def test_animated_vertices_and_normals_follow_world_warp_not_rigid_anchor(yaw):
    origin = [5, 2, -3]
    record = placement(yaw)
    length = math.sqrt(1 + 0.25 ** 2 + 0.5 ** 2)
    normal = [-0.25 / length, 1 / length, -0.5 / length]
    header = [64, 12, 0, 0, 0, 3840, 8486912]
    for axis, value in enumerate(normal):
        header[axis + 1] |= (round(value * 4194304) & 0xFFFFFF) << 8
    auxiliary = [round(value * 127) for value in normal]
    vertices = [{"position": [position_x + origin[0], position_x * 0.25 + position_z * 0.5 + origin[1], position_z + origin[2]],
                 "aux": auxiliary, "uv": [position_x * 10 + 300, position_z * 10 + 300]}
                for position_x, position_z in ((-20, -20), (20, -20), (20, 20), (-20, 20))]
    encoded, count = encode_animated_model([{"header": header, "vertices": vertices}], origin, record, WARP)
    vrom = b"\xff" * 0x400000 + encoded
    polygons, end = decode_model(vrom, 0x100000, origin)
    assert count == len(polygons) and count > 4 and end == len(vrom)
    for polygon in polygons:
        source_positions_z = []
        for vertex in polygon["vertices"]:
            world = to_world(vertex["position"], record["position"], record["yaw"])
            source_positions_z.append(world[2])
            source_world = [world[0] - deformation(world[2], WARP)[0], world[1], world[2]]
            local = from_world(source_world, record["original_position"], record["original_yaw"])
            position_x, position_y, position_z = [value - offset for value, offset in zip(local, origin)]
            assert -20.001 <= position_x <= 20.001 and -20.001 <= position_z <= 20.001
            assert position_y == pytest.approx(position_x * 0.25 + position_z * 0.5, abs=0.001)
            assert vertex["uv"] == pytest.approx([position_x * 10 + 300, position_z * 10 + 300], abs=0.51)
            expected = transform_normal(rotate(auxiliary, record["original_yaw"]), world[2], WARP)
            length = math.sqrt(sum(value * value for value in expected))
            expected = [value / length for value in expected]
            actual = rotate([value / 127 for value in vertex["aux"]], record["yaw"])
            assert actual == pytest.approx(expected, abs=0.008)
        original_normal = [(signed(header[axis + 1], 32) >> 8) / 4194304 for axis in range(3)]
        expected = transform_normal(rotate(original_normal, record["original_yaw"]), sum(source_positions_z) / len(source_positions_z), WARP)
        length = math.sqrt(sum(value * value for value in expected))
        expected = [value / length for value in expected]
        actual = rotate([(signed(polygon["header"][axis + 1], 32) >> 8) / 4194304 for axis in range(3)], record["yaw"])
        assert actual == pytest.approx(expected, abs=0.00002)


@pytest.fixture
def source(monkeypatch):
    crom = bytearray(0x800000)
    bank = bytearray(220)
    vrom = bytearray(b"\xff" * 0x480000)
    records = []
    for index in range(5):
        record = dict(placement(anchor=[-147.5, 30, 50 + index * 5]), record_ram=0x100 + index * 32)
        records.append(record)
        table = 0x1000 + index * 64
        struct.pack_into(">I", crom, 0x600000 + record["record_ram"] + 24, table)
        struct.pack_into(">17H", crom, 0x600000 + table - 2, 16, *([0x4000 + index] * 16))
        struct.pack_into("<I", bank, 200 + index * 4, 0x80000 + index * 10)
        struct.pack_into("<10I", bank, index * 40, 0x12, 0, 0, 0, 0, 0, 0,
                         0x1100000 + index * 32, 0x1000000, radius_encode(100) | radius_encode(70) << 16)
        offset = 0x400000 + index * 128
        struct.pack_into("<7I", vrom, offset, 64, 4, 0x40000000, 0, 0, 3840, 8486912)
        for corner, position in enumerate(((-20, 0, -20), (20, 0, -20), (20, 0, 20), (-20, 0, 20))):
            struct.pack_into("<4I", vrom, offset + 28 + corner * 16,
                             *[(round(value * 2048) & 0xFFFFFF) << 8 for value in position], 0)
    monkeypatch.setattr(course_animated_props, "compile_local_props", lambda *args: (crom, {"records": records}))
    for name, value in {"BANK_SHA256": hashlib.sha256(bank).hexdigest(), "VROM_SHA256": hashlib.sha256(vrom).hexdigest(),
                        "ROOT_TABLE": 200, "ROOT_COUNT": 5, "NODE_BLOCK": (0x80000, 0x80032, 0),
                        "ARENAS": ((0x401000, 0x410000), (0x420000, 0x480000))}.items():
        monkeypatch.setattr(course_animated_props, name, value)
    design = {"animated_meshes": {"type": "native-local-mesh-warp-v1"}, "warp": WARP}
    return bytes(crom), bytes(bank), bytes(vrom), bytes(bank), bytes(vrom), design


def test_animated_compiler_preserves_animation_lods_sources_and_blank_gaps(source):
    crom, original_bank, original_vrom, bank, vrom, design = source
    changed_bank, changed_vrom, report = course_animated_props.compile_animated_props(*source)
    assert len(report["objects"]) == 5
    allowed_bank, allowed_vrom = set(), set()
    for index, obj in enumerate(report["objects"]):
        assert len(obj["frames"]) == 16 and len(obj["models"]) == 1
        assert changed_bank[index * 40 + 38:index * 40 + 40] == bank[index * 40 + 38:index * 40 + 40]
        assert radius_decode(struct.unpack_from("<H", changed_bank, index * 40 + 36)[0]) >= 100 + obj["culling_expansion"]
        allowed_bank.update(range(index * 40 + 36, index * 40 + 38))
        for model in obj["models"]:
            for entry in model["references"]:
                assert struct.unpack_from("<I", changed_bank, entry["offset"])[0] == 0x1000000 | model["model"]
                allowed_bank.update(range(entry["offset"], entry["offset"] + 4))
            allowed_vrom.update(range(model["model"] * 4, model["model"] * 4 + model["bytes"]))
    assert report["allocated_bytes"] == len(allowed_vrom)
    assert all(offset in allowed_bank for offset, (before, after) in enumerate(zip(bank, changed_bank)) if before != after)
    assert all(offset in allowed_vrom for offset, (before, after) in enumerate(zip(vrom, changed_vrom)) if before != after)


def test_animated_compiler_guards_sources_nodes_and_arenas(source, monkeypatch):
    for argument, offset, message in ((1, 0, "verified original"), (2, 0, "verified original"),
                                      (3, 0, "node was already"), (3, 28, "reference was already"),
                                      (4, 0x400000, "source mesh"), (4, 0x401000, "not blank")):
        changed = list(source)
        data = bytearray(changed[argument])
        data[offset] ^= 1
        changed[argument] = data
        with pytest.raises(ValueError, match=message):
            course_animated_props.compile_animated_props(*changed)
    monkeypatch.setattr(course_animated_props, "ARENAS", ((0x401000, 0x401004),))
    with pytest.raises(ValueError, match="exceed"):
        course_animated_props.compile_animated_props(*source)


def test_animated_allocator_skips_tail_that_cannot_hold_a_complete_model(source, monkeypatch):
    monkeypatch.setattr(course_animated_props, "ARENAS", ((0x401000, 0x40101C), (0x420000, 0x480000)))
    _, vrom, report = course_animated_props.compile_animated_props(*source)
    assert report["arenas"][0]["used_bytes"] == 0
    assert report["arenas"][1]["used_bytes"] == report["allocated_bytes"] > 0
    assert vrom[0x401000:0x420000] == source[4][0x401000:0x420000]


def test_geometry_audit_rejects_misplaced_vertices_and_invalid_allocations(source):
    _, vrom, report = course_animated_props.compile_animated_props(*source)
    audit = inspect_geometry(source[2], vrom, report, WARP)
    assert audit["models"] == 5 and audit["vertices"] > 100
    assert audit["maximum_world_quantization_distance"] < 0.0005
    model = report["objects"][0]["models"][0]
    offset = model["model"] * 4 + 28
    changed = bytearray(vrom)
    coordinate = struct.unpack_from("<I", changed, offset)[0]
    struct.pack_into("<I", changed, offset, (coordinate + (2048 << 8)) & 0xFFFFFFFF)
    with pytest.raises(ValueError, match="authored world deformation"):
        inspect_geometry(source[2], changed, report, WARP)
    model["bytes"] += 4
    with pytest.raises(ValueError, match="allocation length"):
        inspect_geometry(source[2], vrom, report, WARP)


def test_animated_policy_requires_verified_local_placement():
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1, "warp": WARP,
              "animated_meshes": {"type": "native-local-mesh-warp-v1"}, "local_props": {"type": "native-rigid-props-v1"}}
    validate_design(design)
    for changed in (dict(design, animated_meshes=None), dict(design, local_props=None)):
        with pytest.raises(ValueError):
            validate_design(changed)
