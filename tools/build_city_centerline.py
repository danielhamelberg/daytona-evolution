"""Build a checked offline racing corridor; no ROM or native game data is written."""

import argparse
import hashlib
import html
import json
import math
from pathlib import Path
import tempfile

from city_centerline import build_centerline, evaluate_path, width_at
from plan_city_course import project, read_streets, validate_closed_polyline


ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_geographic_binding(route, osm_path, plan_path):
    specification = json.loads(plan_path.read_text())
    course = next((course for course in specification["courses"] if course["id"] == route.get("course_id", "belem")), None)
    if course is None or course["name"] != route.get("name"):
        raise ValueError("Source plan does not match the route course")
    origin = course["route_waypoints_lat_lon"][0]["coordinate"]
    projection = route.get("projection", {})
    if (projection.get("type") != "local-equirectangular-metres" or projection.get("axes") != ["east", "south"]
            or projection.get("origin_lat_lon") != origin):
        raise ValueError("Route projection does not match its geographic plan")
    _, positions, graph, _ = read_streets(osm_path, origin)
    points, nodes = route["route_xz_metres"], route["route_node_ids"]
    validate_closed_polyline(points)
    if len(points) != len(nodes):
        raise ValueError("Source node IDs do not match route coordinates")
    for index, (node, point) in enumerate(zip(nodes, points)):
        if (isinstance(node, bool) or not isinstance(node, int) or node not in graph
                or math.dist(point, positions[node]) > 1e-6):
            raise ValueError(f"Route point {index} does not match its mapped OSM node")
    for index, (start, finish) in enumerate(zip(nodes, nodes[1:])):
        if finish not in graph[start]:
            raise ValueError(f"Route edge {index} is not an eligible mapped street")
    waypoints = course["route_waypoints_lat_lon"]
    if len(route["anchors"]) != len(waypoints):
        raise ValueError("Route anchors do not match the geographic plan")
    anchor_nodes = []
    for anchor, waypoint in zip(route["anchors"], waypoints):
        position = project(waypoint["coordinate"], origin)
        node = min(graph, key=lambda candidate: math.dist(positions[candidate], position))
        if (anchor["node"] != node or anchor["label"] != waypoint["label"]
                or math.dist(position, positions[node]) > 100):
            raise ValueError("Route anchor does not match its mapped plan waypoint")
        anchor_nodes.append(node)
    return {"verified": True, "coordinate_tolerance_metres": 1e-6, "mapped_edges": len(nodes) - 1,
            "anchor_nodes": anchor_nodes}


def render_preview(artifact, route):
    total = artifact["validation"]["length_metres"]
    samples = [evaluate_path(artifact["primitives"], total * index / math.ceil(total / 2))
               for index in range(math.ceil(total / 2) + 1)]
    boundaries = []
    for side in (-1, 1):
        boundary = []
        for sample in samples:
            position, tangent = sample["position"], sample["tangent"]
            half = width_at(artifact["widths"], sample["distance_metres"]) / 2
            boundary.append([position[0] - side * tangent[1] * half, position[1] + side * tangent[0] * half])
        boundaries.append(boundary)
    source = route["route_xz_metres"]
    minimum = [min(point[axis] for point in source) - 80 for axis in (0, 1)]
    maximum = [max(point[axis] for point in source) + 80 for axis in (0, 1)]
    size = [maximum[axis] - minimum[axis] for axis in (0, 1)]
    def polyline(points):
        return " ".join(f"{point[0]:.4f},{point[1]:.4f}" for point in points)
    road = " ".join("M " + " L ".join(f"{point[0]:.4f},{point[1]:.4f}" for point in boundary) + " Z"
                    for boundary in boundaries)
    output = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="1150" viewBox="{minimum[0]} {minimum[1]} {size[0]} {size[1]}">',
              f'<rect x="{minimum[0]}" y="{minimum[1]}" width="{size[0]}" height="{size[1]}" fill="#112832"/>',
              f'<text x="{minimum[0] + 15}" y="{minimum[1] + 22}" fill="white" font-family="sans-serif" font-size="17">{html.escape(artifact["name"])}</text>',
              f'<text x="{minimum[0] + 15}" y="{minimum[1] + 43}" fill="#b7d1dc" font-family="sans-serif" font-size="12">Offline racing corridor · uncompiled · {total:.1f} m · radius ≥18 m</text>',
              f'<polyline points="{polyline(source)}" fill="none" stroke="#718891" stroke-width="2" stroke-dasharray="5,5"/>',
              f'<path d="{road}" fill="#ffcc65" fill-rule="evenodd"/>']
    for anchor in artifact["anchors"]:
        position = evaluate_path(artifact["primitives"], anchor["distance_metres"])["position"]
        output.append(f'<circle cx="{position[0]}" cy="{position[1]}" r="7" fill="#1ef0cd"/>'
                      f'<text x="{position[0] + 10}" y="{position[1] - 12}" fill="white" font-family="sans-serif" font-size="12">{html.escape(anchor["label"])}</text>')
    output.append(f'<text x="{minimum[0] + 15}" y="{maximum[1] - 20}" fill="#b7d1dc" font-family="sans-serif" font-size="10">{html.escape(artifact["attribution"])}</text></svg>')
    return "\n".join(output)


def read_bound_inputs(route_path, design_path):
    route = json.loads(route_path.read_text())
    design = json.loads(design_path.read_text())
    if design.get("route_sha256") != sha256(route_path):
        raise ValueError("Route binding is stale or mismatched")
    sources = design.get("source_paths", {})
    if not isinstance(sources, dict) or set(sources) != {"osm", "plan"}:
        raise ValueError("Design must identify its OSM and plan source paths")
    resolved_sources = {}
    for name, binding in (("osm", "source_sha256"), ("plan", "plan_sha256")):
        source = Path(sources[name]).expanduser()
        source = source if source.is_absolute() else ROOT / source
        if sha256(source) != route.get(binding):
            raise ValueError(f"Stale source binding: {name}")
        resolved_sources[name] = source
    geographic_validation = verify_geographic_binding(route, resolved_sources["osm"], resolved_sources["plan"])
    return route, design, geographic_validation


def build(route_path, design_path, output):
    if output.exists():
        raise ValueError("Output already exists")
    route, design, geographic_validation = read_bound_inputs(route_path, design_path)
    artifact = build_centerline(route, design)
    artifact["design"] = design
    artifact["source_binding"]["design_sha256"] = sha256(design_path)
    artifact["source_binding"]["geographic_validation"] = geographic_validation
    artifact["generator_sha256"] = {name: sha256(Path(__file__).parent / name)
                                    for name in ("city_centerline.py", "build_city_centerline.py", "plan_city_course.py")}
    svg = render_preview(artifact, route)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".city-centerline-", dir=output.parent) as temporary:
        staging = Path(temporary) / "validated"
        staging.mkdir()
        (staging / "centerline.json").write_text(json.dumps(artifact, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        (staging / "adaptations.json").write_text(json.dumps(artifact["adaptations"], ensure_ascii=False, indent=2, allow_nan=False) + "\n")
        (staging / "centerline.svg").write_text(svg)
        if output.exists():
            raise ValueError("Output already exists")
        staging.rename(output)
    print(f"Offline validated corridor: {artifact['validation']['length_metres']:.1f} m; not a playable package")
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route", type=Path, required=True)
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        build(arguments.route, arguments.design, arguments.output)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Cannot build city centerline: {error}\n")


if __name__ == "__main__":
    main()
