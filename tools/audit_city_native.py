"""Read-only native course inventory and bounded city-road sampling estimates."""

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import struct

from city_centerline import finite_number, normalize_widths, width_at
from course_compile import decode_routes
from course_grid import GRID_ARENA_END, GRID_ARENA_START
from course_inspect import ROM_BASE, audit_grid, decode_course, load_crom, unpack
from course_surface import mix, quad_weights


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sampling_plan(centerline, maximum_error_metres=0.1, maximum_span_metres=30):
    if any(not finite_number(value) or value <= 0 for value in (maximum_error_metres, maximum_span_metres)):
        raise ValueError("Sampling error and maximum span must be positive finite metres")
    primitives = centerline["primitives"]
    if not primitives or any(not finite_number(primitive.get("length_metres")) or primitive["length_metres"] <= 0
                             for primitive in primitives):
        raise ValueError("Sampling needs positive finite primitive lengths")
    knots = normalize_widths(primitives, centerline["widths"])
    stations, allocations, station = [0.0], [], 0.0
    maximum_error, maximum_span = 0.0, 0.0
    for primitive_index, primitive in enumerate(primitives):
        length = primitive["length_metres"]
        splits = [0.0] + [knot["distance_metres"] - station for knot in knots
                          if station + 1e-8 < knot["distance_metres"] < station + length - 1e-8] + [length]
        for start, finish in zip(splits, splits[1:]):
            span = finish - start
            if primitive["type"] == "arc":
                radius = primitive["radius_metres"]
                if not finite_number(radius) or radius <= 0 or not math.isclose(
                        length, abs(primitive["sweep_radians"]) * radius, rel_tol=1e-10):
                    raise ValueError("Invalid arc radius or length")
                outer_radius = radius + width_at(knots, station + start) / 2
                second_derivative = outer_radius / radius ** 2
            elif primitive["type"] == "line":
                second_derivative = 0.0
                for first, second in zip(knots, knots[1:]):
                    if station + start < second["distance_metres"] - 1e-8 and station + finish > first["distance_metres"] + 1e-8:
                        second_derivative = max(second_derivative, 3 * abs(second["width_metres"] - first["width_metres"])
                                                / (second["distance_metres"] - first["distance_metres"]) ** 2)
            else:
                raise ValueError("Unsupported city primitive")
            error_span = math.sqrt(8 * maximum_error_metres / second_derivative) if second_derivative else math.inf
            count = max(1, math.ceil(span / min(maximum_span_metres, error_span)))
            if count > 100000 or len(stations) + count > 100000:
                raise ValueError("Requested sampling exceeds the audit's bounded allocation")
            error = second_derivative * (span / count) ** 2 / 8
            maximum_error = max(maximum_error, error)
            maximum_span = max(maximum_span, span / count)
            allocations.append({"primitive_index": primitive_index, "type": primitive["type"],
                                "start_metres": station + start, "finish_metres": station + finish,
                                "segments": count, "boundary_error_bound_metres": error})
            stations.extend(station + start + span * index / count for index in range(1, count + 1))
        station += length
    return {"required_segments": len(stations) - 1, "stations_metres": stations, "allocations": allocations,
            "arc_segments": sum(item["segments"] for item in allocations if item["type"] == "arc"),
            "line_segments": sum(item["segments"] for item in allocations if item["type"] == "line"),
            "maximum_boundary_error_bound_metres": maximum_error, "maximum_segment_span_metres": maximum_span,
            "requested_maximum_error_metres": maximum_error_metres, "requested_maximum_span_metres": maximum_span_metres,
            "method": "Analytic outer-arc and quintic-width second-derivative chord bounds; includes every primitive/width seam",
            "scope": "Planar geometric sampling only; no native float quantization, surface assignment or AI acceptance"}


def binary32_ulp(value):
    if value == 0:
        return 2 ** -149
    return 2 ** max(-149, math.frexp(abs(value))[1] - 24)


