import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from plan_city_course import build, closed_route, project, read_streets, shortest_path, validate_closed_polyline


def ring():
    graph = {node: {} for node in range(6)}
    for node in graph:
        following = (node + 1) % len(graph)
        graph[node][following] = graph[following][node] = (1.0, 100 + node, "Mapped street")
    return graph


def test_closed_route_follows_real_edges_without_reusing_nodes():
    graph = ring()
    route = closed_route(graph, [0, 2, 4])
    assert route == [0, 1, 2, 3, 4, 5, 0]
    assert all(finish in graph[start] for start, finish in zip(route, route[1:]))


def test_route_rejects_duplicate_anchors_and_dead_ends():
    with pytest.raises(ValueError, match="distinct"):
        closed_route(ring(), [0, 2, 0])
    graph = ring()
    graph[6] = {2: (1.0, 200, "Dead end")}
    graph[2][6] = (1.0, 200, "Dead end")
    with pytest.raises(ValueError, match="connection"):
        closed_route(graph, [0, 6, 4])


def test_shortest_path_respects_forbidden_nodes():
    assert shortest_path(ring(), 0, 2, forbidden={1}) == [0, 5, 4, 3, 2]
    with pytest.raises(ValueError, match="connection"):
        shortest_path(ring(), 0, 2, forbidden={1, 5})


def test_projection_has_metric_scale_and_east_south_axes():
    origin = [-1.45, -48.50]
    assert project(origin, origin) == [0, 0]
    east = project([-1.45, -48.499], origin)
    north = project([-1.449, -48.50], origin)
    assert east[0] == pytest.approx(111.1950802335 * math.cos(math.radians(origin[0])))
    assert north[1] == pytest.approx(-111.1950802335)
    with pytest.raises(ValueError):
        project([math.nan, 0], origin)


def test_street_reader_excludes_footways_and_private_roads(tmp_path):
    source = tmp_path / "streets.osm"
    source.write_text('''<osm><node id="1" lat="-1.45" lon="-48.5"/>
<node id="2" lat="-1.45" lon="-48.499"/><node id="3" lat="-1.449" lon="-48.499"/>
<way id="10"><nd ref="1"/><nd ref="2"/><tag k="highway" v="secondary"/><tag k="name" v="Public"/></way>
<way id="11"><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/></way>
<way id="12"><nd ref="1"/><nd ref="3"/><tag k="highway" v="residential"/><tag k="access" v="private"/></way>
</osm>''')
    _, _, graph, roads = read_streets(source, [-1.45, -48.5])
    assert set(graph) == {1, 2}
    assert [road["way_id"] for road in roads] == [10]


@pytest.mark.parametrize("points", [
    [[0, 0], [4, 0], [0, 3], [0, 0]],
    [[0, 0], [4, 0], [4, 3], [0, 3], [0, 0]],
    [[0, 0], [2, 0], [4, 0], [4, 3], [0, 3], [0, 0]],
    [[2, 0], [4, 0], [4, 3], [0, 3], [0, 0], [2, 0]],
    [[0, 0], [4, 0], [4, 3], [2, 1], [0, 3], [0, 0]],
    [[0, 0], [2, 0], [2, 2], [4, 2], [4, 0], [6, 0], [6, 4], [0, 4], [0, 0]],
    [[0, 0], [4, 0], [4, 3], [2, 0.00001], [0, 3], [0, 0]],
])
def test_planar_validation_accepts_simple_concave_and_collinear_loops(points):
    report = validate_closed_polyline(points)
    count = len(points) - 1
    assert report["passed"]
    assert report["edge_count"] == count
    assert report["length_metres"] == pytest.approx(sum(math.dist(start, finish) for start, finish in zip(points, points[1:])))
    assert report["nonadjacent_pairs_checked"] == count * (count - 3) // 2
    assert validate_closed_polyline(points[::-1])["passed"]


@pytest.mark.parametrize("points, message", [
    ([[0, 0], [4, 4], [0, 4], [4, 0], [0, 0]], "edges 0 and 2 intersect"),
    ([[0, 0], [4, 0], [4, 3], [2, 0], [0, 3], [0, 0]], "edges 0 and 2 intersect"),
    ([[0, 0], [4, 0], [4, 3], [2, 0.0000005], [0, 3], [0, 0]], "edges 0 and 2 intersect"),
    ([[0, 0], [4, 0], [4, 3], [0, 0], [-4, 3], [-4, 0], [0, 0]], "edges 0 and 2 intersect"),
    ([[0, 0], [4, 0], [4, 3], [1, 0], [3, 0], [0, 3], [0, 0]], "edges 0 and 2 intersect"),
    ([[0, 0], [4, 0], [2, 0], [2, 3], [0, 3], [0, 0]], "Adjacent route edges 0 and 1 overlap"),
    ([[0, 0], [4, 0], [4, 3], [0, 3], [2, 0], [0, 0]], "Adjacent route edges 0 and 4 overlap"),
    ([[0, 0], [4, 0], [4, 0], [0, 3], [0, 0]], "edge 1 has zero"),
    ([[0, 0], [0.0000001, 0], [4, 3], [0, 3], [0, 0]], "edge 0 has zero"),
    ([[0, 0], [4, 0], [0, 3], [0, 1]], "identical endpoint"),
    ([[0, 0], [4, 0], [0, 0]], "at least three edges"),
    ([[0, 0], [math.nan, 0], [0, 3], [0, 0]], "point 1 must contain two finite"),
    ([[0, 0], [4, math.inf], [0, 3], [0, 0]], "point 1 must contain two finite"),
    ([[0, 0], [4, 0, 1], [0, 3], [0, 0]], "point 1 must contain two finite"),
])
def test_planar_validation_rejects_bad_geometry(points, message):
    with pytest.raises(ValueError, match=message):
        validate_closed_polyline(points)


@pytest.mark.parametrize("coordinates, valid", [
    ([[-1.45, -48.50], [-1.449, -48.499], [-1.449, -48.50], [-1.45, -48.499]], False),
    ([[-1.45, -48.50], [-1.449, -48.50], [-1.449, -48.499], [-1.45, -48.499]], True),
])
def test_build_validates_geometry_before_export(tmp_path, coordinates, valid):
    source = tmp_path / "crossing.osm"
    nodes = "".join(f'<node id="{index}" lat="{latitude}" lon="{longitude}"/>'
                    for index, (latitude, longitude) in enumerate(coordinates))
    source.write_text('<osm>' + nodes + '<way id="10"><nd ref="0"/><nd ref="1"/><nd ref="2"/>'
                      '<nd ref="3"/><nd ref="0"/><tag k="highway" v="residential"/></way></osm>')
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"courses": [{"id": "belem", "name": "Fixture", "route_waypoints_lat_lon": [
        {"label": str(index), "coordinate": coordinate} for index, coordinate in enumerate(coordinates)]}]}))
    output = tmp_path / "draft"
    if not valid:
        with pytest.raises(ValueError, match="edges 0 and 2 intersect"):
            build(source, plan, output)
        assert not output.exists()
    else:
        build(source, plan, output)
        report = json.loads((output / "route.json").read_text())
        assert report["planar_validation"]["passed"]
        assert report["planar_validation"]["edge_count"] == 4
        assert (output / "route.svg").is_file()
        assert json.loads((output / "route.geojson").read_text())["geometry"]["type"] == "LineString"
        with pytest.raises(ValueError, match="already exists"):
            build(source, plan, output)
