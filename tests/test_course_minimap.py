import hashlib
import math
import struct
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_minimap
from course_compile import deformation
from course_scene import decode_model, radius_decode, radius_encode
from verify_course_minimap import compare_images


@pytest.fixture
def source(monkeypatch):
    bank = bytearray(80)
    struct.pack_into("<3f", bank, 16, 10, 0, 30)
    struct.pack_into("<3f", bank, 56, 5, 0, 20)
    struct.pack_into("<I", bank, 68, 0x1100000)
    for offset in (36, 76):
        struct.pack_into("<2H", bank, offset, radius_encode(200), radius_encode(200))
    vrom = bytearray(b"\xff" * 0x410000)
    struct.pack_into("<7I", vrom, 0x400000, 0x40, 15, 0x40000000, 0, 0, 3840, 8486912)
    for index, position in enumerate(((-20, 0, -50), (-10, 0, -50), (-10, 0, 150), (-20, 0, 150))):
        struct.pack_into("<4I", vrom, 0x40001C + index * 16,
                         *[((int(value * 2048) & 0xFFFFFF) << 8) | (127 if axis == 1 else 0)
                           for axis, value in enumerate(position)], 0)
    constants = {"ROOT_OFFSET": 0, "NODES_END": 80, "MODEL_START": 0x400000, "MODEL_END": 0x40005C,
                 "PARTS": ((40, 0x100000),), "MODEL_ARENA_START": 0x400100, "MODEL_ARENA_END": len(vrom),
                 "NODES_SHA256": hashlib.sha256(bank).hexdigest(),
                 "MODELS_SHA256": hashlib.sha256(vrom[0x400000:0x40005C]).hexdigest()}
    for key, value in constants.items():
        monkeypatch.setattr(course_minimap, key, value)
    design = {"game": "daytona2", "course": 1, "minimap": {"type": "native-road-warp-v1"},
              "warp": {"start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 1}}
    return bytes(bank), bytes(vrom), design, 0x400100


def test_native_map_uses_composed_world_origin_and_road_warp(source):
    bank, vrom, design, arena = source
    changed_bank, changed_vrom, report = course_minimap.compile_minimap(*source)
    model = report["models"][0]
    assert model["world_origin"] == (15, 0, 50)
    assert model["polygons"] > 40
    polygons, end = decode_model(changed_vrom, model["model"], model["world_origin"])
    assert end == arena + report["allocated_bytes"]
    displacements = []
    for polygon in polygons:
        for vertex in polygon["vertices"]:
            position_x, position_y, position_z = vertex["position"]
            offset = deformation(position_z, design["warp"])[0]
            assert -5.001 <= position_x - offset <= 5.001
            assert position_y == 0
            assert 0 <= position_z <= 200
            displacements.append(offset)
    assert max(displacements) > 21.9 and min(displacements) < -21.9
    allowed = set(range(36, 40)) | set(range(68, 80))
    assert all(original == changed or index in allowed for index, (original, changed) in enumerate(zip(bank, changed_bank)))
    assert changed_vrom[:arena] == vrom[:arena]
    assert changed_vrom[end:] == vrom[end:]
    assert struct.unpack_from("<I", changed_bank, 68)[0] == 0x1000000 | model["model"]
    radius = radius_decode(struct.unpack_from("<H", changed_bank, 76)[0])
    assert radius >= 222
    assert all(math.dist(vertex["position"], model["world_origin"]) < radius
               for polygon in polygons for vertex in polygon["vertices"])


def test_minimap_refuses_unknown_sources_and_occupied_arena(source):
    bank, vrom, design, arena = source
    for changed_bank, changed_vrom in ((bytes([1]) + bank[1:], vrom),
                                       (bank, vrom[:0x400000] + bytes([1]) + vrom[0x400001:])):
        with pytest.raises(ValueError, match="verified original"):
            course_minimap.compile_minimap(changed_bank, changed_vrom, design, arena)
    occupied = vrom[:arena] + b"\x00" + vrom[arena + 1:]
    with pytest.raises(ValueError, match="blank arena"):
        course_minimap.compile_minimap(bank, occupied, design, arena)


def test_minimap_rejects_bad_scope_policy_and_allocation(source):
    bank, vrom, design, arena = source
    for change in ({"game": "dayto2pe"}, {"course": 2}, {"minimap": {"type": "unknown"}}):
        with pytest.raises(ValueError):
            course_minimap.compile_minimap(bank, vrom, dict(design, **change), arena)
    for bad_arena in (True, arena - 4, arena + 1, len(vrom), 1.5):
        with pytest.raises(ValueError, match="allocation arena"):
            course_minimap.compile_minimap(bank, vrom, design, bad_arena)
    with pytest.raises(ValueError, match="blank arena"):
        course_minimap.compile_minimap(bank, vrom, design, len(vrom) - 4)


def test_zero_warp_preserves_native_map_coordinates_and_radii(source):
    bank, vrom, design, arena = source
    design["warp"]["amplitude"] = 0
    changed_bank, changed_vrom, report = course_minimap.compile_minimap(*source)
    model = report["models"][0]
    polygons, _ = decode_model(changed_vrom, model["model"], model["world_origin"])
    assert all(-5 <= vertex["position"][0] <= 5 for polygon in polygons for vertex in polygon["vertices"])
    assert changed_bank[:68] == bank[:68]
    assert changed_bank[72:] == bank[72:]


def test_screenshot_isolation_rejects_changes_outside_minimap():
    original = Image.new("RGB", (992, 768))
    changed = original.copy()
    assert compare_images(original, changed)["changed_bounds"] is None
    changed.putpixel((700, 500), (255, 0, 0))
    assert compare_images(original, changed)["within_minimap_region"]
    changed.putpixel((400, 500), (255, 0, 0))
    assert not compare_images(original, changed)["within_minimap_region"]
    with pytest.raises(ValueError, match="matching 2x"):
        compare_images(original, Image.new("RGB", (496, 384)))
