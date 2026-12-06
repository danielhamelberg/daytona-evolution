import json
import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def design():
    return json.loads((ROOT / "assets/courses/rio-arcade-prototype.json").read_text())


def sample_course():
    rings = []
    for index in range(192):
        angle = math.pi - index * math.tau / 192
        rings.append([[36 + radius_x * math.cos(angle), 0, -50 + radius_z * math.sin(angle)]
                      for radius_x, radius_z in ((185, 270), (207, 292), (219, 304))])
    return {"ribbon": [[rings[index][0], rings[index][1], rings[(index + 1) % 192][1],
                        rings[(index + 1) % 192][0]] for index in range(192)],
            "surfaces": [{"vertices": [rings[index][1], rings[index][2], rings[(index + 1) % 192][2],
                                        rings[(index + 1) % 192][1]]} for index in range(192)]}


def assert_clearance(course, faces):
    road_bounds = [(min(point[0] for point in quad), max(point[0] for point in quad),
                    min(point[2] for point in quad), max(point[2] for point in quad)) for quad in course["ribbon"]]
    for face in faces:
        left, right = min(point[0] for point in face["positions"]), max(point[0] for point in face["positions"])
        near, far = min(point[2] for point in face["positions"]), max(point[2] for point in face["positions"])
        for road_left, road_right, road_near, road_far in road_bounds:
            gap_x = max(road_left - right, left - road_right, 0)
            gap_z = max(road_near - far, near - road_far, 0)
            assert math.hypot(gap_x, gap_z) >= 8 - 1e-5


def test_rio_design_reuses_bounded_native_layout_and_race_policies():
    from course_compile import validate_design
    from course_layout import point_and_jacobian

    candidate = design()
    validate_design(candidate)
    assert candidate["city"] == "rio"
    assert candidate["warp"]["height_scale"] == 0.4
    assert candidate["rolling_start"]["extra_frames"] == 276
    assert candidate["race_pace"]["scale"] == 2.5
    assert candidate["route_speed"]["type"] == "curvature-braking-v1"
    assert candidate["warp"]["x_by_z"] != json.loads((ROOT / "assets/courses/belem-arcade-prototype.json").read_text())["warp"]["x_by_z"]
    for point in ((-159, 0, -50), (-159, 0, 75), (100, 8, 225)):
        _, jacobian = point_and_jacobian(point, candidate["warp"])
        assert jacobian[0][0] * jacobian[1][1] - jacobian[0][1] * jacobian[1][0] == pytest.approx(1)


def test_rio_scenery_has_coast_mosaic_city_wall_and_two_granite_peaks():
    from rio_scenery import rio_scenery

    course = sample_course()
    faces, report = rio_scenery(course)
    minimum_surface_x = min(point[0] for surface in course["surfaces"] for point in surface["vertices"])
    maximum_road_z = max(point[2] for quad in course["ribbon"] for point in quad)
    assert report["coast"] == pytest.approx([minimum_surface_x - 55, maximum_road_z + 200])
    kinds = [feature["kind"] for feature in report["features"]]
    for kind in ("atlantic_water", "atlantic_northern_water", "copacabana_sand", "wave_promenade", "modern_hotel",
                 "apartment_block", "palm", "beach_kiosk", "lifeguard_station"):
        assert kind in kinds
    assert kinds.count("granite_morro") == 2
    assert 500 < len(faces) < 35000
    assert report["polygon_count"] == len(faces)
    assert report["minimum_road_clearance_metres"] >= 8
    assert all(feature["road_clearance_metres"] >= 8 for feature in report["features"])
    assert all(math.hypot(point[0], point[2]) < 600 for feature in report["features"]
               if feature["kind"] == "granite_morro"
               for face in faces_for_feature(faces, report["features"], feature)
               for point in face["positions"])
    for face in faces:
        assert len(face["positions"]) in (3, 4)
        assert len(face["color"]) == 3 and all(type(value) is int and 0 <= value <= 255 for value in face["color"])
        assert all(len(point) == 3 and all(math.isfinite(value) and abs(value) < 4096 for value in point)
                   for point in face["positions"])


