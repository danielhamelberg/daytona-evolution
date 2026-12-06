"""Generate an original, deterministic offline circuit without game or map data."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from city_centerline import fit_fillets


ROOT = Path(__file__).resolve().parents[1]


def write_example(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    points = [[0, 0], [300, 0], [340, 40], [340, 200], [300, 240], [40, 240], [0, 200], [0, 0]]
    radius = 6371008.8
    coordinates = [[-math.degrees(point[1] / radius), math.degrees(point[0] / radius)] for point in points[:-1]]
    nodes = "".join(f'<node id="{100 + index}" lat="{latitude}" lon="{longitude}"/>'
                    for index, (latitude, longitude) in enumerate(coordinates))
    references = "".join(f'<nd ref="{100 + index}"/>' for index in [*range(len(coordinates)), 0])
    osm = '<osm version="0.6" generator="synthetic-example">' + nodes
    osm += '<way id="10">' + references + '<tag k="highway" v="residential"/></way></osm>\n'
    (output / "source.osm").write_text(osm)
    anchors = [0, 1, 3, 5]
    plan = {"courses": [{"id": "synthetic", "name": "Synthetic Arcade Loop", "route_waypoints_lat_lon": [
        {"label": f"Anchor {index}", "coordinate": coordinates[index]} for index in anchors]}]}

    def save(name, value):
        path = output / name
        path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")
        return hashlib.sha256(path.read_bytes()).hexdigest()

    plan_hash = save("city-plan.json", plan)
    route = {"course_id": "synthetic", "name": "Synthetic Arcade Loop", "route_xz_metres": points,
             "route_node_ids": [100 + index for index in [*range(len(coordinates)), 0]],
             "anchors": [{"node": 100 + index, "label": f"Anchor {index}"} for index in anchors],
             "source_sha256": hashlib.sha256(osm.encode()).hexdigest(), "plan_sha256": plan_hash,
             "projection": {"type": "local-equirectangular-metres", "origin_lat_lon": [0.0, 0.0], "axes": ["east", "south"]},
             "attribution": "Original synthetic coordinates; not OpenStreetMap data, Belém geography or game data."}
    route_hash = save("route.json", route)
    primitives = fit_fillets(points, 18)
    first_length = primitives[0]["length_metres"]
    total = math.fsum(primitive["length_metres"] for primitive in primitives)
    source_paths = {}
    for key, name in (("osm", "source.osm"), ("plan", "city-plan.json")):
        path = output / name
        source_paths[key] = str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)
    design = {"format": "city-centerline-design-v1", "route_sha256": route_hash, "source_paths": source_paths,
              "simplification_metres": 5, "minimum_radius_metres": 18, "maximum_deviation_metres": 30,
              "omit_source_controls": [], "widths": [
                  {"distance_metres": station, "width_metres": width}
                  for station, width in ((0, 12), (40, 16), (first_length - 40, 16), (first_length, 12), (total, 12))]}
    save("design.json", design)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "examples/synthetic")
    args = parser.parse_args()
    print(write_example(args.output))


if __name__ == "__main__":
    main()
