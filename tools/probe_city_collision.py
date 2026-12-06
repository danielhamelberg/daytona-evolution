"""Probe new city-road quads with Daytona's original collision code in isolated RAM."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess

from audit_city_native import sampling_plan
from city_centerline import evaluate_path, normalize_widths, width_at
from course_grid import build_grid
from course_inspect import decode_course, load_crom
from verify_course_grid import interpolate_quad, run_probe


ROOT = Path(__file__).resolve().parents[1]


def binary32(value):
    return struct.unpack(">f", struct.pack(">f", value))[0]


def make_probe_geometry(centerline, grid, segment_count, flags):
    if (centerline.get("format") != "city-racing-centerline-v1"
            or centerline.get("projection", {}).get("axes") != ["east", "south"]
            or not centerline.get("validation", {}).get("passed")):
        raise ValueError("Expected a city corridor with recorded offline validation")
    grid = {name: grid[name] for name in ("bias", "mask", "row_shift", "cell_shift")}
    sampling = sampling_plan(centerline, 0.1, 40)
    if not isinstance(segment_count, int) or not sampling["required_segments"] <= segment_count <= 100000:
        raise ValueError("Requested sections cannot represent the bounded city sampling")
    stations = list(sampling["stations_metres"])
    while len(stations) - 1 < segment_count:
        longest = max(range(len(stations) - 1), key=lambda index: stations[index + 1] - stations[index])
        stations.insert(longest + 1, (stations[longest] + stations[longest + 1]) / 2)
    knots = normalize_widths(centerline["primitives"], centerline["widths"])
    pairs = []
    for station in stations[:-1]:
        sample = evaluate_path(centerline["primitives"], station)
        position, tangent = sample["position"], sample["tangent"]
        half = width_at(knots, station) / 2
        pairs.append([[position[0] + side * tangent[1] * half,
                       position[1] - side * tangent[0] * half] for side in (1, -1)])
    origin = [(min(point[axis] for pair in pairs for point in pair)
               + max(point[axis] for pair in pairs for point in pair)) / 2 for axis in (0, 1)]
    quantization = max(math.dist(point, [binary32(point[axis] - origin[axis]) + origin[axis]
                                        for axis in (0, 1)]) for pair in pairs for point in pair)
    pairs = [[[binary32(point[0] - origin[0]), 0.0, binary32(point[1] - origin[1])]
              for point in pair] for pair in pairs]
    pairs.append(pairs[0])
    ribbon, surfaces = [], []
    for first, following in zip(pairs, pairs[1:]):
        quad = [first[0], first[1], following[1], following[0]]
        for corner in range(4):
            start, middle, finish = [quad[(corner + offset) % 4] for offset in range(3)]
            turn = ((middle[0] - start[0]) * (finish[2] - middle[2])
                    - (middle[2] - start[2]) * (finish[0] - middle[0]))
            if not math.isfinite(turn) or turn >= -1e-6:
                raise ValueError("City sampling produces a collapsed or reversed native quad")
        ribbon.append(quad)
        surfaces.append({"vertices": quad, "center": [binary32(sum(point[axis] for point in quad) / 4)
                                                     for axis in range(3)],
                         "flags": flags, "tag": 0, "normals": [[0.0, 1.0, 0.0] for _ in range(4)]})
    build_grid(surfaces, grid)
    return {"ribbon": ribbon, "surfaces": surfaces, "grid": grid,
            "sampling": dict(sampling, allocated_segments=segment_count, stations_metres=stations,
                             allocated_maximum_span_metres=max(finish - start for start, finish in zip(stations, stations[1:])),
                             maximum_binary32_vertex_error_metres=quantization),
            "binding": {"nominal_game_metres_per_native_unit": 1,
                        "source_origin_east_south_metres": origin, "height_native": 0,
                        "scale_scope": "Chosen 1:1 nominal game-metre convention; not physical vehicle calibration",
                        "heading_tag": "Uniform zero placeholder: heading consumers are not tested by this probe"}}


def probe_queries(geometry):
    queries, groups = [], {}
    for name, along_values, across_values in (("road", (0.17, 0.5, 0.83), (0.05, 0.25, 0.5, 0.75, 0.95)),
                                              ("seams", (0.0001, 0.9999), (0.5,))):
        start = len(queries)
        queries.extend(interpolate_quad(quad, along, across) for quad in geometry["ribbon"]
                       for along in along_values for across in across_values)
        groups[name] = [start, len(queries)]
    corner = geometry["grid"]["bias"] - 1
    empty = [[horizontal * corner, 0.0, vertical * corner] for horizontal, vertical in ((-1, -1), (-1, 1), (1, -1), (1, 1))]
    for point in empty:
        if any(all(min(vertex[axis] for vertex in quad) <= point[axis] <= max(vertex[axis] for vertex in quad)
                   for axis in (0, 2)) for quad in geometry["ribbon"]):
            raise ValueError("Native grid corners cannot be certified empty for this geometry")
    groups["empty_corners"] = [len(queries), len(queries) + len(empty)]
    return queries + empty, groups


def collision_probe_ram(data, geometry):
    if len(data) != 0x800000:
        raise ValueError("Expected complete original CROM")
    index, records = build_grid(geometry["surfaces"], geometry["grid"])
    surfaces, normals = bytearray(), bytearray()
    for surface in geometry["surfaces"]:
        vertices = surface["vertices"]
        coordinates = [value for point in vertices for value in (point[0], point[2])]
        coordinates += [point[1] for point in vertices] + surface["center"]
        surfaces.extend(struct.pack(">15f2H", *coordinates, surface["flags"], surface["tag"]))
        normals.extend(struct.pack(">12f", *[value for normal in surface["normals"] for value in normal]))
    ram = bytearray(0x800000)
    ram[:0x100000] = data[0x600000:0x700000]
    for pointer, address, payload in ((0x105F90, 0x200000, index), (0x105F98, 0x300000, records),
                                      (0x105F9C, 0x400000, surfaces), (0x105FA4, 0x500000, normals)):
        if len(payload) > 0x100000:
            raise ValueError("City probe exceeds reserved scratch space")
        ram[address:address + len(payload)] = payload
        struct.pack_into(">I", ram, pointer, address)
    return ram


def summarize_results(results, groups, surface_count, expected_material):
    if not isinstance(surface_count, int) or surface_count <= 0:
        raise ValueError("Expected a positive native surface count")
    cursor, summaries = 0, {}
    for name in ("road", "seams", "empty_corners"):
        start, finish = groups[name]
        if start != cursor or finish <= start or finish > len(results):
            raise ValueError("Incomplete native probe results or invalid sample groups")
        if name != "empty_corners" and (finish - start) % surface_count:
            raise ValueError("Incomplete samples per native surface")
        per_surface = (finish - start) // surface_count
        failures = []
        for index in range(start, finish):
            surface, height, material, instructions = results[index]
            valid = (surface == -1 if name == "empty_corners" else
                     surface == (index - start) // per_surface and material == expected_material
                     and math.isfinite(height) and abs(height) <= 0.001)
            if not valid or instructions <= 0:
                failures.append({"sample": index, "surface": surface, "height": height, "material": material})
        summaries[name] = {"samples": finish - start, "failures": failures, "passed": not failures}
        cursor = finish
    if cursor != len(results):
        raise ValueError("Incomplete native probe grouping")
    return {"passed": all(group["passed"] for group in summaries.values()), "groups": summaries,
            "native_instructions": sum(result[3] for result in results)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--centerline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_crom(args.source, "daytona2")
    course = decode_course(data, "daytona2", 1)
    centerline_bytes = args.centerline.read_bytes()
    geometry = make_probe_geometry(json.loads(centerline_bytes), course["grid"], course["segment_count"],
                                   course["surfaces"][0]["flags"])
    queries, groups = probe_queries(geometry)
    ram = collision_probe_ram(data, geometry)
    query_bytes = b"".join(struct.pack(">3f", *point) for point in queries)
    args.output.mkdir(parents=True, exist_ok=False)
    baseline = run_probe(data, course, [course["surfaces"][0]["center"]], args.output, "stock-material")[0]
    if baseline[0] != 0 or not math.isfinite(baseline[1]) or abs(baseline[1]) > 0.001:
        raise ValueError("Original native road-material baseline failed")
    for name, payload in (("original.crom", data), ("city.ram", ram), ("city.queries", query_bytes)):
        (args.output / name).write_bytes(payload)
    probe = ROOT / "build/native_course_probe"
    run = subprocess.run([str(probe), str(args.output / "original.crom"), str(args.output / "city.ram"),
                          str(args.output / "city.queries"), str(args.output / "city.results")],
                         capture_output=True, text=True, check=True)
    (args.output / "probe.log").write_text(run.stdout + run.stderr)
    results = list(struct.iter_unpack(">ifII", (args.output / "city.results").read_bytes()))
    report = {"format": "city-native-collision-probe-v1", "check": "Original PowerPC routine 0x2FDC8 on newly authored city quads",
              "crom_sha256": hashlib.sha256(data).hexdigest(), "centerline_sha256": hashlib.sha256(centerline_bytes).hexdigest(),
              "probe_sha256": hashlib.sha256(probe.read_bytes()).hexdigest(),
              "ram_sha256": hashlib.sha256(ram).hexdigest(), "queries_sha256": hashlib.sha256(query_bytes).hexdigest(),
              "binding": geometry["binding"], "sampling": geometry["sampling"], "surfaces": len(geometry["surfaces"]),
              "stock_road_material_baseline": baseline,
              "results": summarize_results(results, groups, len(geometry["surfaces"]), expected_material=baseline[2]),
              "limitations": ["Isolated native collision routine, not playable full-game integration",
                              "Flat road only: no guardrails, vehicle footprint, AI, checkpoint, spawn or camera validation",
                              "Inherits offline corridor validation; does not repeat original geographic provenance checks",
                              "Interior and near-seam samples are not a proof of continuous collision coverage"]}
    (args.output / "geometry.json").write_text(json.dumps(geometry, indent=2, allow_nan=False) + "\n")
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"samples": len(results), "passed": report["results"]["passed"],
                      "native_instructions": report["results"]["native_instructions"]}))
    return 0 if report["results"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