def faces_for_feature(faces, features, selected):
    start = 0
    for feature in features:
        end = start + feature["polygon_count"]
        if feature is selected:
            return faces[start:end]
        start = end
    raise AssertionError("Feature missing from report")


def test_rio_water_sand_and_wave_faces_are_visible_and_upward():
    from rio_scenery import rio_scenery

    faces, report = rio_scenery(sample_course())
    for feature in report["features"]:
        if feature["kind"] not in ("atlantic_water", "atlantic_northern_water", "copacabana_sand", "wave_promenade"):
            continue
        for face in faces_for_feature(faces, report["features"], feature):
            points = face["positions"]
            if max(point[1] for point in points) - min(point[1] for point in points) > 1e-6:
                continue
            first, second, third = points[:3]
            normal_y = (second[2] - first[2]) * (third[0] - first[0]) - (second[0] - first[0]) * (third[2] - first[2])
            assert normal_y > 0
            assert first[1] > -0.1


def test_ocean_reaches_beyond_sky_and_covers_northern_ground_cutoff():
    from rio_scenery import rio_scenery

    course = sample_course()
    _, report = rio_scenery(course)
    shore_x, north_cutoff = report["coast"]
    minimum_surface_z = min(point[2] for surface in course["surfaces"] for point in surface["vertices"])
    western = next(feature for feature in report["features"] if feature["kind"] == "atlantic_water")
    northern = next(feature for feature in report["features"] if feature["kind"] == "atlantic_northern_water")
    assert western["bounds"]["min"][0] <= shore_x - 1500
    assert western["bounds"]["min"][2] <= minimum_surface_z - 1200
    assert western["bounds"]["max"][2] >= north_cutoff + 1000
    assert western["bounds"]["max"][0] == pytest.approx(shore_x)
    assert northern["bounds"]["min"][0] <= shore_x
    assert northern["bounds"]["min"][2] == pytest.approx(north_cutoff)
    assert northern["bounds"]["max"][0] >= 1200
    assert northern["bounds"]["max"][2] >= north_cutoff + 1000


def test_hotel_and_apartments_have_windows_on_all_four_sides():
    from rio_scenery import rio_scenery

    faces, report = rio_scenery(sample_course())
    for feature in report["features"]:
        if feature["kind"] not in ("modern_hotel", "apartment_block", "return_apartment"):
            continue
        windows = [face for face in faces_for_feature(faces, report["features"], feature)
                   if max(face["color"]) < 110 and min(point[1] for point in face["positions"]) > 7]
        x_planes = [face["positions"][0][0] for face in windows
                    if all(abs(point[0] - face["positions"][0][0]) < 1e-6 for point in face["positions"])]
        z_planes = [face["positions"][0][2] for face in windows
                    if all(abs(point[2] - face["positions"][0][2]) < 1e-6 for point in face["positions"])]
        assert x_planes and max(x_planes) - min(x_planes) > 10, feature["name"]
        assert z_planes and max(z_planes) - min(z_planes) > 15, feature["name"]


def test_sugarloaf_has_sheer_lower_walls_and_rounded_crown():
    from rio_scenery import rio_scenery

    faces, report = rio_scenery(sample_course())
    peak = next(feature for feature in report["features"] if feature["kind"] == "granite_morro"
                and "Sugarloaf" in feature["name"])
    positions = [position for face in faces_for_feature(faces, report["features"], peak)
                 for position in face["positions"]]
    center_x = (peak["bounds"]["min"][0] + peak["bounds"]["max"][0]) / 2
    center_z = (peak["bounds"]["min"][2] + peak["bounds"]["max"][2]) / 2
    levels = sorted({position[1] for position in positions})
    assert len(levels) >= 8
    base_radius = max(math.hypot(position[0] - center_x, position[2] - center_z)
                      for position in positions if position[1] == levels[0])
    wall_level = min(levels, key=lambda level: abs(level - levels[-1] * 0.62))
    wall_radius = max(math.hypot(position[0] - center_x, position[2] - center_z)
                      for position in positions if position[1] == wall_level)
    assert wall_radius >= base_radius * 0.82
    assert wall_level >= levels[-1] * 0.55


