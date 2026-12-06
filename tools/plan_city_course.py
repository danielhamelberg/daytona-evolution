"""Draft an attributed closed street route; this does not build a playable ROM package."""

import argparse
import hashlib
import heapq
import html
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path


ROAD_TYPES = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street",
              "primary_link", "secondary_link", "tertiary_link"}


def project(coordinate, origin):
    latitude, longitude = coordinate
    origin_latitude, origin_longitude = origin
    if not all(math.isfinite(value) for value in (*coordinate, *origin)):
        raise ValueError("Coordinates must be finite")
    if not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
        raise ValueError("Invalid geographic coordinate")
    radius = 6371008.8
    return [radius * math.radians(longitude - origin_longitude) * math.cos(math.radians(origin_latitude)),
            -radius * math.radians(latitude - origin_latitude)]


def read_streets(path, origin):
    root = ET.parse(path).getroot()
    if root.tag != "osm":
        raise ValueError("Expected an OpenStreetMap XML extract")
    coordinates = {int(node.attrib["id"]): [float(node.attrib["lat"]), float(node.attrib["lon"])]
                   for node in root.findall("node")}
    positions = {node: project(coordinate, origin) for node, coordinate in coordinates.items()}
    graph, roads = {}, []
    for way in root.findall("way"):
        tags = {tag.attrib["k"]: tag.attrib["v"] for tag in way.findall("tag")}
        if tags.get("highway") not in ROAD_TYPES or tags.get("access") in ("private", "no"):
            continue
        nodes = [int(node.attrib["ref"]) for node in way.findall("nd")]
        if len(nodes) < 2 or any(node not in positions for node in nodes):
            continue
        road = {"way_id": int(way.attrib["id"]), "name": tags.get("name", "Unnamed street"), "nodes": nodes}
        roads.append(road)
        for first, second in zip(nodes, nodes[1:]):
            distance = math.dist(positions[first], positions[second])
            if distance <= 0:
                continue
            graph.setdefault(first, {})[second] = (distance, road["way_id"], road["name"])
            graph.setdefault(second, {})[first] = (distance, road["way_id"], road["name"])
    if not graph:
        raise ValueError("No eligible connected street edges")
    return coordinates, positions, graph, roads


def shortest_path(graph, start, finish, forbidden=()):
    forbidden = set(forbidden) - {start, finish}
    queue, costs, previous = [(0.0, start)], {start: 0.0}, {}
    while queue:
        cost, current = heapq.heappop(queue)
        if cost != costs[current]:
            continue
        if current == finish:
            path = [finish]
            while path[-1] != start:
                path.append(previous[path[-1]])
            return path[::-1]
        for following, (distance, _, _) in graph.get(current, {}).items():
            candidate = cost + distance
            if following not in forbidden and candidate < costs.get(following, math.inf):
                costs[following], previous[following] = candidate, current
                heapq.heappush(queue, (candidate, following))
    raise ValueError("No non-repeating street connection between the authored route anchors")


def closed_route(graph, anchors):
    if len(anchors) < 3 or len(set(anchors)) != len(anchors):
        raise ValueError("At least three distinct anchors are required")
    result = [anchors[0]]
    for index, start in enumerate(anchors):
        finish = anchors[(index + 1) % len(anchors)]
        forbidden = set(result[:-1]) | (set(anchors) - {start, finish})
        result.extend(shortest_path(graph, start, finish, forbidden)[1:])
    if result[0] != result[-1] or len(set(result[:-1])) != len(result) - 1:
        raise ValueError("Route is not a simple closed node loop")
    return result


def validate_closed_polyline(points):
    tolerance = 0.000001
    if not isinstance(points, (list, tuple)) or len(points) < 4:
        raise ValueError("Closed route needs at least three edges")
    for index, point in enumerate(points):
        if (not isinstance(point, (list, tuple)) or len(point) != 2
                or any(isinstance(value, bool) or not isinstance(value, (int, float))
                       or not math.isfinite(value) for value in point)):
            raise ValueError(f"Route point {index} must contain two finite coordinates")
    if tuple(points[0]) != tuple(points[-1]):
        raise ValueError("Route must close with an identical endpoint")
    edges = list(zip(points, points[1:]))
    lengths = [math.dist(start, finish) for start, finish in edges]
    for index, length in enumerate(lengths):
        if not math.isfinite(length) or length <= tolerance:
            raise ValueError(f"Route edge {index} has zero or invalid length")

    def orientation(start, finish, point):
        cross = ((finish[0] - start[0]) * (point[1] - start[1])
                 - (finish[1] - start[1]) * (point[0] - start[0]))
        if not math.isfinite(cross):
            raise ValueError("Route coordinates exceed planar arithmetic range")
        threshold = tolerance * math.dist(start, finish)
        return 1 if cross > threshold else -1 if cross < -threshold else 0

    def on_segment(start, finish, point):
        return (orientation(start, finish, point) == 0
                and all(min(start[axis], finish[axis]) - tolerance <= point[axis]
                        <= max(start[axis], finish[axis]) + tolerance for axis in (0, 1)))

    for first_index, (first_start, shared) in enumerate(edges):
        second_index = (first_index + 1) % len(edges)
        second_finish = edges[second_index][1]
        if on_segment(shared, first_start, second_finish) or on_segment(shared, second_finish, first_start):
            lower, upper = sorted((first_index, second_index))
            raise ValueError(f"Adjacent route edges {lower} and {upper} overlap or double back")
    checked = 0
    for first_index, (first_start, first_finish) in enumerate(edges):
        for second_index in range(first_index + 1, len(edges)):
            second_start, second_finish = edges[second_index]
            adjacent = second_index == first_index + 1 or (first_index == 0 and second_index == len(edges) - 1)
            if adjacent:
                continue
            checked += 1
            first_sides = (orientation(first_start, first_finish, second_start),
                           orientation(first_start, first_finish, second_finish))
            second_sides = (orientation(second_start, second_finish, first_start),
                            orientation(second_start, second_finish, first_finish))
            crossing = first_sides[0] * first_sides[1] < 0 and second_sides[0] * second_sides[1] < 0
            touching = (on_segment(first_start, first_finish, second_start)
                        or on_segment(first_start, first_finish, second_finish)
                        or on_segment(second_start, second_finish, first_start)
                        or on_segment(second_start, second_finish, first_finish))
            if crossing or touching:
                raise ValueError(f"Nonadjacent route edges {first_index} and {second_index} intersect or touch")
    return {"passed": True, "edge_count": len(edges), "length_metres": math.fsum(lengths),
            "minimum_edge_metres": min(lengths), "nonadjacent_pairs_checked": checked,
            "tolerance_metres": tolerance,
            "scope": "Planar street centerline only; road width, elevation and racing clearance are not checked"}


