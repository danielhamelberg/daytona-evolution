import copy
import math
import random
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_compile import deformation, transform_heading, transform_normal, transform_point, validate_design
from course_grid import GRID_ARENA_END, GRID_ARENA_START, relocate_grid
from course_layout import curve, displacement_bound, inspect_native_quads, inverse_point, point_and_jacobian, validate_layout
from course_scene import compile_scene, subdivide
from course_seams import conform_vertices, map_lane
from verify_course_layout import summarize


def layout():
    return {"type": "xz-composed-splines-v1", "x_by_z": [[-100, 0], [0, 40], [100, 0]],
            "z_by_x": [[-100, 0], [0, -30], [100, 0]], "speed_factor": 1}


def test_city_height_scale_is_invertible_and_transforms_bank_normals():
    warp = dict(layout(), height_scale=0.125)
    validate_layout(warp)
    point = [10, 12, 20]
    mapped, _ = point_and_jacobian(point, warp)
    assert mapped[1] == 1.5
    assert inverse_point(mapped, warp) == pytest.approx(point)
    assert math.dist(point, mapped) <= displacement_bound(warp)
    warp = dict(warp, x_by_z=[[-100, 0], [100, 0]], z_by_x=[[-100, 0], [100, 0]])
    normal = transform_normal([0, 1, 1], point, warp)
    assert normal == pytest.approx([0, 8 / math.sqrt(65), 1 / math.sqrt(65)])
    with pytest.raises(ValueError, match="height"):
        point_and_jacobian([0, 513, 0], warp)


@pytest.mark.parametrize("scale", [0, -1, 2, True, float("nan")])
def test_city_height_scale_rejects_noninvertible_or_unbounded_values(scale):
    with pytest.raises(ValueError):
        validate_layout(dict(layout(), height_scale=scale))


def test_smooth_controls_interpolate_with_zero_first_and_second_derivatives():
    controls = layout()["x_by_z"]
    for coordinate, value in controls:
        assert curve(coordinate, controls) == (value, 0)
        assert abs(curve(coordinate + 1e-3, controls)[1]) < 2e-8
        assert abs(curve(coordinate - 1e-3, controls)[1]) < 2e-8
    assert curve(-200, controls) == curve(200, controls) == (0, 0)
    for coordinate in range(-99, 100):
        delta = 1e-4
        finite_difference = (curve(coordinate + delta, controls)[0] - curve(coordinate - delta, controls)[0]) / (2 * delta)
        assert curve(coordinate, controls)[1] == pytest.approx(finite_difference, abs=1e-8)


def test_composition_is_invertible_with_unit_jacobian_determinant():
    warp = layout()
    generator = random.Random(1601)
    for _ in range(300):
        position = [generator.uniform(-200, 200), generator.uniform(-20, 20), generator.uniform(-200, 200)]
        mapped, jacobian = point_and_jacobian(position, warp)
        assert inverse_point(mapped, warp) == pytest.approx(position, abs=1e-10)
        assert jacobian[0][0] * jacobian[1][1] - jacobian[0][1] * jacobian[1][0] == pytest.approx(1, abs=1e-12)
        assert math.dist(position, mapped) <= displacement_bound(warp) + 1e-10
        for column, axis in enumerate((0, 2)):
            ahead, behind = list(position), list(position)
            ahead[axis] += 1e-4
            behind[axis] -= 1e-4
            first, _ = point_and_jacobian(ahead, warp)
            second, _ = point_and_jacobian(behind, warp)
            for row, output_axis in enumerate((0, 2)):
                assert jacobian[row][column] == pytest.approx((first[output_axis] - second[output_axis]) / 2e-4, abs=1e-8)


def test_normal_and_heading_use_both_original_coordinates():
    warp, position = layout(), [-20, 5, -40]
    _, jacobian = point_and_jacobian(position, warp)
    original_normal, tangent = [0.6, 0.8, 0], [-0.8, 0.6, 1]
    changed = transform_normal(original_normal, position, warp)
    mapped_tangent = [jacobian[0][0] * tangent[0] + jacobian[0][1] * tangent[2], tangent[1],
                      jacobian[1][0] * tangent[0] + jacobian[1][1] * tangent[2]]
    assert sum(first * second for first, second in zip(changed, mapped_tangent)) == pytest.approx(0, abs=1e-12)
    assert sum(value * value for value in changed) == pytest.approx(1)
    yaw = transform_heading(0, position, warp) * math.tau / 65536
    assert math.atan2(jacobian[0][1], jacobian[1][1]) == pytest.approx(yaw, abs=math.tau / 65536)
    expected, _ = point_and_jacobian(position, warp)
    assert transform_point(position, warp) == list(struct.unpack(">3f", struct.pack(">3f", *expected)))
    with pytest.raises(ValueError, match="complete XYZ"):
        deformation(position[2], warp)
    with pytest.raises(ValueError, match="XYZ"):
        transform_heading(0, position[2], warp)


@pytest.mark.parametrize("change", [{"speed_factor": True}, {"speed_factor": math.nan}, {"speed_factor": 2},
                                     {"x_by_z": [[0, 1], [100, 0]]}, {"x_by_z": [[0, 0], [15, 0]]},
                                     {"x_by_z": [[0, 0], [100, math.inf]]}, {"x_by_z": [[0, 0], [100, 129], [200, 0]]},
                                     {"x_by_z": [[0, 0], [100, 0], [50, 0]]}, {"z_by_x": []}, {"extra": 1}])