def test_inland_return_has_road_aligned_buildings_trees_and_low_hills():
    from rio_scenery import rio_scenery

    faces, report = rio_scenery(sample_course())
    features = report["features"]
    apartments = [feature for feature in features if feature["kind"] == "return_apartment"]
    trees = [feature for feature in features if feature["kind"] == "return_tree"]
    hills = [feature for feature in features if feature["kind"] == "return_morro"]
    assert len(apartments) >= 6
    assert len(trees) >= 8
    assert len(hills) >= 2
    assert all(65 <= feature["route_segment"] <= 145 for feature in apartments + trees + hills)
    assert min(feature["route_segment"] for feature in apartments) <= 72
    assert max(feature["route_segment"] for feature in apartments) >= 132
    for apartment in apartments:
        for other in apartments:
            if other is apartment:
                continue
            left = apartment["bounds"]
            right = other["bounds"]
            assert (left["max"][0] <= right["min"][0] or right["max"][0] <= left["min"][0]
                    or left["max"][2] <= right["min"][2] or right["max"][2] <= left["min"][2])
    assert all(feature["road_clearance_metres"] >= 8 for feature in apartments + trees + hills)
    assert len(faces) < 35000


def test_coastal_roadside_wave_is_visible_without_crossing_road():
    from rio_scenery import rio_scenery

    faces, report = rio_scenery(sample_course())
    strips = [feature for feature in report["features"] if feature["kind"] == "roadside_wave_promenade"]
    assert len(strips) >= 12
    assert all(feature["road_clearance_metres"] >= 8 for feature in strips)
    for strip in strips:
        paving, wave = faces_for_feature(faces, report["features"], strip)
        assert min(point[1] for point in wave["positions"]) > min(point[1] for point in paving["positions"])
        for face in (paving, wave):
            first, second, third = face["positions"][:3]
            normal_y = (second[2] - first[2]) * (third[0] - first[0]) - (second[0] - first[0]) * (third[2] - first[2])
            assert normal_y > 0


def test_rio_rejects_road_inside_decorative_footprint():
    from rio_scenery import rio_scenery

    course = sample_course()
    _, report = rio_scenery(course)
    feature = next(feature for feature in report["features"] if feature["kind"] == "modern_hotel")
    center_x = (feature["bounds"]["min"][0] + feature["bounds"]["max"][0]) / 2
    center_z = (feature["bounds"]["min"][2] + feature["bounds"]["max"][2]) / 2
    course["ribbon"][100] = [[center_x, 0, center_z], [center_x + 1, 0, center_z],
                             [center_x + 1, 0, center_z + 1], [center_x, 0, center_z + 1]]
    with pytest.raises(ValueError, match="clearance"):
        rio_scenery(course)


def test_actual_native_rio_ribbon_clears_all_decorative_faces():
    from city_models import encode_faces
    from course_compile import compile_course
    from course_inspect import load_crom
    from rio_scenery import rio_scenery

    source = ROOT / "runtime/course-research/daytona2/crom.bin"
    if not source.exists():
        pytest.skip("Original native CROM unavailable")
    _, course, _ = compile_course(load_crom(source, "daytona2"), design())
    faces, report = rio_scenery(course)
    assert len(course["ribbon"]) == 192
    assert_clearance(course, faces)
    assert report["minimum_road_clearance_metres"] >= 8
    payload, vertices = encode_faces(faces, [65, 300, 0])
    assert payload and vertices > 0
