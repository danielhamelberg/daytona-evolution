import math
import sys
from pathlib import Path

import pytest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def scene_with_road(road_x=40):
    from city_scenery import _Scenery

    return _Scenery([[(road_x, 0, -3), (road_x + 2, 0, -3),
                      (road_x + 2, 0, 3), (road_x, 0, 3)]])


def all_positions(scene):
    return [point for polygon in scene.polygons for point in polygon["positions"]]


def tower_polygons(scene):
    first = 0
    for feature in scene.features:
        polygons = scene.polygons[first:first + feature["polygon_count"]]
        first += feature["polygon_count"]
        if feature["kind"] == "market_tower":
            center_x = (feature["bounds"]["min"][0] + feature["bounds"]["max"][0]) / 2
            center_z = (feature["bounds"]["min"][2] + feature["bounds"]["max"][2]) / 2
            yield center_x, center_z, polygons


def horizontal_normal(polygon):
    first, second, third = polygon["positions"][:3]
    edge_one = [second[index] - first[index] for index in range(3)]
    edge_two = [third[index] - first[index] for index in range(3)]
    return (edge_one[1] * edge_two[2] - edge_one[2] * edge_two[1],
            edge_one[0] * edge_two[1] - edge_one[1] * edge_two[0])


def test_market_has_four_pointed_towers_and_bounded_native_geometry():
    from city_architecture import market

    scene = scene_with_road()
    market(scene)
    kinds = [feature["kind"] for feature in scene.features]
    assert kinds.count("ver_o_peso_market") == 1
    assert kinds.count("market_tower") == 4
    assert 400 < len(scene.polygons) < 2000
    positions = all_positions(scene)
    assert min(point[0] for point in positions) >= -21.1
    assert max(point[0] for point in positions) <= 21.1
    assert min(point[2] for point in positions) >= -28.1
    assert max(point[2] for point in positions) <= 28.1
    assert min(point[1] for point in positions) == 0
    assert max(point[1] for point in positions) == 26
    assert all(feature["road_clearance_metres"] >= 8 for feature in scene.features)
    assert all(len(polygon["positions"]) in (3, 4) and len(polygon["color"]) == 3
               and all(0 <= channel <= 255 for channel in polygon["color"])
               and all(math.isfinite(value) for point in polygon["positions"] for value in point)
               for polygon in scene.polygons)


def test_market_has_curved_arch_openings_on_front_back_and_sides():
    from city_architecture import market

    scene = scene_with_road()
    market(scene)
    dark_faces = [polygon for polygon in scene.polygons if max(polygon["color"]) < 110]
    for axis, side in ((0, -1), (0, 1), (2, -1), (2, 1)):
        curved_heights = {round(point[1], 2) for polygon in dark_faces
                          if len(polygon["positions"]) == 3
                          and all(side * point[axis] > (19 if axis == 0 else 26)
                                  for point in polygon["positions"])
                          for point in polygon["positions"] if 6 < point[1] < 10}
        assert len(curved_heights) >= 3, (axis, side)


def test_tower_walls_spires_windows_and_trim_face_radially_outward():
    from city_architecture import market

    scene = scene_with_road()
    market(scene)
    for center_x, center_z, polygons in tower_polygons(scene):
        for polygon in polygons:
            normal_x, normal_z = horizontal_normal(polygon)
            middle_x = sum(point[0] for point in polygon["positions"]) / len(polygon["positions"])
            middle_z = sum(point[2] for point in polygon["positions"]) / len(polygon["positions"])
            assert normal_x * (middle_x - center_x) + normal_z * (middle_z - center_z) > 0


def test_tower_trim_and_window_crossbars_do_not_share_wall_planes():
    from city_architecture import market

    scene = scene_with_road()
    market(scene)
    for center_x, center_z, polygons in tower_polygons(scene):
        wall = next(polygon for polygon in polygons
                    if min(point[1] for point in polygon["positions"]) == 0
                    and max(point[1] for point in polygon["positions"]) == 17)
        wall_radius = math.dist((wall["positions"][0][0], wall["positions"][0][2]),
                                (center_x, center_z))
        trim = [polygon for polygon in polygons
                if (min(point[1] for point in polygon["positions"]),
                    max(point[1] for point in polygon["positions"]))
                in ((4.1, 4.55), (13.7, 14.15), (16.4, 17))]
        assert len(trim) == 24
        for polygon in trim:
            for point in polygon["positions"]:
                assert math.dist((point[0], point[2]), (center_x, center_z)) == pytest.approx(
                    wall_radius + 0.025, abs=1e-6)
        windows = [polygon for polygon in polygons
                   if (min(point[1] for point in polygon["positions"]),
                       max(point[1] for point in polygon["positions"])) == (8, 12.8)]
        crossbars = [polygon for polygon in polygons
                     if (min(point[1] for point in polygon["positions"]),
                         max(point[1] for point in polygon["positions"])) == (10.3, 10.48)]
        assert len(windows) == len(crossbars) == 8
        for window, crossbar in zip(windows, crossbars):
            def radial_middle(polygon):
                positions = polygon["positions"]
                middle_x = sum(point[0] for point in positions) / len(positions)
                middle_z = sum(point[2] for point in positions) / len(positions)
                return math.dist((middle_x, middle_z), (center_x, center_z))

            assert radial_middle(crossbar) - radial_middle(window) == pytest.approx(0.02, abs=1e-6)


