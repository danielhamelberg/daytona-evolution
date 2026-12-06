import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from test_city_native_audit import corridor


def native_grid():
    return {"bias": 512.0, "mask": 63, "row_shift": 6, "cell_shift": 4}


def test_probe_geometry_uses_exact_slot_count_and_shared_closed_edges():
    from probe_city_collision import make_probe_geometry

    geometry = make_probe_geometry(corridor(), native_grid(), 192, 0x8124)
    assert len(geometry["surfaces"]) == len(geometry["ribbon"]) == 192
    assert geometry["binding"]["nominal_game_metres_per_native_unit"] == 1
    assert geometry["sampling"]["maximum_boundary_error_bound_metres"] <= 0.1
    for index, quad in enumerate(geometry["ribbon"]):
        following = geometry["ribbon"][(index + 1) % 192]
        assert quad[2] == following[1] and quad[3] == following[0]
        assert all(point[1] == 0 for point in quad)
        area = sum(start[0] * finish[2] - finish[0] * start[2]
                   for start, finish in zip(quad, quad[1:] + quad[:1]))
        assert area < 0
        assert geometry["surfaces"][index]["flags"] == 0x8124


def test_probe_queries_include_road_seams_and_known_empty_grid_corners():
    from probe_city_collision import make_probe_geometry, probe_queries

    geometry = make_probe_geometry(corridor(), native_grid(), 192, 0x8124)
    queries, groups = probe_queries(geometry)
    assert groups["road"][1] - groups["road"][0] == 192 * 15
    assert groups["seams"][1] - groups["seams"][0] == 192 * 2
    assert groups["empty_corners"][1] - groups["empty_corners"][0] == 4
    assert len(queries) == 3268
    assert all(len(point) == 3 and all(math.isfinite(value) for value in point) for point in queries)


def test_probe_rejects_insufficient_slots_and_out_of_grid_geometry():
    from probe_city_collision import make_probe_geometry

    with pytest.raises(ValueError, match="sections"):
        make_probe_geometry(corridor(), native_grid(), 3, 0x8124)
    grid = {"bias": 16.0, "mask": 1, "row_shift": 1, "cell_shift": 4}
    with pytest.raises(ValueError, match="grid"):
        make_probe_geometry(corridor(), grid, 192, 0x8124)


def test_probe_geometry_does_not_export_stale_original_grid_candidates():
    from probe_city_collision import make_probe_geometry

    stock_grid = dict(native_grid(), cell_offsets=[5], records={"5": {"candidates": [{"surface": 1600}]}})
    geometry = make_probe_geometry(corridor(), stock_grid, 192, 0x8124)
    assert geometry["grid"] == native_grid()


def test_native_result_summary_cannot_pass_missing_or_incomplete_road():
    from probe_city_collision import summarize_results

    groups = {"road": [0, 2], "seams": [2, 4], "empty_corners": [4, 5]}
    results = [(0, 0.0, 1, 200)] * 4 + [(-1, 0.0, 0, 100)]
    assert summarize_results(results, groups, 1, expected_material=1)["passed"]
    broken = list(results)
    broken[2] = (-1, 0.0, 0, 100)
    assert not summarize_results(broken, groups, 1, expected_material=1)["passed"]
    with pytest.raises(ValueError, match="Incomplete"):
        summarize_results(results[:-1], groups, 1, expected_material=1)
    broken[2] = (1, 0.0, 0, 100)
    assert not summarize_results(broken, groups, 1, expected_material=1)["passed"]
    broken[2] = (0, math.nan, 0, 100)
    assert not summarize_results(broken, groups, 1, expected_material=1)["passed"]
    broken[2] = (0, 0.01, 0, 100)
    assert not summarize_results(broken, groups, 1, expected_material=1)["passed"]


def test_native_summary_rejects_wrong_in_range_surface_or_material():
    from probe_city_collision import summarize_results

    groups = {"road": [0, 2], "seams": [2, 4], "empty_corners": [4, 5]}
    results = [(0, 0.0, 2, 200), (1, 0.0, 2, 200)] * 2 + [(-1, 0.0, 0, 100)]
    assert summarize_results(results, groups, 2, expected_material=2)["passed"]
    results[1] = (0, 0.0, 2, 200)
    assert not summarize_results(results, groups, 2, expected_material=2)["passed"]
    results[1] = (1, 0.0, 999, 200)
    assert not summarize_results(results, groups, 2, expected_material=2)["passed"]


def test_probe_ram_uses_new_geometry_without_modifying_original_code():
    from probe_city_collision import collision_probe_ram, make_probe_geometry

    data = bytes(range(256)) * 32768
    geometry = make_probe_geometry(corridor(), native_grid(), 192, 0x8124)
    ram = collision_probe_ram(data, geometry)
    assert len(ram) == 0x800000
    assert ram[:0x100000] == data[0x600000:0x700000]
    for pointer, target in ((0x105F90, 0x200000), (0x105F98, 0x300000),
                            (0x105F9C, 0x400000), (0x105FA4, 0x500000)):
        assert struct.unpack_from(">I", ram, pointer)[0] == target
    for index, surface in enumerate(geometry["surfaces"]):
        values = struct.unpack_from(">15f2H", ram, 0x400000 + index * 64)
        vertices = [[values[corner * 2], values[8 + corner], values[corner * 2 + 1]] for corner in range(4)]
        assert vertices == surface["vertices"]
        assert values[15:] == (0x8124, 0)
        assert struct.unpack_from(">12f", ram, 0x500000 + index * 48) == (0.0, 1.0, 0.0) * 4
    assert ram[0x1F0000:0x1F0100] == bytes(256)
