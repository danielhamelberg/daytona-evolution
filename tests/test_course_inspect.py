import hashlib
import struct
import sys
import zipfile
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_inspect


@pytest.fixture
def synthetic_course():
    data = bytearray(course_inspect.ROM_SIZE)
    offsets = [0x1000, 0x1100, 0x1200, 0x1300, 0x1400, 0x1500, 0x1600,
               0x1600, 0x1800, 0x18C0, 0x1950, 0x1A00, 0x2000, 0x2100]
    struct.pack_into(">16I", data, 64, *[course_inspect.ROM_BASE + value for value in offsets], 0, 0)
    struct.pack_into(">2I", data, offsets[0], 2, 3)
    outer = [(0, 0, 0), (10, 0, 0), (5, 0, 10)]
    inner = [(2, 0, 2), (8, 0, 2), (5, 0, 6)]
    for index in range(3):
        following = (index + 1) % 3
        quad = [outer[index], inner[index], inner[following], outer[following]]
        struct.pack_into(">12f", data, offsets[12] + index * 64, *[value for point in quad for value in point])
        flat = [value for point in quad for value in (point[0], point[2])]
        flat += [point[1] for point in quad]
        flat += [sum(point[axis] for point in quad) / 4 for axis in range(3)]
        struct.pack_into(">15f2H", data, offsets[8] + index * 64, *flat, 0, 0x7FFF)
        struct.pack_into(">12f", data, offsets[9] + index * 48, *([0, 1, 0] * 4))
    struct.pack_into(">5f3I", data, offsets[7], 0, 16, 32, 2, 16, 1, 1, 4)
    struct.pack_into(">4H", data, offsets[5], 4, 0, 4, 0)
    struct.pack_into(">2I", data, offsets[7] + 32, 3, 0)
    for index in range(3):
        struct.pack_into(">2H4B", data, offsets[7] + 40 + index * 8, index, 0xFFFF, 255, 255, 255, 255)
    for lane in range(8):
        offset = 0x2200 + lane * 24
        struct.pack_into(">I", data, offsets[13] + lane * 4, course_inspect.ROM_BASE + offset)
        struct.pack_into(">6f", data, offset, *[value for point in inner for value in (point[0], point[2])])
    return data


def test_closed_ribbon_count_is_last_index_plus_one(synthetic_course):
    course = course_inspect.decode_course(synthetic_course, "dayto2pe", 1)
    assert course["segment_count"] == 3
    assert len(course["surfaces"]) == 3
    assert len(course["lane_candidates_xz"]) == 8
    assert course["bounds"] == {"min": [0, 0, 0], "max": [10, 0, 10]}
    assert "NOT a new playable course" in course_inspect.road_svg(course)
    assert course_inspect.road_obj(course).count("\nf ") == 3


def test_grid_decodes_empty_and_candidate_cells(synthetic_course):
    grid = course_inspect.decode_course(synthetic_course, "dayto2pe", 1)["grid"]
    assert grid["records"]["0"]["candidates"] == []
    assert [entry["surface"] for entry in grid["records"]["4"]["candidates"]] == [0, 1, 2]
    assert course_inspect.grid_cell(grid, -16, -16) == 0
    assert course_inspect.grid_cell(grid, 0, -16) == 1
    assert course_inspect.grid_cell(grid, -16, 0) == 2
    assert course_inspect.grid_cell(grid, 0, 0) == 3


def test_centroid_audit_detects_missing_candidates(synthetic_course):
    course = course_inspect.decode_course(synthetic_course, "dayto2pe", 1)
    assert course_inspect.audit_grid(course)["missing_segments"] == [0, 1, 2]
    course["grid"]["cell_offsets"][3] = 4
    assert course_inspect.audit_grid(course)["passed"]


@pytest.mark.parametrize("offset,layout,value,message", [
    (0x2000, ">f", 100, "seam"),
    (0x2004, ">f", float("nan"), "Non-finite"),
    (0x2030, ">I", 1, "nonzero road record tail"),
    (0x1000, ">I", 0xFFFFFFFF, "segment count"),
    (0x1618, ">I", 63, "grid dimensions"),
    (0x1620, ">I", 255, "candidate buffer"),
    (0x1628, ">H", 3, "invalid surface"),
    (0x162C, ">B", 3, "invalid local neighbor"),
    (64 + 9 * 4, ">I", course_inspect.ROM_BASE + 0x18C4, "unsupported layout"),
    (64 + 10 * 4, ">I", course_inspect.ROM_BASE + 0x1954, "lengths disagree"),
    (64 + 12 * 4, ">I", course_inspect.ROM_BASE - 4, "Out-of-range"),
])
def test_malformed_data_rejected(synthetic_course, offset, layout, value, message):
    struct.pack_into(layout, synthetic_course, offset, value)
    with pytest.raises(ValueError, match=message):
        course_inspect.decode_course(synthetic_course, "dayto2pe", 1)


def test_unknown_course_and_truncated_rom_rejected(synthetic_course):
    with pytest.raises(ValueError, match="regular courses"):
        course_inspect.decode_course(synthetic_course, "dayto2pe", 0)
    with pytest.raises(ValueError, match="8 MiB"):
        course_inspect.decode_course(synthetic_course[:-1], "dayto2pe", 1)


def test_zip_deinterleaving_is_read_only(tmp_path, monkeypatch):
    chips = [bytes([index, index + 10]) * (course_inspect.ROM_SIZE // 8) for index in range(4)]
    expected = bytes([10, 0, 11, 1, 12, 2, 13, 3]) * (course_inspect.ROM_SIZE // 8)
    specification = {"sha256": hashlib.sha256(expected).hexdigest(),
                     "chips": tuple(zlib.crc32(chip) for chip in chips)}
    monkeypatch.setitem(course_inspect.SETS, "fixture", specification)
    source = tmp_path / "rom.zip"
    with zipfile.ZipFile(source, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for index, chip in enumerate(chips):
            archive.writestr(f"arbitrary-{index}.bin", chip)
    original = source.read_bytes()
    assert course_inspect.load_crom(source, "fixture") == expected
    assert source.read_bytes() == original


def test_wrong_revision_rejected(tmp_path, synthetic_course):
    source = tmp_path / "crom.bin"
    source.write_bytes(synthetic_course)
    with pytest.raises(ValueError, match="verified"):
        course_inspect.load_crom(source, "dayto2pe")


def test_missing_zip_chip_rejected(tmp_path):
    source = tmp_path / "rom.zip"
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("unrelated.bin", b"not a ROM")
    with pytest.raises(ValueError, match="Missing"):
        course_inspect.load_crom(source, "daytona2")
