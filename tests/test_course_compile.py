import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_compile
import course_grid
import course_inspect
from test_course_inspect import synthetic_course


@pytest.fixture
def design():
    return {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1,
            "warp": {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170,
                     "amplitude": 22, "speed_factor": 0.55}}


@pytest.fixture
def routable_course(synthetic_course):
    data = synthetic_course
    data[0x100040:0x100080] = data[64:128]
    data[0x15F8:0x1600] = data[0x1500:0x1508]
    struct.pack_into(">I", data, 0x100040 + 5 * 4, course_inspect.ROM_BASE + 0x15F8)
    for lane in range(8):
        offset = 0x3000 + lane * 512
        struct.pack_into(">2I", data, 0x1100 + lane * 8, course_inspect.ROM_BASE + offset, 3)
        for index in range(11):
            point = (index % 3 + 3, 0, index % 3 + 3)
            speed = 1.0 if index < 3 else 0.99
            struct.pack_into(">4f6H", data, offset + index * 28, *point, speed, 1, 2, 3, 4, 5, index % 3)
    return bytes(data)


def test_deformation_is_smooth_and_has_opposite_bends(design):
    warp = design["warp"]
    assert course_compile.deformation(-10, warp) == (0, 0, 1)
    assert course_compile.deformation(170, warp) == (0, 0, 1)
    assert course_compile.deformation(35, warp)[0] == pytest.approx(22)
    assert course_compile.deformation(125, warp)[0] == pytest.approx(-22)
    assert abs(course_compile.deformation(-10 + 0.001, warp)[1]) < 0.000001
    assert abs(course_compile.deformation(170 - 0.001, warp)[1]) < 0.000001


def test_normals_remain_perpendicular_to_deformed_surface(design):
    warp = design["warp"]
    normal = [0.6, 0.8, 0]
    transformed = course_compile.transform_normal(normal, 20, warp)
    _, derivative, _ = course_compile.deformation(20, warp)
    assert sum(value * value for value in transformed) == pytest.approx(1)
    assert transformed[0] * derivative + transformed[2] == pytest.approx(0)
    assert course_compile.transform_normal([0, 0.999, 0], -100, warp) == [0, 0.999, 0]


def test_native_heading_follows_sheared_tangent_and_wraps(design):
    warp = design["warp"]
    _, derivative, _ = course_compile.deformation(20, warp)
    angle = course_compile.transform_heading(32768, 20, warp) * 2 * math.pi / 65536
    assert math.tan(angle) == pytest.approx(derivative, abs=0.0002)
    assert course_compile.transform_heading(16384, 20, warp) == 16384
    assert course_compile.transform_heading(49152, 20, warp) == 49152
    assert course_compile.transform_heading(32768, 200, warp) == 32768
    assert 0 <= course_compile.transform_heading(65535, 20, warp) <= 65535


def test_native_grid_roundtrip_and_conservative_candidates(synthetic_course):
    course = course_inspect.decode_course(synthetic_course, "dayto2pe", 1)
    index, records = course_grid.build_grid(course["surfaces"], course["grid"])
    course["grid"] = course_grid.decode_grid(index, records)
    assert course_inspect.audit_grid(course)["passed"]
    for record in course["grid"]["records"].values():
        for entry in record["candidates"]:
            assert entry["neighbors"] == [255] * 4
            assert entry["edge_links"] == 65535


def test_grid_bounds_and_candidate_overflow_fail_closed(synthetic_course):
    course = course_inspect.decode_course(synthetic_course, "dayto2pe", 1)
    with pytest.raises(ValueError, match="scratch space"):
        course_grid.build_grid([course["surfaces"][0]] * 255, course["grid"])
    course["surfaces"][0]["vertices"][0][0] = 100
    with pytest.raises(ValueError, match="beyond"):
        course_grid.build_grid(course["surfaces"], course["grid"])


def test_routes_preserve_nonidentical_lookahead_speeds(routable_course):
    course = course_inspect.decode_course(routable_course, "daytona2", 1)
    routes = course_compile.decode_routes(routable_course, course)
    assert routes[0]["points"][3]["position"] == routes[0]["points"][0]["position"]
    assert routes[0]["points"][3]["speed"] != routes[0]["points"][0]["speed"]


