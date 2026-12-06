import hashlib
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_props
from course_compile import deformation
from course_scene import decode_model, inspect_scene, radius_decode, radius_encode


@pytest.fixture
def source(monkeypatch):
    crom = bytearray(1024)
    struct.pack_into(">4H", crom, 0, 0x4000, 7, 65535, 65535)
    bank = bytearray(208)
    struct.pack_into("<10I", bank, 0, 0x1A, 0, 0, 0x1000, 0, 0, 0, 0x108000A, 0x1000000, 0)
    struct.pack_into("<3f", bank, 16, 10, 0, 50)
    struct.pack_into("<2H", bank, 36, radius_encode(200), radius_encode(200))
    struct.pack_into("<4I", bank, 40, 0x1100000, 0x100000, 0x100000, 0x1100000)
    struct.pack_into("<I", bank, 200, 0x2080000)
    vrom = bytearray(b"\xff" * 0x410000)
    struct.pack_into("<7I", vrom, 0x400000, 0x40, 15, 0x40000000, 0, 0, 3840, 8486912)
    for index, position in enumerate(((-20, 0, -50), (-10, 0, -50), (-10, 0, 150), (-20, 0, 150))):
        struct.pack_into("<4I", vrom, 0x40001C + index * 16,
                         *[((int(value * 2048) & 0xFFFFFF) << 8) | (127 if axis == 1 else 0)
                           for axis, value in enumerate(position)], 0)
    constants = {"CROM_SHA256": hashlib.sha256(crom).hexdigest(), "ROOT_TABLE": 200, "ROOT_COUNT": 1,
                 "NODE_BLOCK": (0x80000, 0x8000E, 0), "BANK_START": 0, "BANK_END": len(bank),
                 "BANK_SHA256": hashlib.sha256(bank).hexdigest(), "VROM_START": 0x400000, "VROM_END": 0x40005C,
                 "VROM_SHA256": hashlib.sha256(vrom[0x400000:0x40005C]).hexdigest(), "DRAW_LISTS": (0,),
                 "MODEL_ARENA_START": 0x400100, "MODEL_ARENA_END": len(vrom)}
    for name, value in constants.items():
        monkeypatch.setattr(course_props, name, value)
    design = {"game": "daytona2", "course": 1, "world_props": {"type": "native-world-props-v1"},
              "warp": {"start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 1}}
    return bytes(crom), bytes(bank), bytes(vrom), design, 0x400100


def test_shared_lod_models_are_not_misread_as_child_nodes(source):
    _, bank, _, _, _ = source
    nodes, models = inspect_scene(bank, [0x80000], course_props.NODE_BLOCK)
    assert len(nodes) == 1 and len(models) == 1
    assert len(models[0x100000]["references"]) == 4
    assert models[0x100000]["world"] == (10, 0, 50)


def test_node_lod_type_comes_from_parent_not_entry_selection_bit(source):
    _, bank, _, _, _ = source
    changed = bytearray(bank)
    struct.pack_into("<I", changed, 12, 0x20001000)
    struct.pack_into("<4I", changed, 40, 0x108000E, 0x8000E, 0x8000E, 0x108000E)
    struct.pack_into("<10I", changed, 56, 0x12, 0, 0, 0, 0, 0, 0, 0x1100000, 0x1000000, 0)
    nodes, models = inspect_scene(changed, [0x80000], (0x80000, 0x80018, 0))
    assert len(nodes) == 2 and list(models) == [0x100000]
    assert models[0x100000]["world"] == (10, 0, 50)


def test_shared_models_with_different_world_poses_are_rejected(source):
    _, bank, _, _, _ = source
    changed = bytearray(bank)
    struct.pack_into("<I", changed, 12, 0x20001000)
    struct.pack_into("<4I", changed, 40, 0x108000E, 0x1080018, 0x108000E, 0x1080018)
    for offset in (56, 96):
        struct.pack_into("<10I", changed, offset, 0x12, 0, 0, 0, 0, 0, 0, 0x1100000, 0x1000000, 0)
    struct.pack_into("<f", changed, 112, 1)
    with pytest.raises(ValueError, match="incompatible world transforms"):
        inspect_scene(changed, [0x80000], (0x80000, 0x80022, 0))


def test_props_transform_world_vertices_and_preserve_lod_selection(source):
    _, bank, vrom, design, arena = source
    changed_bank, changed_vrom, report = course_props.compile_props(*source)
    assert len(report["models"]) == 1
    model = report["models"][0]
    assert model["polygons"] > 40
    for index, original in enumerate(struct.unpack_from("<4I", bank, 40)):
        current = struct.unpack_from("<I", changed_bank, 40 + index * 4)[0]
        assert current & 0xFFFFFF == model["model"]
        assert current & 0xFF000000 == original & 0xFF000000
    assert changed_bank[:36] == bank[:36]
    assert changed_bank[38:40] == bank[38:40]
    assert changed_bank[56:] == bank[56:]
    assert radius_decode(struct.unpack_from("<H", changed_bank, 36)[0]) >= 222
    polygons, end = decode_model(changed_vrom, model["model"], model["world_origin"])
    for polygon in polygons:
        for vertex in polygon["vertices"]:
            position_x, position_y, position_z = vertex["position"]
            offset = deformation(position_z, design["warp"])[0]
            assert -10.001 <= position_x - offset <= 0.001
            assert position_y == 0 and 0 <= position_z <= 200
    assert end == arena + report["allocated_bytes"]
    assert changed_vrom[:arena] == vrom[:arena] and changed_vrom[end:] == vrom[end:]


def test_identity_and_nonintersecting_props_leave_bytes_unchanged(source):
    crom, bank, vrom, design, arena = source
    for warp in (dict(design["warp"], amplitude=0), dict(design["warp"], start_z=250, end_z=450)):
        changed_bank, changed_vrom, report = course_props.compile_props(crom, bank, vrom, dict(design, warp=warp), arena)
        assert changed_bank == bank and changed_vrom == vrom
        assert report["allocated_bytes"] == 0


def test_props_reject_bad_sources_scope_and_arena(source):
    crom, bank, vrom, design, arena = source
    for changed in (dict(design, course=2), dict(design, world_props={"type": "unknown"})):
        with pytest.raises(ValueError, match="design"):
            course_props.compile_props(crom, bank, vrom, changed, arena)
    with pytest.raises(ValueError, match="verified"):
        course_props.compile_props(bytes([1]) + crom[1:], bank, vrom, design, arena)
    with pytest.raises(ValueError, match="allocation"):
        course_props.compile_props(crom, bank, vrom, design, arena + 1)
    with pytest.raises(ValueError, match="blank VROM"):
        course_props.compile_props(crom, bank, vrom, design, len(vrom) - 4)
    occupied = vrom[:arena] + bytes([0]) + vrom[arena + 1:]
    with pytest.raises(ValueError, match="blank VROM"):
        course_props.compile_props(crom, bank, occupied, design, arena)


def test_props_draw_lists_fail_closed_on_invalid_nodes(source):
    crom, bank, _, _, _ = source
    altered = bytearray(crom)
    struct.pack_into(">H", altered, 0, 0x4001)
    with pytest.raises(ValueError, match="unsupported node"):
        course_props.world_roots(altered, bank)
    struct.pack_into(">H", altered, 0, 1)
    with pytest.raises(ValueError, match="unsupported node"):
        course_props.world_roots(altered, bank)