def test_malformed_layout_is_rejected(change):
    warp = dict(layout(), **change)
    with pytest.raises(ValueError):
        validate_layout(warp)


def test_native_quad_guard_rejects_corner_reversal_without_requiring_new_topology():
    quad = [[0, 0, 0], [10, 0, 0], [10, 0, 10], [0, 0, 10]]
    inspect_native_quads([quad], [copy.deepcopy(quad)])
    folded = copy.deepcopy(quad)
    folded[2] = [-10, 0, -10]
    with pytest.raises(ValueError, match="corner"):
        inspect_native_quads([quad], [folded])
    triangle = [quad[0], quad[1], quad[2], quad[2]]
    inspect_native_quads([triangle], [triangle])
    with pytest.raises(ValueError, match="number"):
        inspect_native_quads([quad], [])


def test_grid_relocation_changes_only_reserved_bytes_and_three_course_pointers():
    source = bytearray(0x800000)
    source[GRID_ARENA_START:GRID_ARENA_END] = b"\xff" * (GRID_ARENA_END - GRID_ARENA_START)
    index, records = bytes(8192), bytes(45000)
    output, report = relocate_grid(source, 0x100040, index, records)
    assert source[GRID_ARENA_START:GRID_ARENA_END] == b"\xff" * (GRID_ARENA_END - GRID_ARENA_START)
    assert struct.unpack_from(">3I", output, 0x100054) == (0xFFC40000, 0xFFC42000, 0xFFC42000)
    assert report["allocated_bytes"] == len(index) + len(records)
    expected = bytearray(source)
    expected[0x100054:0x100060] = output[0x100054:0x100060]
    expected[GRID_ARENA_START:GRID_ARENA_START + len(index) + len(records)] = index + records
    assert output == expected
    for directory, grid_index, grid_records in ((0x100080, index, records), (0x100040, index[:-1], records),
                                               (0x100040, index, records[:-1]), (0x100040, index, bytes(0x40000))):
        with pytest.raises(ValueError):
            relocate_grid(source, directory, grid_index, grid_records)
    source[GRID_ARENA_END - 1] = 0
    with pytest.raises(ValueError, match="not blank"):
        relocate_grid(source, 0x100040, index, records)


def test_visual_path_requires_a_verified_native_surface_field():
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1, "warp": layout()}
    validate_design(design)
    with pytest.raises(ValueError, match="native surface field"):
        compile_scene(b"", b"", design)


def test_native_t_junction_follows_shared_coarse_edge_after_nonlinear_layout():
    quads = [[[0, 0, 0], [10, 0, 0], [10, 0, 10], [0, 0, 10]],
             [[5, 0, 0], [10, 0, 0], [10, 0, -10], [5, 0, -10]]]
    original = copy.deepcopy(quads)
    transform = lambda point: [point[0], point[1], point[2] + point[0] ** 2 / 10]
    mapped, report = conform_vertices(quads, transform)
    assert mapped[5, 0, 0] == [5, 0, 5]
    assert transform([5, 0, 0]) == [5, 0, 2.5]
    assert report["constrained_vertices"] == 1 and report["maximum_correction"] == 2.5
    assert report["maximum_constraint_residual"] == 0
    assert original == quads
    identity, _ = conform_vertices(quads, lambda point: list(point))
    assert all(list(point) == value for point, value in identity.items())


def test_incompatible_crossing_seam_constraints_fail_closed():
    quads = [[[0, 0, 0], [10, 0, 0], [10, 0, 10], [0, 0, 10]],
             [[5, 0, -5], [5, 0, 5], [7, 0, 5], [7, 0, -5]],
             [[5, 0, 0], [6, 0, 1], [6, 0, 2], [5, 0, 2]]]
    with pytest.raises(ValueError, match="Incompatible"):
        conform_vertices(quads, lambda point: [point[0], point[1], point[2] + point[0] ** 2 / 10])


def test_rolling_lanes_follow_native_ribbon_with_small_boundary_inset():
    original = [[0, 0, 0], [10, 0, 0], [10, 0, 10], [0, 0, 10]]
    changed = [[0, 0, 0], [20, 0, 0], [25, 0, 20], [5, 0, 20]]
    assert map_lane([5, 5], original, changed) == [12.5, 0, 10]
    assert map_lane([5, 0], original, changed) == pytest.approx([10.0005, 0, 0.002], abs=1e-6)
    with pytest.raises(ValueError, match="outside"):
        map_lane([50, 0], original, changed)


def test_native_probe_summary_does_not_hide_baseline_or_custom_misses():
    original = [(1, 0.0, 2, 10), (-1, -0.1, 1, 20), (3, 5.0, 2, 10)]
    custom = [(2, 0.5, 2, 10), (2, 0.0, 2, 10), (-1, -0.1, 1, 10)]
    result = summarize(original, custom, {"road": [0, 3]})["road"]
    assert result["original_missing"] == [1] and result["custom_missing"] == [2]
    assert result["changed_surface_ids"] == 1 and result["maximum_paired_height_difference"] == 0.5
    with pytest.raises(ValueError, match="Incomplete"):
        summarize(original, custom[:-1], {"road": [0, 3]})
    with pytest.raises(ValueError, match="Non-finite"):
        summarize(original, [(1, math.nan, 2, 10), *custom[1:]], {"road": [0, 3]})
