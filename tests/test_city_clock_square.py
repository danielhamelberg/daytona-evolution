import math
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))


def _scene(ribbon=()):
    from city_scenery import _Scenery

    return _Scenery(ribbon)


def test_clock_square_is_compact_original_landmark():
    from city_clock_square import clock_square

    scene = _scene()
    clock_square(scene)

    assert len(scene.features) == 1
    feature = scene.features[0]
    assert feature["kind"] == "clock_square"
    assert 200 <= feature["polygon_count"] <= 900
    assert feature["polygon_count"] == len(scene.polygons)
    bounds = feature["bounds"]
    assert bounds["max"][0] - bounds["min"][0] <= 26
    assert bounds["max"][2] - bounds["min"][2] <= 26
    assert bounds["min"][1] >= 0
    assert bounds["max"][1] == pytest.approx(12)
    assert all(len(polygon["positions"]) in (3, 4) for polygon in scene.polygons)
    assert all(math.isfinite(value) for polygon in scene.polygons
               for position in polygon["positions"] for value in position)


def test_clock_has_four_round_faces_and_outward_hands():
    from city_clock_square import clock_square

    scene = _scene()
    clock_square(scene)
    for axis in (0, 2):
        for side in (-1, 1):
            face_triangles = []
            hand_polygons = []
            for polygon in scene.polygons:
                positions = polygon["positions"]
                if not all(9.1 <= point[1] <= 10.9 for point in positions):
                    continue
                if max(point[axis] for point in positions) - min(point[axis] for point in positions) > 1e-8:
                    continue
                distance = side * positions[0][axis]
                if len(positions) == 3 and 1.3 <= distance <= 1.45:
                    face_triangles.append(polygon)
                if len(positions) == 4 and distance > 1.45:
                    hand_polygons.append(polygon)
            assert len(face_triangles) >= 12
            assert len(hand_polygons) >= 2
            assert all(side * polygon["positions"][0][axis] > 1.3
                       for polygon in hand_polygons)


def test_clock_has_four_corner_lamps_and_no_coplanar_faces():
    from city_clock_square import clock_square

    scene = _scene()
    clock_square(scene)
    for sign_x in (-1, 1):
        for sign_z in (-1, 1):
            assert any(all(sign_x * point[0] > 8 and sign_z * point[2] > 8
                           for point in polygon["positions"])
                       and max(point[1] for point in polygon["positions"]) >= 4
                       for polygon in scene.polygons)
    signatures = [tuple(sorted(tuple(round(value, 6) for value in point)
                               for point in polygon["positions"])) for polygon in scene.polygons]
    assert len(signatures) == len(set(signatures))


def test_clock_square_obeys_eight_metre_road_clearance():
    from city_clock_square import clock_square

    clear_road = [[[22, 0, -2], [25, 0, -2], [25, 0, 2], [22, 0, 2]]]
    scene = _scene(clear_road)
    clock_square(scene)
    assert scene.features[0]["road_clearance_metres"] >= 8

    close_road = [[[18, 0, -2], [20, 0, -2], [20, 0, 2], [18, 0, 2]]]
    with pytest.raises(ValueError, match="clearance"):
        clock_square(_scene(close_road))
