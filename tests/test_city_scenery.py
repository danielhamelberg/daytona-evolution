import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def sample_course():
    pairs = []
    for index in range(192):
        angle = math.pi - 2 * math.pi * index / 192
        pairs.append([[36 + radius * math.cos(angle), 0, -50 + radius_z * math.sin(angle)]
                      for radius, radius_z in ((185, 270), (207, 292))])
    return {"ribbon": [[pairs[index][0], pairs[index][1], pairs[(index + 1) % 192][1],
                        pairs[(index + 1) % 192][0]] for index in range(192)]}


def test_scenery_contains_detailed_belem_landmarks():
    from city_scenery import belem_scenery

    polygons, report = belem_scenery(sample_course())
    kinds = [feature["kind"] for feature in report["features"]]
    assert kinds.count("market_tower") == 4
    assert kinds.count("port_warehouse") == 3
    assert kinds.count("port_crane") >= 2
    assert kinds.count("historic_facade") >= 12
    assert kinds.count("guajara_water") == 2
    assert kinds.count("market_canopies") == 1
    assert kinds.count("river_boats") == 1
    assert kinds.count("amazon_ferry") == 2
    assert kinds.count("clock_square") == 1
    assert kinds.count("mango_tree") >= 20
    assert 400 < len(polygons) < 30000
    assert report["polygon_count"] == len(polygons)
    for polygon in polygons:
        assert len(polygon["positions"]) in (3, 4)
        assert len(polygon["color"]) == 3
        assert all(isinstance(value, int) and 0 <= value <= 255 for value in polygon["color"])
        assert all(len(position) == 3 and all(math.isfinite(value) for value in position)
                   for position in polygon["positions"])
    assert report["bounds"]["min"][1] >= -2
    assert report["bounds"]["max"][1] <= 50


def test_scenery_tracks_route_position_and_keeps_west_landmarks():
    from city_scenery import belem_scenery

    course = sample_course()
    _, first = belem_scenery(course)
    shifted = {"ribbon": [[[position[0] + 47, position[1], position[2] - 23]
                           for position in quad] for quad in course["ribbon"]]}
    _, second = belem_scenery(shifted)
    for original, moved in zip(first["features"], second["features"]):
        assert original["kind"] == moved["kind"]
        assert moved["bounds"]["min"][0] == pytest.approx(original["bounds"]["min"][0] + 47)
        assert moved["bounds"]["min"][2] == pytest.approx(original["bounds"]["min"][2] - 23)
    west_x = sum(position[0] for position in course["ribbon"][0][:2]) / 2
    start_z = sum(position[2] for position in course["ribbon"][0][:2]) / 2
    warehouses = [feature for feature in first["features"] if feature["kind"] == "port_warehouse"]
    market = next(feature for feature in first["features"] if feature["kind"] == "ver_o_peso_market")
    assert all(feature["bounds"]["min"][0] > west_x + 25 for feature in warehouses)
    assert all(start_z - 160 < feature["bounds"]["min"][2] < start_z for feature in warehouses)
    assert market["bounds"]["min"][2] > max(point[2] for quad in course["ribbon"] for point in quad) + 20
    assert market["bounds"]["min"][2] > start_z + 130
    assert market["bounds"]["max"][0] > west_x + 120


def test_belem_water_is_beside_the_racing_waterfront():
    from city_scenery import belem_scenery

    course = sample_course()
    _, report = belem_scenery(course)
    west_x = sum(position[0] for position in course["ribbon"][0][:2]) / 2
    water = next(feature for feature in report["features"] if feature["name"] == "Guajará waterfront")
    assert water["bounds"]["max"][0] == pytest.approx(west_x - 40)
    assert any(feature["kind"] == "quay" for feature in report["features"])


def test_architectural_faces_have_directional_color_contrast():
    from city_scenery import _Scenery

    scene = _Scenery(sample_course()["ribbon"])
    scene.box(0, 1, 0, 1, 0, 1, (160, 160, 160))
    colors = {tuple(polygon["color"]) for polygon in scene.polygons}
    assert len(colors) >= 3


def test_historic_return_has_road_aligned_buildings_on_both_sides():
    from city_scenery import belem_scenery

    _, report = belem_scenery(sample_course())
    street = [feature for feature in report["features"] if "route_section" in feature]
    assert len(street) >= 16
    assert {feature["street_side"] for feature in street} == {-1, 1}
    assert min(feature["route_section"] for feature in street) <= 80
    assert max(feature["route_section"] for feature in street) >= 138
    assert all(feature["road_clearance_metres"] >= 8 for feature in street)


def test_every_polygon_clears_actual_native_road():
    from city_scenery import belem_scenery
    from course_inspect import decode_course, load_crom

    source = ROOT / "runtime/course-research/daytona2/crom.bin"
    if not source.exists():
        pytest.skip("Original native CROM unavailable")
    course = decode_course(load_crom(source, "daytona2"), "daytona2", 1)
    polygons, report = belem_scenery(course)
    road_bounds = [(min(point[0] for point in quad), max(point[0] for point in quad),
                    min(point[2] for point in quad), max(point[2] for point in quad)) for quad in course["ribbon"]]
    for polygon in polygons:
        positions = polygon["positions"]
        left, right = min(point[0] for point in positions), max(point[0] for point in positions)
        near, far = min(point[2] for point in positions), max(point[2] for point in positions)
        for road_left, road_right, road_near, road_far in road_bounds:
            gap_x = max(road_left - right, left - road_right, 0)
            gap_z = max(road_near - far, near - road_far, 0)
            assert math.hypot(gap_x, gap_z) >= 8
    assert report["minimum_road_clearance_metres"] >= 8


def test_scenery_rejects_road_entering_warehouse_footprint():
    from city_scenery import belem_scenery

    course = sample_course()
    _, report = belem_scenery(course)
    market = next(feature for feature in report["features"] if feature["kind"] == "port_warehouse")
    center_x = (market["bounds"]["min"][0] + market["bounds"]["max"][0]) / 2
    center_z = (market["bounds"]["min"][2] + market["bounds"]["max"][2]) / 2
    course["ribbon"][100] = [[center_x, 0, center_z], [center_x + 2, 0, center_z],
                            [center_x + 2, 0, center_z + 2], [center_x, 0, center_z + 2]]
    with pytest.raises(ValueError, match="clearance"):
        belem_scenery(course)


def test_water_and_pitched_roofs_face_upward():
    from city_scenery import belem_scenery

    polygons, report = belem_scenery(sample_course())
    first = 0
    roof_faces = 0
    for feature in report["features"]:
        feature_polygons = polygons[first:first + feature["polygon_count"]]
        first += feature["polygon_count"]
        for polygon in feature_polygons:
            positions = polygon["positions"]
            if feature["kind"] == "guajara_water":
                upward = True
            else:
                upward = (feature["kind"] in ("port_warehouse", "ver_o_peso_market", "historic_facade")
                          and len(positions) == 4
                          and max(point[1] for point in positions) - min(point[1] for point in positions) > 2
                          and max(point[0] for point in positions) - min(point[0] for point in positions) > 5
                          and max(point[2] for point in positions) - min(point[2] for point in positions) > 15)
            if upward:
                start, middle, finish = positions[:3]
                normal_y = ((middle[2] - start[2]) * (finish[0] - start[0])
                            - (middle[0] - start[0]) * (finish[2] - start[2]))
                if abs(normal_y) < 1e-8 and feature["kind"] != "guajara_water":
                    continue
                assert normal_y > 0, feature["name"]
                roof_faces += feature["kind"] != "guajara_water"
    assert roof_faces >= 20
