import copy
import hashlib
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import city_centerline


def square():
    return [[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]]


def test_simplify_keeps_anchor_sections_and_closure():
    points = [[0, 0], [0.55, 0], [50, 0], [100, 0], [100, 100], [0, 100], [0, 0]]
    report = city_centerline.simplify_sections(points, [0, 2, 4, 5], 5)
    assert report["points"] == [[0, 0], [50, 0], [100, 0], [100, 100], [0, 100], [0, 0]]
    assert report["retained_source_indices"] == [0, 2, 3, 4, 5]
    assert report["removed_source_indices"] == [1]


@pytest.mark.parametrize("anchors,tolerance", [
    ([0, 1, 1, 3], 5), ([0, 2, 1], 5), ([0, 1, 4], 5), ([1, 2, 3], 5),
    ([0, 1], 5), ([0, 1, 2], -1), ([0, 1, 2], math.nan), ([0, 1, 2], math.inf),
])
def test_simplify_rejects_bad_anchor_indices_or_tolerance(anchors, tolerance):
    with pytest.raises(ValueError):
        city_centerline.simplify_sections(square(), anchors, tolerance)


def test_simplify_does_not_mutate_source():
    points = square()
    before = copy.deepcopy(points)
    city_centerline.simplify_sections(points, [0, 1, 2, 3], 5)
    assert points == before


@pytest.mark.parametrize("reverse", [False, True])
def test_square_fillet_has_exact_radius_and_tangent(reverse):
    points = square()[::-1] if reverse else square()
    primitives = city_centerline.fit_fillets(points, 18)
    assert len(primitives) == 8
    assert sum(primitive["length_metres"] for primitive in primitives) == pytest.approx(4 * 64 + 2 * math.pi * 18)
    arcs = [primitive for primitive in primitives if primitive["type"] == "arc"]
    assert len(arcs) == 4
    for arc in arcs:
        assert arc["radius_metres"] == 18
        assert arc["sweep_radians"] == pytest.approx(-math.pi / 2 if reverse else math.pi / 2)
        assert math.dist(arc["start"], arc["center"]) == pytest.approx(18)
        assert math.dist(arc["finish"], arc["center"]) == pytest.approx(18)
    station = 0
    for index, primitive in enumerate(primitives):
        following = primitives[(index + 1) % len(primitives)]
        assert primitive["finish"] == pytest.approx(following["start"])
        station += primitive["length_metres"]
        before = city_centerline.evaluate_path(primitives, station - 1e-8)
        after = city_centerline.evaluate_path(primitives, station + 1e-8)
        assert before["position"] == pytest.approx(after["position"], abs=1e-6)
        assert before["tangent"] == pytest.approx(after["tangent"], abs=1e-8)


def test_fillet_preserves_straight_and_near_collinear_sections():
    points = [[0, 0], [50, 0], [100, 0], [100, 100], [0, 100], [0, 0]]
    primitives = city_centerline.fit_fillets(points, 18)
    assert len([primitive for primitive in primitives if primitive["type"] == "arc"]) == 4
    assert sum(primitive["length_metres"] for primitive in primitives) == pytest.approx(4 * 64 + 2 * math.pi * 18)
    points[1][1] = 1e-10
    assert city_centerline.fit_fillets(points, 18)


@pytest.mark.parametrize("radius", [0, -1, math.nan, math.inf, True])
def test_fillet_rejects_bad_radius(radius):
    with pytest.raises(ValueError, match="radius"):
        city_centerline.fit_fillets(square(), radius)


@pytest.mark.parametrize("points", [
    [[0, 0], [30, 0], [30, 100], [0, 100], [0, 0]],
    [[0, 0], [100, 0], [1, 0.000001], [0, 100], [0, 0]],
    [[0, 0], [math.nan, 0], [100, 100], [0, 100], [0, 0]],
])
def test_fillet_rejects_short_edges_reversals_and_invalid_geometry(points):
    with pytest.raises(ValueError):
        city_centerline.fit_fillets(points, 18)