def test_roof_ribs_float_above_pitched_roof_and_stop_short_of_ridge():
    from city_architecture import market

    scene = scene_with_road()
    market(scene)
    ribs = [polygon for polygon in scene.polygons
            if len(polygon["positions"]) == 4
            and min(point[1] for point in polygon["positions"]) >= 11
            and max(point[2] for point in polygon["positions"])
            - min(point[2] for point in polygon["positions"]) < 0.3
            and max(point[0] for point in polygon["positions"])
            - min(point[0] for point in polygon["positions"]) > 20
            and max(point[1] for point in polygon["positions"])
            - min(point[1] for point in polygon["positions"]) > 5.8]
    assert len(ribs) == 40
    for polygon in ribs:
        for position_x, height, _ in polygon["positions"]:
            roof_height = 11 + 6 * (1 - abs(position_x) / 21)
            assert height - roof_height == pytest.approx(0.025, abs=1e-6)
            assert abs(position_x) >= 0.3


def test_facade_has_three_floors_windows_balconies_and_tiles_on_every_face():
    from city_architecture import facade

    scene = scene_with_road()
    facade(scene)
    assert [feature["kind"] for feature in scene.features] == ["historic_facade"]
    assert 150 < len(scene.polygons) < 500
    positions = all_positions(scene)
    assert min(point[0] for point in positions) >= -9.1
    assert max(point[0] for point in positions) <= 9.1
    assert min(point[2] for point in positions) >= -10.6
    assert max(point[2] for point in positions) <= 10.6
    assert min(point[1] for point in positions) == 0
    assert max(point[1] for point in positions) <= 21
    dark_faces = [polygon for polygon in scene.polygons if max(polygon["color"]) < 130]
    tile_faces = [polygon for polygon in scene.polygons
                  if polygon["color"][2] > polygon["color"][0] + 25
                  and max(point[1] for point in polygon["positions"]) <= 2.6]
    for axis, side in ((0, -1), (0, 1), (2, -1), (2, 1)):
        window_floors = {round(min(point[1] for point in polygon["positions"]) // 5)
                         for polygon in dark_faces
                         if all(side * point[axis] > (8 if axis == 0 else 9.5)
                                for point in polygon["positions"])
                         and min(point[1] for point in polygon["positions"]) > 2}
        assert len(window_floors) >= 3, (axis, side)
        assert any(all(side * point[axis] > (8 if axis == 0 else 9.5)
                       for point in polygon["positions"]) for polygon in tile_faces), (axis, side)


def test_facade_shutters_and_balcony_rails_are_visible_on_all_sides():
    from city_architecture import facade

    scene = scene_with_road()
    facade(scene)
    for axis, side in ((0, -1), (0, 1), (2, -1), (2, 1)):
        shutters = [polygon for polygon in scene.polygons
                    if polygon["color"][2] > polygon["color"][0] + 45
                    and 2.5 < min(point[1] for point in polygon["positions"]) < 16
                    and all(side * point[axis] > (8 if axis == 0 else 9.5)
                            for point in polygon["positions"])]
        rails = [polygon for polygon in scene.polygons
                 if max(polygon["color"]) < 120
                 and 7.5 < min(point[1] for point in polygon["positions"]) < 9.2
                 and all(side * point[axis] >= (8.95 if axis == 0 else 10.45)
                         for point in polygon["positions"])]
        assert len(shutters) >= 6, (axis, side)
        assert len(rails) >= 3, (axis, side)


def test_facade_number_selects_a_pastel_without_changing_footprint():
    from city_architecture import facade

    scenes = [scene_with_road() for _ in range(3)]
    facade(scenes[0])
    facade(scenes[1], number=2)
    facade(scenes[2], number=3)
    assert len({tuple(scene.polygons[0]["color"]) for scene in scenes}) == 3
    assert all(scene.features[0]["bounds"] == scenes[0].features[0]["bounds"]
               for scene in scenes[1:])


def test_architecture_uses_scene_transform_and_rejects_road_overlap():
    from city_architecture import facade, market

    scene = scene_with_road(road_x=100)
    scene.transform = lambda point: [point[0] + 50, point[1], point[2] - 60]
    market(scene)
    assert min(point[0] for point in all_positions(scene)) > 28
    assert max(point[2] for point in all_positions(scene)) < -31
    facade(scene)
    assert all(feature["road_clearance_metres"] >= 8 for feature in scene.features)

    with pytest.raises(ValueError, match="clearance"):
        market(scene_with_road(road_x=17))
