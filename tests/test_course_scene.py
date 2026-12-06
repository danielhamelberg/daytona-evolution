import zipfile
import zlib
import hashlib
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_scene
from package_course import disassemble_chip, package
from audit_course_scene import height_at


def test_host_stream_triangle_grid_uses_external_geometry_and_rejects_missing_models(monkeypatch):
    import audit_course_scene
    address = 0x508010
    monkeypatch.setattr(audit_course_scene, "inspect_scene", lambda bank: ({}, {address: {"world": (0, 0, 0)}}))
    stream = struct.pack("<19I", 0, 4, 0, 0, 0, 0, 0x800000,
                         0, 0, 0, 0, 2048 << 8, 0, 0, 0, 0, 0, 2048 << 8, 0)
    grid = audit_course_scene.triangle_grid(b"", b"", {address: stream})
    assert len(grid[(0, 0)]) == 1
    assert height_at(grid[(0, 0)][0], (0.25, 0, 0.25)) == 0
    with pytest.raises(ValueError, match="Missing host model"):
        audit_course_scene.triangle_grid(b"", b"", {})
    discarded = bytearray(stream)
    struct.pack_into("<I", discarded, 0, 0x300)
    assert not audit_course_scene.triangle_grid(b"", b"", {address: discarded})


def vertex(position, texture=(0, 0)):
    return {"position": list(position), "aux": [0, 127, 0], "uv": list(texture)}


@pytest.fixture
def warp():
    return {"start_z": -10.0, "end_z": 170.0, "amplitude": 22.0, "speed_factor": 0.55}


@pytest.fixture
def road():
    return [vertex((-170, 0, -30), (0, 0)), vertex((-148, 0, -30), (64, 0)),
            vertex((-148, 0, 190), (64, 640)), vertex((-170, 0, 190), (0, 640))]


def test_subdivision_preserves_area_and_interpolates_uv(road, warp):
    pieces = course_scene.subdivide(road, warp)
    assert len(pieces) > 40
    area = 0
    for piece in pieces:
        area += abs(sum(first["position"][0] * second["position"][2] - second["position"][0] * first["position"][2]
                        for first, second in zip(piece, piece[1:] + piece[:1]))) / 2
        for point in piece:
            assert point["uv"][1] == pytest.approx((point["position"][2] + 30) * 640 / 220)
        midpoint = sum(point["position"][2] for point in piece) / len(piece)
        if -10 < midpoint < 170:
            assert max(point["position"][2] for point in piece) - min(point["position"][2] for point in piece) <= 4.000001
    assert area == pytest.approx(22 * 220)


def test_clip_exact_boundary_has_no_duplicate_vertices(road):
    result = course_scene.clip_polygon(road, -30, True)
    assert result == road
    assert course_scene.clip_polygon(road, -31, False) == []


def test_native_polygon_roundtrip_and_closed_terminator(road, warp):
    header = [0x40, 0x4000000C, 0, 0, 0xFFFFFF00, 0, 0x800400]
    encoded, count = course_scene.encode_model([{"header": header, "vertices": road}], [0, 0, 0], warp)
    data = bytes(0x400000) + encoded
    polygons, end = course_scene.decode_model(data, 0x100000, (0, 0, 0))
    assert len(polygons) == count
    assert end == len(data)
    assert all(not polygon["header"][0] & 15 for polygon in polygons)
    assert not any(polygon["header"][1] & 4 for polygon in polygons[:-1])
    assert polygons[-1]["header"][1] & 4
    positions = [point["position"] for polygon in polygons for point in polygon["vertices"]]
    assert min(point[0] for point in positions) < -190
    assert max(point[0] for point in positions) > -128


def test_undefined_shared_vertex_rejected():
    data = bytearray(0x400000 + 28)
    struct.pack_into("<7I", data, 0x400000, 1, 4, 0, 0, 0, 0, 1)
    with pytest.raises(ValueError, match="undefined"):
        course_scene.decode_model(data, 0x100000, (0, 0, 0))