def render_map(positions, roads, route, anchors, labels, name):
    selected = [positions[node] for node in route]
    minimum = [min(point[axis] for point in selected) - 110 for axis in (0, 1)]
    maximum = [max(point[axis] for point in selected) + 110 for axis in (0, 1)]
    width, height = [maximum[axis] - minimum[axis] for axis in (0, 1)]
    def points(nodes):
        return " ".join(f"{positions[node][0]:.3f},{positions[node][1]:.3f}" for node in nodes)
    output = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{minimum[0]} {minimum[1]} {width} {height}" width="1100" height="1000">',
              f'<rect x="{minimum[0]}" y="{minimum[1]}" width="{width}" height="{height}" fill="#112832"/>',
              '<g fill="none" stroke="#48636b" stroke-width="3">']
    output.extend(f'<polyline points="{points(road["nodes"])}"><title>{html.escape(road["name"])}</title></polyline>' for road in roads)
    output.extend(['</g>', f'<polyline points="{points(route)}" fill="none" stroke="#ffcc65" stroke-width="9" stroke-linejoin="round"/>'])
    for index, (node, label) in enumerate(zip(anchors, labels), 1):
        horizontal, vertical = positions[node]
        output.append(f'<circle cx="{horizontal}" cy="{vertical}" r="10" fill="#1ef0cd"/><text x="{horizontal + 14}" y="{vertical - 10}" fill="white" font-family="sans-serif" font-size="14">{index}. {html.escape(label)}</text>')
    output.append(f'<text x="{minimum[0] + 20}" y="{minimum[1] + 30}" fill="white" font-family="sans-serif" font-size="22">{html.escape(name)} — street-route draft</text>')
    output.append(f'<text x="{minimum[0] + 20}" y="{maximum[1] - 25}" fill="#b7d1dc" font-family="sans-serif" font-size="12">© OpenStreetMap contributors · ODbL · Not an in-game screenshot or playable course</text></svg>')
    return "\n".join(output)


def build(osm, plan, output):
    if output.exists():
        raise ValueError("Output already exists")
    specification = json.loads(plan.read_text())
    course = next(course for course in specification["courses"] if course["id"] == "belem")
    waypoints = course["route_waypoints_lat_lon"]
    origin = waypoints[0]["coordinate"]
    coordinates, positions, graph, roads = read_streets(osm, origin)
    anchors, snaps = [], []
    for waypoint in waypoints:
        position = project(waypoint["coordinate"], origin)
        node = min(graph, key=lambda node: math.dist(positions[node], position))
        distance = math.dist(position, positions[node])
        if distance > 100:
            raise ValueError("Authored waypoint is too far from an eligible mapped street")
        anchors.append(node)
        snaps.append(dict(waypoint, node=node, distance_metres=distance, snapped_lat_lon=coordinates[node]))
    route = closed_route(graph, anchors)
    geometry = validate_closed_polyline([positions[node] for node in route])
    edges = [graph[first][second] for first, second in zip(route, route[1:])]
    report = {"status": "Geographic draft only; not compiled into Daytona", "name": course["name"],
              "source_sha256": hashlib.sha256(osm.read_bytes()).hexdigest(),
              "plan_sha256": hashlib.sha256(plan.read_bytes()).hexdigest(),
              "attribution": "© OpenStreetMap contributors, ODbL 1.0; https://www.openstreetmap.org/copyright",
              "projection": {"type": "local-equirectangular-metres", "origin_lat_lon": origin, "axes": ["east", "south"]},
              "length_metres": sum(edge[0] for edge in edges), "anchors": snaps,
              "route_node_ids": route, "route_xz_metres": [positions[node] for node in route],
              "planar_validation": geometry,
              "street_names": list(dict.fromkeys(edge[2] for edge in edges)),
              "limitations": ["Closed fictional race ignores normal one-way restrictions; no real road closure is implied.",
                              "Mapped centerlines are not surveys of widths, elevation, obstacles or available racing clearance.",
                              "No native road, collision, AI, models, minimap or laps are generated by this planning tool."]}
    output.mkdir(parents=True)
    (output / "route.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    (output / "route.svg").write_text(render_map(positions, roads, route, anchors, [point["label"] for point in waypoints], course["name"]))
    feature = {"type": "Feature", "properties": {"name": course["name"], "attribution": report["attribution"]},
               "geometry": {"type": "LineString", "coordinates": [[coordinates[node][1], coordinates[node][0]] for node in route]}}
    (output / "route.geojson").write_text(json.dumps(feature, ensure_ascii=False) + "\n")
    print(f"Geographic draft: {report['length_metres']:.1f} m, {len(route) - 1} edges; NOT a playable package")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.osm, args.plan, args.output)