def audit_native(source, centerline):
    if (centerline.get("format") != "city-racing-centerline-v1"
            or centerline.get("projection", {}).get("axes") != ["east", "south"]
            or not centerline.get("validation", {}).get("passed")):
        raise ValueError("Expected an authored city corridor with recorded offline validation")
    source = Path(source)
    data = load_crom(source, "daytona2")
    course = decode_course(data, "daytona2", 1)
    routes = decode_routes(data, course)
    offsets, count = course["table_offsets"], course["segment_count"]
    surfaces = course["surfaces"]
    ranges = []

    def record_range(name, offset, length, fields):
        if offset < 0 or length <= 0 or offset + length > len(data):
            raise ValueError(f"Invalid native audit range: {name}")
        ranges.append({"name": name, "offset": offset, "length_bytes": length,
                       "sha256": digest_bytes(data[offset:offset + length]), "fields": fields})

    record_range("course_directory", course["directory_offset"], 64, "16 big-endian uint32; first 14 are decoded pointers")
    record_range("segment_map", offsets[0], 8 + course["segment_map_entries"] * 4,
                 "last-segment, map-count; observed uint16 segment/flags pairs, native use still to be probed")
    record_range("route_directory", offsets[1], 64, "8 pointer/count pairs")
    record_range("road_ribbon", offsets[12], count * 64, "12 float32 XYZ values followed by 16 zero bytes per section")
    record_range("collision_surfaces", offsets[8], len(surfaces) * 64, "15 float32 coordinates/center; uint16 flags and heading tag")
    record_range("collision_normals", offsets[9], len(surfaces) * 48, "four XYZ float32 normals per surface")
    record_range("grid_index", offsets[5], len(course["grid"]["cell_offsets"]) * 2, "uint16 record offsets in eight-byte units")
    record_range("grid_records_arena", offsets[7], offsets[8] - offsets[7], "header and variable collision candidate records")
    record_range("rolling_lane_directory", offsets[13], 32, "eight pointers")
    for lane, pointer in enumerate(unpack(data, ">8I", offsets[13])):
        record_range(f"rolling_lane_{lane}", pointer - ROM_BASE, count * 8, "XZ float32 pairs by section")
    for pointer_index in (2, 3, 4, 10, 11):
        record_range(f"unresolved_directory_{pointer_index}_prefix", offsets[pointer_index], 64,
                     "Fingerprint of first 64 bytes only; extent and semantics not asserted")
    segment_entries = [unpack(data, ">2H", offsets[0] + 8 + index * 4) for index in range(course["segment_map_entries"])]
    if not segment_entries or any(entry[0] >= count for entry in segment_entries):
        raise ValueError("Native segment-map entry refers outside the road ribbon")
    lane_reports = []
    for lane, route in enumerate(routes):
        record_range(f"route_{lane}", route["offset"], len(route["points"]) * 28,
                     "XYZ and speed float32; six uint16 fields, last is referenced collision surface")
        points = route["points"]
        misses, height_errors = [], []
        for index, point in enumerate(points):
            surface_id = point["fields"][5]
            weights = quad_weights(surfaces[surface_id]["vertices"], point["position"])
            if weights is None:
                misses.append(index)
            else:
                height_errors.append(abs(mix(surfaces[surface_id]["vertices"], weights)[1] - point["position"][1]))
        lane_reports.append({"lane": lane, "offset": route["offset"], "count": route["count"],
                             "lookahead_count": len(points) - route["count"], "position_wrap_verified": True,
                             "lookahead_speed_differs": any(points[count + index]["speed"] != points[index % count]["speed"]
                                                            for index in range(8)),
                             "surface_ids": sorted({point["fields"][5] for point in points}),
                             "route_point_outside_referenced_surface_xz": misses,
                             "maximum_referenced_surface_height_error_native": max(height_errors, default=None),
                             "uninterpreted_uint16_fields": [{"index": field,
                                                               "minimum": min(point["fields"][field] for point in points),
                                                               "maximum": max(point["fields"][field] for point in points)} for field in range(5)]})
    starts = [[(quad[0][axis] + quad[1][axis]) / 2 for axis in range(3)] for quad in course["ribbon"]]
    lengths = [math.dist(start, finish) for start, finish in zip(starts, starts[1:] + starts[:1])]
    widths = [math.dist(quad[0], quad[1]) for quad in course["ribbon"]]
    coordinates = [value for surface in surfaces for point in surface["vertices"] for value in point]
    candidates = []
    for maximum_span in (15, 20, 30, 40):
        for maximum_error in (0.025, 0.05, 0.1, 0.25):
            candidate = sampling_plan(centerline, maximum_error, maximum_span)
            candidate.pop("stations_metres")
            candidate.pop("allocations")
            candidate["fits_current_segment_count"] = candidate["required_segments"] <= count
            candidates.append(candidate)
    grid = course["grid"]
    unresolved = {
        "coordinate_scale": "Measure physical metres/native unit from native motion and speed-display semantics, independently of map bounds",
        "vehicle_and_lane_capacity": "Measure vehicle footprint and lateral route behavior before claiming 12-16 m supports the native field",
        "route_metadata": "Decode or prove preservation of route uint16 fields 0..4 under large heading/curvature changes",
        "segment_and_checkpoint_maps": "Probe the segment map and directory entries 2,3,4,10,11 before changing their correspondence",
        "surface_correspondence": "Bind every required collision surface to the authored strip, including subdivided surfaces and T-junctions",
        "world_placements": "Bind native spawns, cameras, culling, scenery and recovery to the same target road",
    }
    return {"format": "city-native-audit-v1", "status": "Read-only compatibility inventory; native binding is not ready",
            "ready_for_binding": False,
            "source": {"path": str(source.resolve()), "file_sha256": digest_bytes(source.read_bytes()),
                       "crom_sha256": digest_bytes(data), "game": "daytona2", "course": 1},
            "centerline": {"name": centerline.get("name"),
                           "canonical_json_sha256": digest_bytes(json.dumps(centerline, sort_keys=True, allow_nan=False).encode()),
                           "validation_scope": "Offline validation inherited from input; this inventory does not renew its provenance proof"},
            "topology": {"segment_count": count, "surface_count": len(surfaces), "ribbon_length_native": math.fsum(lengths),
                         "segment_length_native": [min(lengths), max(lengths)], "road_width_native": [min(widths), max(widths)],
                         "bounds_native": course["bounds"]},
            "segment_map": {"entry_count": len(segment_entries), "segment_ids": [entry[0] for entry in segment_entries],
                            "flags_histogram": dict(Counter(entry[1] for entry in segment_entries)),
                            "semantics": "Observed index correspondence only; native consumers still require a probe"},
            "routes": lane_reports, "ranges": ranges,
            "precision": {"coordinate_encoding": "big-endian IEEE-754 binary32", "axes": ["X", "Y", "Z"],
                          "maximum_surface_coordinate_ulp_native": max(map(binary32_ulp, coordinates)),
                          "native_heading_steps_per_turn": 65536,
                          "route_metadata_encoding": "big-endian uint16; signedness/meaning of first five fields unresolved"},
            "coordinate_scale": {"status": "unknown", "metres_per_native_unit": None,
                                 "method": "No ratio of original and geographic bounds is treated as physical calibration"},
            "grid": {"native_xz_domain": [-grid["bias"], grid["bias"]], "upper_bound_exclusive": True,
                     "cell_width_native": 1 << grid["cell_shift"], "cells_per_axis": grid["mask"] + 1,
                     "maximum_existing_candidates": max(len(record["candidates"]) for record in grid["records"].values()),
                     "candidate_capacity_per_cell": 254, "centroid_probe": audit_grid(course),
                     "relocation_arena": [GRID_ARENA_START, GRID_ARENA_END],
                     "relocation_arena_blank": data[GRID_ARENA_START:GRID_ARENA_END] == b"\xff" * (GRID_ARENA_END - GRID_ARENA_START)},
            "sampling_candidates": candidates, "unresolved": unresolved,
            "rewrite_contract": {"must_agree": ["road ribbon", "collision vertices/normals/tags", "route points/speeds/metadata",
                                                 "grid candidates", "rolling lanes", "spawns", "lap maps", "rendered road", "scenery/cameras"],
                                 "preserve_until_proven": ["surface flags", "route uint16 semantics", "unresolved directory tables", "game code"],
                                 "source_modified": False},
            "scope": "Native structure and planar representation audit; no playable city, physics or AI performance claim"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--centerline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        if arguments.output.exists():
            raise ValueError("Output already exists")
        centerline_bytes = arguments.centerline.read_bytes()
        report = audit_native(arguments.source, json.loads(centerline_bytes))
        report["centerline"]["file_sha256"] = digest_bytes(centerline_bytes)
        report["centerline"]["path"] = str(arguments.centerline.resolve())
        content = json.dumps(report, indent=2, allow_nan=False) + "\n"
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        with arguments.output.open("x") as output:
            output.write(content)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Cannot audit native city compatibility: {error}\n")
    print(f"Audited {report['topology']['segment_count']} native sections; {len(report['unresolved'])} integration questions remain")


if __name__ == "__main__":
    main()