def test_compile_preserves_original_code_flags_and_route_metadata(routable_course, design):
    source_copy = bytes(routable_course)
    compiled, course, report = course_compile.compile_course(routable_course, design)
    assert routable_course == source_copy
    assert len(compiled) == len(routable_course)
    assert compiled[0x600000:] == routable_course[0x600000:]
    assert "NOT playable" in report["status"]
    assert course["ribbon"][0][0] != [0, 0, 0]
    for index in range(3):
        offset = 0x1800 + index * 64 + 60
        assert compiled[offset:offset + 2] == routable_course[offset:offset + 2]
    for route in course_compile.decode_routes(routable_course, course):
        for index in range(11):
            offset = route["offset"] + index * 28 + 16
            assert compiled[offset:offset + 12] == routable_course[offset:offset + 12]


def test_identity_design_changes_only_spatial_tables(routable_course, design):
    design["warp"]["amplitude"] = 0
    design["warp"]["speed_factor"] = 1
    compiled, _, _ = course_compile.compile_course(routable_course, design)
    assert compiled[:0x1500] == routable_course[:0x1500]
    assert compiled[0x1800:] == routable_course[0x1800:]


def test_spawn_hook_does_not_change_compiled_road_or_routes(routable_course, design):
    from course_spawn import ARENA_CROM, HOOK_CROM, cap_spawn_speed
    source = bytearray(routable_course)
    source[ARENA_CROM:ARENA_CROM + 112] = b"\xff" * 112
    struct.pack_into(">3I", source, HOOK_CROM - 8, 0x3C40000B, 0xC022FCE8, 0xD02F0044)
    ordinary, ordinary_course, _ = course_compile.compile_course(bytes(source), design)
    changed, changed_course, report = course_compile.compile_course(
        bytes(source), dict(design, spawn_speed={"type": "native-route-cap-v1"}))
    expected, _ = cap_spawn_speed(ordinary)
    assert changed == expected
    assert changed_course == ordinary_course
    assert report["spawn_speed"]["arena_bytes"] == 112


@pytest.mark.parametrize("change", [{"amplitude": math.nan}, {"speed_factor": 2}, {"end_z": 20}, {"amplitude": 33}])
def test_invalid_design_rejected(design, change):
    design["warp"].update(change)
    with pytest.raises(ValueError):
        course_compile.validate_design(design)


def test_broken_route_lookahead_rejected(routable_course):
    data = bytearray(routable_course)
    struct.pack_into(">f", data, 0x3000 + 3 * 28, 99)
    course = course_inspect.decode_course(data, "daytona2", 1)
    with pytest.raises(ValueError, match="look-ahead"):
        course_compile.decode_routes(data, course)


@pytest.fixture
def circular_route():
    points = [{"position": [80 * math.cos(index * math.tau / 64), 0, 80 + 80 * math.sin(index * math.tau / 64)],
               "speed": 1.5} for index in range(64)]
    return {"count": 64, "points": points + [dict(point, speed=1.4) for point in points[:8]]}


@pytest.fixture
def speed_policy():
    return {"type": "curvature-braking-v1", "lateral_acceleration": 0.015,
            "braking_acceleration": 0.008, "minimum_speed": 0.45}


def test_curvature_caps_and_braking_envelope_wrap(circular_route, design, speed_policy):
    warp = dict(design["warp"], speed_factor=1)
    speeds = course_compile.route_speed_envelope(circular_route, warp, speed_policy)
    assert 0.45 <= min(speeds) < 0.9
    assert max(speeds) <= 1.5
    transformed = [course_compile.transform_point(point["position"], warp) for point in circular_route["points"][:64]]
    for index in range(64):
        following = (index + 1) % 64
        distance = math.dist(transformed[index], transformed[following])
        assert speeds[index] ** 2 <= speeds[following] ** 2 + 2 * speed_policy["braking_acceleration"] * distance + 1e-9
    for index in range(8):
        assert speeds[index + 64] == min(speeds[index], 1.4)


def test_speed_policy_preserves_original_if_geometry_unchanged(circular_route, design, speed_policy):
    warp = dict(design["warp"], amplitude=0, speed_factor=1)
    assert course_compile.route_speed_envelope(circular_route, warp, speed_policy) == [point["speed"] for point in circular_route["points"]]


@pytest.mark.parametrize("key,value", [("lateral_acceleration", 0), ("braking_acceleration", math.nan),
                                      ("minimum_speed", 2), ("type", "unknown")])
def test_bad_speed_policy_rejected(design, speed_policy, key, value):
    design["route_speed"] = dict(speed_policy, **{key: value})
    with pytest.raises(ValueError, match="speed policy"):
        course_compile.validate_design(design)