def test_path_wraps_position_and_tangent():
    primitives = city_centerline.fit_fillets(square(), 18)
    length = math.fsum(primitive["length_metres"] for primitive in primitives)
    start = city_centerline.evaluate_path(primitives, 0)
    assert start["tangent"] == pytest.approx([1, 0])
    for distance in (length, -length, length * 2):
        result = city_centerline.evaluate_path(primitives, distance)
        assert result["position"] == pytest.approx(start["position"], abs=1e-6)
        assert result["tangent"] == pytest.approx(start["tangent"], abs=1e-8)
    assert city_centerline.evaluate_path(primitives, -1e-8)["tangent"] == pytest.approx(start["tangent"], abs=1e-8)
    for distance in (math.inf, math.nan, True):
        with pytest.raises(ValueError):
            city_centerline.evaluate_path(primitives, distance)


def test_corridor_has_bounded_deviation_and_clearance():
    primitives = city_centerline.fit_fillets(square(), 18)
    report = city_centerline.validate_corridor(primitives, [{"distance_metres": 0, "width_metres": 12}], square(), 30)
    assert report["passed"]
    expected = 18 * (math.sqrt(2) - 1)
    assert report["deviation_lower_metres"] <= expected <= report["deviation_upper_metres"]
    assert report["deviation_upper_metres"] - report["deviation_lower_metres"] <= 0.01
    assert report["minimum_radius_metres"] == 18
    assert report["boundary_clearance_lower_metres"] > 0


def test_corridor_rejects_nonlocal_overlap():
    points = [[0, 0], [400, 0], [400, 400], [230, 400], [205, 300], [205, 100],
              [255, 60], [145, 60], [195, 100], [195, 300], [170, 400], [0, 400], [0, 0]]
    primitives = city_centerline.fit_fillets(points, 18)
    with pytest.raises(ValueError, match="boundary|corridor"):
        city_centerline.validate_corridor(primitives, [{"distance_metres": 0, "width_metres": 12}], points, 30)


def test_corridor_rejects_inside_radius_collapse():
    primitives = city_centerline.fit_fillets(square(), 18)
    with pytest.raises(ValueError, match="radius"):
        city_centerline.validate_corridor(primitives, [{"distance_metres": 0, "width_metres": 40}], square(), 30)


def test_corridor_rejects_excess_geographic_deviation():
    primitives = city_centerline.fit_fillets(square(), 18)
    with pytest.raises(ValueError, match="deviation"):
        city_centerline.validate_corridor(primitives, [{"distance_metres": 0, "width_metres": 12}], square(), 3)


def test_corridor_accepts_safe_width_transition():
    primitives = city_centerline.fit_fillets(square(), 18)
    total = sum(primitive["length_metres"] for primitive in primitives)
    widths = [{"distance_metres": 0, "width_metres": 12}, {"distance_metres": 40, "width_metres": 16},
              {"distance_metres": 230, "width_metres": 16}, {"distance_metres": 270, "width_metres": 12},
              {"distance_metres": total, "width_metres": 12}]
    with pytest.raises(ValueError, match="straight"):
        city_centerline.validate_corridor(primitives, widths, square(), 30)
    widths = [{"distance_metres": 0, "width_metres": 12}, {"distance_metres": 40, "width_metres": 16},
              {"distance_metres": 64 + 9 * math.pi, "width_metres": 16},
              {"distance_metres": 104 + 9 * math.pi, "width_metres": 12},
              {"distance_metres": total, "width_metres": 12}]
    assert city_centerline.validate_corridor(primitives, widths, square(), 30)["passed"]
    widths[1]["distance_metres"] = 39
    with pytest.raises(ValueError, match="40"):
        city_centerline.validate_corridor(primitives, widths, square(), 30)


