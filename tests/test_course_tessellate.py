import hashlib
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_layout import point_and_jacobian
import course_scene
from course_scene import decode_model, encode_model, shared_vertex_stream, signed
from course_tessellate import affected, alias_span, subdivide_composed
from verify_course_model_streams import inspect_stream


LAYOUT = {"type": "xz-composed-splines-v1", "x_by_z": [[-100, 0], [0, 40], [100, 0]],
          "z_by_x": [[-100, 0], [0, -30], [100, 0]], "speed_factor": 1}


def vertex(position):
    return {"position": list(position), "aux": [0, 127, 0], "uv": [position[0] * 2 + 300, position[2] * 3 + 300]}


def area(triangle):
    first, second, third = [point["position"] for point in triangle]
    return ((second[0] - first[0]) * (third[2] - first[2]) - (second[2] - first[2]) * (third[0] - first[0])) / 2


def test_adaptive_subdivision_preserves_area_winding_uv_and_sampled_map_accuracy():
    triangle = [vertex([-55, 0, -40]), vertex([35, 0, -25]), vertex([-10, 0, 50])]
    pieces = subdivide_composed(triangle, LAYOUT)
    assert 1 < len(pieces) < 4000
    assert sum(area(piece) for piece in pieces) == pytest.approx(area(triangle))
    for piece in pieces:
        assert area(piece) > 0
        for point in piece:
            assert point["uv"] == pytest.approx([point["position"][0] * 2 + 300, point["position"][2] * 3 + 300])
        for first in range(7):
            for second in range(7 - first):
                weights = [first / 6, second / 6, (6 - first - second) / 6]
                position = [sum(weight * point["position"][axis] for point, weight in zip(piece, weights)) for axis in range(3)]
                expected, _ = point_and_jacobian(position, LAYOUT)
                mapped = [point_and_jacobian(point["position"], LAYOUT)[0] for point in piece]
                linear = [sum(weight * point[axis] for point, weight in zip(mapped, weights)) for axis in range(3)]
                assert math.dist(linear, expected) < 0.06


def test_independent_neighbors_have_identical_shared_edge_vertices():
    first, second = vertex([-45, 0, -45]), vertex([45, 0, 45])
    halves = [[first, second, vertex([-45, 0, 45])], [second, first, vertex([70, 0, -45])]]
    boundaries = []
    for triangle in halves:
        pieces = subdivide_composed(triangle, LAYOUT)
        boundaries.append({round(point["position"][0], 8) for piece in pieces for point in piece
                           if abs(point["position"][0] - point["position"][2]) < 1e-8})
    assert len(boundaries[0]) > 2 and boundaries[0] == boundaries[1]


def test_control_knot_planes_and_outside_bands_are_handled():
    assert affected([[250, 0, 0], [260, 30, 0]], LAYOUT)
    triangle = [vertex([200, 0, 200]), vertex([500, 0, 200]), vertex([200, 0, 500])]
    assert subdivide_composed(triangle, LAYOUT) == [triangle]
    for tolerance, edge in ((0, 16), (0.05, 0), (math.nan, 16)):
        with pytest.raises(ValueError, match="parameters"):
            subdivide_composed(triangle, LAYOUT, tolerance, edge)


def test_thin_vertical_background_geometry_is_not_treated_as_a_road_triangle():
    triangle = [vertex([-650, 10, -350]), vertex([-400, 100, 250]), vertex([-400, 100.001, 250])]
    pieces = subdivide_composed(triangle, LAYOUT)
    assert 1 < len(pieces) < 5000
    assert all(all(math.isfinite(value) for point in piece for value in point["position"]) for piece in pieces)


def test_collinear_native_faces_remain_invisible_after_nonlinear_mapping():
    triangle = [vertex([-40, 0, 0]), vertex([0, 0, 0]), vertex([40, 0, 0])]
    pieces = subdivide_composed(triangle, LAYOUT)
    assert len(pieces) == 1 and pieces[0][0] == pieces[0][1]
    points = [point_and_jacobian(point["position"], LAYOUT)[0] for point in pieces[0]]
    assert points[0] == points[1]


def test_alias_guard_refines_only_coordinates_where_the_map_can_curve():
    triangle = [vertex([-2000, 0, 0]), vertex([-1000, 0, 0]), vertex([-1000, 100, 0])]
    assert affected([point["position"] for point in triangle], LAYOUT)
    assert alias_span(triangle[0]["position"], triangle[1]["position"], LAYOUT) == 0
    assert subdivide_composed(triangle, LAYOUT) == [triangle]
    assert alias_span([-1000, 0, -50], [-1000, 0, 50], LAYOUT) == 100
    assert alias_span([-150, 0, 0], [150, 0, 0], LAYOUT) == 300


