import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def test_original_faces_round_trip_with_native_quantization():
    from city_models import encode_faces
    from course_scene import decode_model
    faces = [{"positions": [[2, 3, 4], [8, 3, 4], [8, 3, 9]], "color": [20, 40, 60]},
             {"positions": [[2, 3, 4], [8, 3, 4], [8, 3, 9], [2, 3, 9]], "color": [90, 80, 70]}]
    payload, vertices = encode_faces(faces, [1, 2, 3])
    decoded, end = decode_model(payload, 0x100000, [1, 2, 3], base_offset=0x400000)
    assert end == 0x400000 + len(payload)
    assert vertices == 18
    assert [face["header"][4] >> 8 for face in decoded] == [0x14283C, 0x5A5046]
    assert [[vertex["position"] for vertex in face["vertices"]] for face in decoded] == [face["positions"] for face in faces]


@pytest.mark.parametrize("position", [[math.nan, 0, 0], [5000, 0, 0], [0, math.inf, 0]])
def test_faces_reject_invalid_native_coordinates(position):
    from city_models import encode_faces
    with pytest.raises(ValueError):
        encode_faces([{"positions": [position, [1, 0, 0], [0, 0, 1]], "color": [1, 2, 3]}], [0, 0, 0])


def test_faces_reject_empty_and_invalid_colors():
    from city_models import encode_faces
    with pytest.raises(ValueError):
        encode_faces([], [0, 0, 0])
    with pytest.raises(ValueError):
        encode_faces([{"positions": [[0, 0, 0]] * 3, "color": [256, 0, 0]}], [0, 0, 0])


def test_spatial_assignment_retains_every_face_once():
    from city_models import assign_faces
    faces = [{"positions": [[value, 0, 0], [value + 1, 0, 0], [value, 0, 1]], "color": [1, 2, 3]} for value in (0, 2, 10)]
    groups = assign_faces(faces, [[0, 0, 0], [10, 0, 0]])
    assert groups == [faces[:2], faces[2:]]


def test_collision_faces_preserve_native_vertices():
    from city_models import collision_faces
    surfaces = [{"vertices": [[0, 1, 0], [1, 1, 0], [1, 2, 1], [0, 2, 1]], "flags": 0x8124}]
    assert collision_faces({"surfaces": surfaces})[0]["positions"] == surfaces[0]["vertices"]


def test_city_terrain_uses_urban_ground_not_stock_desert_colors():
    from city_models import collision_faces, city_ground
    quad = [[0, 0, 0], [10, 0, 0], [10, 0, 10], [0, 0, 10]]
    course = {"ribbon": [quad], "surfaces": [{"vertices": quad, "flags": 0x9D00}]}
    assert collision_faces(course)[0]["color"] == [139, 148, 128]
    assert city_ground(course)[0]["color"] == [139, 148, 128]


def test_road_markings_follow_banked_native_ribbon_without_changing_it():
    from city_models import road_markings
    quad = [[10, 2, 0], [-10, 0, 0], [-10, 0, 8], [10, 2, 8]]
    course = {"ribbon": [quad]}
    faces = road_markings(course)
    assert len(faces) >= 3
    for face in faces:
        for horizontal, height, depth in face["positions"]:
            assert -10 <= horizontal <= 10 and 0 <= depth <= 8
            assert height == pytest.approx((horizontal + 10) / 10 + 0.025)
    assert course["ribbon"] == [quad]


def test_city_ground_has_no_holes_and_stays_below_collision():
    from city_models import city_ground
    course = {"ribbon": [[[10, 0, 0], [-10, 0, 0], [-10, 0, 8], [10, 0, 8]]]}
    faces = city_ground(course)
    assert len(faces) >= 16
    assert all(math.dist(face["positions"][0], face["positions"][1]) <= 64 for face in faces)
    assert all(point[1] == -2 for face in faces for point in face["positions"])
    area = sum(abs((face["positions"][1][0] - face["positions"][0][0])
                   * (face["positions"][3][2] - face["positions"][0][2])) for face in faces)
    assert area == pytest.approx((20 + 220) * (8 + 220))


def test_original_sky_closes_around_course_without_crossing_driving_space():
    from city_models import city_sky
    faces = city_sky()
    assert len(faces) == 32 * 64 + 32
    for face in faces[:32 * 64]:
        assert all(math.hypot(point[0], point[2]) == pytest.approx(650) for point in face["positions"])
    assert faces[0]["positions"][0] == faces[31 * 64]["positions"][1]
    assert all(point[1] == 630 for face in faces[-32:] for point in face["positions"])