@pytest.fixture
def authored_source(tmp_path):
    osm = tmp_path / "source.osm"
    plan = tmp_path / "city-plan.json"
    origin = [-1.45, -48.5]
    radius = 6371008.8
    coordinates = [[origin[0] - math.degrees(point[1] / radius),
                    origin[1] + math.degrees(point[0] / (radius * math.cos(math.radians(origin[0]))))]
                   for point in square()[:-1]]
    nodes = "".join(f'<node id="{100 + index}" lat="{latitude}" lon="{longitude}"/>'
                    for index, (latitude, longitude) in enumerate(coordinates))
    osm.write_text('<osm>' + nodes + '<way id="10"><nd ref="100"/><nd ref="101"/><nd ref="102"/>'
                   '<nd ref="103"/><nd ref="100"/><tag k="highway" v="residential"/></way></osm>')
    plan.write_text(json.dumps({"courses": [{"id": "belem", "name": "Fixture city",
                                           "route_waypoints_lat_lon": [
                                               {"label": str(index), "coordinate": coordinate}
                                               for index, coordinate in enumerate(coordinates)]}]}))
    route = {"name": "Fixture city", "route_xz_metres": square(), "route_node_ids": [100, 101, 102, 103, 100],
             "anchors": [{"node": 100 + index, "label": str(index)} for index in range(4)],
             "source_sha256": hashlib.sha256(osm.read_bytes()).hexdigest(),
             "plan_sha256": hashlib.sha256(plan.read_bytes()).hexdigest(),
             "projection": {"type": "local-equirectangular-metres", "origin_lat_lon": [-1.45, -48.5], "axes": ["east", "south"]},
             "attribution": "Fixture; no ROM data"}
    route_path = tmp_path / "route.json"
    route_path.write_text(json.dumps(route))
    design = {"format": "city-centerline-design-v1", "route_sha256": hashlib.sha256(route_path.read_bytes()).hexdigest(),
              "source_paths": {"osm": str(osm), "plan": str(plan)}, "simplification_metres": 5,
              "minimum_radius_metres": 18, "maximum_deviation_metres": 30,
              "widths": [{"distance_metres": 0, "width_metres": 12}], "omit_source_controls": []}
    design_path = tmp_path / "design.json"
    design_path.write_text(json.dumps(design))
    return route_path, design_path, osm


def test_build_is_deterministic_and_preserves_sources(authored_source, tmp_path):
    from build_city_centerline import build

    route_path, design_path, osm = authored_source
    before = {path: path.read_bytes() for path in (route_path, design_path, osm)}
    first, second = tmp_path / "first", tmp_path / "second"
    build(route_path, design_path, first)
    build(route_path, design_path, second)
    for name in ("centerline.json", "centerline.svg", "adaptations.json"):
        assert (first / name).read_bytes() == (second / name).read_bytes()
    report = json.loads((first / "centerline.json").read_text())
    assert report["format"] == "city-racing-centerline-v1"
    assert report["validation"]["passed"]
    assert [anchor["distance_from_first_anchor_metres"] for anchor in report["anchors"]] == sorted(
        anchor["distance_from_first_anchor_metres"] for anchor in report["anchors"])
    assert "offline" in (first / "centerline.svg").read_text().lower()
    assert all(path.read_bytes() == data for path, data in before.items())
    with pytest.raises(ValueError, match="exists"):
        build(route_path, design_path, first)


@pytest.mark.parametrize("corruption", ["route_binding", "osm_binding", "radius", "projection", "omit_anchor", "clearance", "deviation", "translated_route"])
def test_build_rejects_bad_inputs_before_export(authored_source, tmp_path, corruption):
    from build_city_centerline import build

    route_path, design_path, osm = authored_source
    design = json.loads(design_path.read_text())
    if corruption == "route_binding":
        design["route_sha256"] = "0" * 64
    elif corruption == "osm_binding":
        osm.write_text("<osm changed='true' />")
    elif corruption == "radius":
        design["minimum_radius_metres"] = 1
    elif corruption == "projection":
        route = json.loads(route_path.read_text())
        route["projection"]["axes"] = ["north", "east"]
        route_path.write_text(json.dumps(route))
        design["route_sha256"] = hashlib.sha256(route_path.read_bytes()).hexdigest()
    elif corruption == "omit_anchor":
        design["omit_source_controls"] = [{"source_index": 1, "reason": "Invalid anchor removal"}]
    elif corruption == "deviation":
        design["maximum_deviation_metres"] = 3
    elif corruption == "translated_route":
        route = json.loads(route_path.read_text())
        route["route_xz_metres"] = [[point[0] + 1000, point[1]] for point in route["route_xz_metres"]]
        route_path.write_text(json.dumps(route))
        design["route_sha256"] = hashlib.sha256(route_path.read_bytes()).hexdigest()
    else:
        design["widths"] = [{"distance_metres": 0, "width_metres": 40}]
    design_path.write_text(json.dumps(design))
    output = tmp_path / "rejected"
    with pytest.raises(ValueError):
        build(route_path, design_path, output)
    assert not output.exists()