def test_scene_uses_actual_hierarchy_origin_when_warp_moves_zero(monkeypatch, warp):
    bank = bytearray(0x608A0C + 80)
    struct.pack_into("<817I", bank, 0x607D40, *([course_scene.NODE_START] * 817))
    struct.pack_into("<10I", bank, 0x608A0C, 0x12, 0, 0, 0, 0, 0, 0,
                     course_scene.NODE_START + 10, 0, 0)
    struct.pack_into("<3f", bank, 0x608A0C + 16, 0, 0, 20)
    struct.pack_into("<10I", bank, 0x608A0C + 40, 2, 0, 0, 0, 0, 0, 0, 0x1100000, 0, 0)
    vrom = bytearray(b"\xff" * 0x401000)
    struct.pack_into("<7I", vrom, 0x400000, 0, 4, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400)
    for index, position in enumerate(((0, 0, 0), (4, 0, 0), (0, 0, 4))):
        struct.pack_into("<4I", vrom, 0x40001C + index * 16,
                         *[int(value * 2048) << 8 for value in position], 0)
    monkeypatch.setattr(course_scene, "MODEL_ARENA_START", 0x400100)
    monkeypatch.setattr(course_scene, "MODEL_ARENA_END", 0x401000)
    monkeypatch.setattr(course_scene, "BANK_SHA256", hashlib.sha256(bank).hexdigest())
    monkeypatch.setattr(course_scene, "VROM_SHA256", hashlib.sha256(vrom).hexdigest())
    changed_bank, changed_vrom, report = course_scene.compile_scene(bank, vrom, {"warp": warp})
    _, models = course_scene.inspect_scene(changed_bank)
    address, model = next(iter(models.items()))
    assert model["world"] == tuple(report["models_relocated"][0]["new_origin"])
    assert abs(model["world"][0] - course_scene.transform_point([0, 0, 20], warp)[0]) > 0.8
    original, _ = course_scene.decode_model(vrom, 0x100000, (0, 0, 20))
    expected = [course_scene.transform_point(point["position"], warp)
                for piece in course_scene.tessellate_polygon(original[0], warp) for point in piece]
    decoded, _ = course_scene.decode_model(changed_vrom, address, model["world"])
    actual = [point["position"] for polygon in decoded for point in polygon["vertices"]]
    assert len(actual) == len(expected)
    for first, second in zip(actual, expected):
        assert first == pytest.approx(second, abs=1 / 2048)


@pytest.mark.parametrize("value", [0.001, 0.5, 1.0, 2.0, 22.0, 100.0, 812.5, 10000.0])
def test_native_radius_rounds_outward(value):
    recovered = course_scene.radius_decode(course_scene.radius_encode(value))
    assert recovered >= value
    assert recovered <= value * 1.001


@pytest.mark.parametrize("swap", [False, True])
def test_chip_lane_roundtrip(swap):
    original = bytes(range(20))
    image = bytearray(80)
    for index in range(10):
        word = original[index * 2:index * 2 + 2]
        image[index * 8 + 4:index * 8 + 6] = word[::-1] if swap else word
    assert disassemble_chip(image, 4, 8, 2, len(original), swap) == original


def test_chip_out_of_bounds_rejected():
    with pytest.raises(ValueError, match="beyond"):
        disassemble_chip(bytes(8), 4, 8, 2, 20, False)


def test_triangle_height_rejects_outside_and_vertical_faces():
    triangle = [[0, 0, 0], [1, 1, 0], [0, 0, 1]]
    assert height_at(triangle, [0.25, 99, 0.25]) == pytest.approx(0.25)
    assert height_at(triangle, [2, 0, 2]) is None
    assert height_at([[0, 0, 0], [0, 1, 0], [0, 1, 1]], [0, 0, 0]) is None


def test_package_preserves_source_and_other_game_database(tmp_path):
    original = bytes(range(8))
    checksum = zlib.crc32(original)
    archive_path = tmp_path / "original.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("chip.bin", original)
        archive.writestr("unchanged.bin", b"unchanged")
    database = tmp_path / "games.xml"
    prefix = '<games><!-- existing -- nonstandard comment -->'
    suffix = '<game name="other"><title>Untouched</title></game></games>'
    database.write_text(prefix + '<game name="daytona2"><roms><region name="crom" stride="2" chunk="2" byte_swap="true">'
                        + f'<file name="chip.bin" crc="0x{checksum:08x}" offset="0"/>'
                        + '</region></roms></game>' + suffix)
    archive_before, database_before = archive_path.read_bytes(), database.read_bytes()
    output = tmp_path / "package"
    revisions = package(archive_path, {"crom": bytes([9, 8, 7, 6, 5, 4, 3, 2])}, output, database)
    assert len(revisions) == 1
    assert archive_path.read_bytes() == archive_before
    assert database.read_bytes() == database_before
    assert (output / "games.xml").read_text().startswith(prefix)
    assert (output / "games.xml").read_text().endswith(suffix)
    with zipfile.ZipFile(output / "daytona2.zip") as archive:
        assert archive.read("chip.bin") == bytes([8, 9, 6, 7, 4, 5, 2, 3])
        assert archive.read("unchanged.bin") == b"unchanged"