def test_native_encoder_uses_full_position_for_composed_normals():
    triangle = [vertex([-45, 0, -30]), vertex([-40, 0, -30]), vertex([-45, 0, -25])]
    header = [0, 12, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400]
    locations = []

    def callback(normal, position):
        assert len(position) == 3
        locations.append(position)
        return [0, 1, 0]

    encoded, count = encode_model([{"vertices": triangle, "header": header}], [0, 0, 0], LAYOUT, normal_transform=callback)
    polygons, end = decode_model(bytes(0x400000) + encoded, 0x100000, [0, 0, 0])
    assert count == len(polygons) and len(locations) == count * 4 and end == 0x400000 + len(encoded)
    assert all([(signed(polygon["header"][axis + 1], 32) >> 8) / 4194304 for axis in range(3)] == [0, 1, 0] for polygon in polygons)


def test_native_vertex_sharing_preserves_cyclic_order_not_reversed_winding():
    first, second, third, fourth = [(index, 0, 0, 0) for index in range(4)]
    mask, decoded, emitted = shared_vertex_stream([first, third, fourth], [first, second, third])
    assert mask == 5 and decoded == [first, third, fourth] and emitted == [fourth]
    mask, decoded, emitted = shared_vertex_stream([first, second, fourth], [first, third, second])
    assert mask == 5 and emitted == [fourth]
    mask, decoded, emitted = shared_vertex_stream([second, first, fourth], [first, second, third])
    assert mask.bit_count() == 1
    assert decoded in ([second, first, fourth], [first, fourth, second], [fourth, second, first])


def test_compacted_native_models_decode_to_identical_triangles_and_materials(monkeypatch):
    triangle = [vertex([-55, 0, -40]), vertex([35, 0, -25]), vertex([-10, 0, 50])]
    source = [{"vertices": triangle, "header": [0, 12, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400]}]
    compact, count = encode_model(source, [0, 0, 0], LAYOUT)
    monkeypatch.setattr(course_scene, "shared_vertex_stream", lambda vertices, previous: (0, vertices, vertices))
    ordinary, ordinary_count = encode_model(source, [0, 0, 0], LAYOUT)
    assert count == ordinary_count and len(compact) < len(ordinary) * 0.9
    decoded, _ = decode_model(bytes(0x400000) + compact, 0x100000, [0, 0, 0])
    reference, _ = decode_model(bytes(0x400000) + ordinary, 0x100000, [0, 0, 0])
    assert any(polygon["header"][0] & 15 for polygon in decoded)
    for changed, expected in zip(decoded, reference):
        assert changed["header"][0] & ~15 == expected["header"][0]
        assert changed["header"][1:] == expected["header"][1:]
        vertices = expected["vertices"]
        assert changed["vertices"] in [vertices[index:] + vertices[:index] for index in range(3)]


def test_native_vertex_cache_is_not_reused_across_original_shading_modes():
    triangle = [vertex([-45, 0, -30]), vertex([-40, 0, -30]), vertex([-45, 0, -25])]
    flat = {"vertices": triangle, "header": [0, 4, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400]}
    smooth = {"vertices": triangle, "header": [0, 12, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400]}
    _, first_count = encode_model([flat], [0, 0, 0], LAYOUT)
    encoded, _ = encode_model([flat, smooth], [0, 0, 0], LAYOUT)
    decoded, _ = decode_model(bytes(0x400000) + encoded, 0x100000, [0, 0, 0])
    assert decoded[first_count]["header"][0] & 15 == 0


def test_standalone_native_stream_decoder_checks_bounds_hash_and_terminator():
    triangle = [vertex([-45, 0, -30]), vertex([-40, 0, -30]), vertex([-45, 0, -25])]
    source = [{"vertices": triangle, "header": [0, 0x1C, 0x40000000, 0, 0xFFFFFF00, 0, 0x800400]}]
    data, count = encode_model(source, [0, 0, 0], LAYOUT)
    model = {"origin": [0, 0, 0], "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "polygons": count}
    report = inspect_stream(data, model)
    assert report["renderer_vertices"] == count * 6 and report["polygons"] == count
    for change in ({"sha256": "0" * 64}, {"polygons": count + 1}, {"origin": [0, math.nan, 0]}):
        with pytest.raises(ValueError):
            inspect_stream(data, dict(model, **change))
    with pytest.raises(ValueError):
        decode_model(data[:-1], 0x100000, [0, 0, 0], base_offset=0x400000)
    with pytest.raises(ValueError, match="bounds"):
        decode_model(data, 0x100000, [0, 0, 0], base_offset=1)
