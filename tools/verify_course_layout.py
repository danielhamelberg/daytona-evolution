"""Probe an authored layout's actual native road, route and rolling-lane data; not a driving test."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from course_compile import compile_course, decode_routes
from course_inspect import decode_course, load_crom
from course_layout import TYPE
from verify_course_grid import ROOT, run_probe, sample_course


def queries_for(data, course):
    queries, road_count = sample_course(course)
    ranges = {"road": [0, road_count], "other_surface_and_scattered": [road_count, len(queries)]}
    start = len(queries)
    queries.extend(point["position"] for route in decode_routes(data, course) for point in route["points"])
    ranges["ai_routes_including_guards"] = [start, len(queries)]
    start = len(queries)
    queries.extend([position[0], sum(point[1] for point in course["ribbon"][segment]) / 4, position[1]]
                   for lane in course["lane_candidates_xz"] for segment, position in enumerate(lane))
    ranges["rolling_lane_candidates"] = [start, len(queries)]
    return queries, ranges


def summarize(original, custom, ranges):
    if len(original) != len(custom) or not ranges or max(end for _, end in ranges.values()) != len(custom):
        raise ValueError("Incomplete native layout probe results")
    summary = {}
    for name, (start, end) in ranges.items():
        if not 0 <= start < end <= len(custom):
            raise ValueError("Invalid native layout sample range")
        pairs = [(first, second) for first, second in zip(original[start:end], custom[start:end]) if first[0] >= 0 and second[0] >= 0]
        if any(not math.isfinite(result[1]) for result in custom[start:end]):
            raise ValueError("Non-finite native layout height")
        summary[name] = {"samples": end - start,
                         "original_missing": [index for index in range(start, end) if original[index][0] < 0],
                         "custom_missing": [index for index in range(start, end) if custom[index][0] < 0],
                         "changed_surface_ids": sum(first[0] != second[0] for first, second in pairs),
                         "changed_materials": sum(first[2] != second[2] for first, second in pairs),
                         "maximum_paired_height_difference": max((abs(first[1] - second[1]) for first, second in pairs), default=None)}
    return summary


def audit(source, compiled_path, design_path, output):
    original = load_crom(source, "daytona2")
    compiled = compiled_path.read_bytes()
    design = json.loads(design_path.read_text())
    if design["warp"].get("type") != TYPE:
        raise ValueError("Expected an authored two-axis layout")
    expected, custom_course, compilation = compile_course(original, design)
    if compiled != expected:
        raise ValueError("Compiled layout file does not match the editable design")
    original_course = decode_course(original, "daytona2", 1)
    for course_id in (2, 3):
        before, after = [decode_course(data, "daytona2", course_id) for data in (original, compiled)]
        for course in (before, after):
            del course["crom_sha256"]
        if before != after or decode_routes(original, before) != decode_routes(compiled, after):
            raise ValueError("Authored layout changed another course's geometry or routes")
    original_queries, ranges = queries_for(original, original_course)
    custom_queries, custom_ranges = queries_for(compiled, custom_course)
    if ranges != custom_ranges:
        raise ValueError("Authored layout changed native sample counts")
    output.mkdir(parents=True, exist_ok=False)
    original_results = run_probe(original, original_course, original_queries, output, "original")
    custom_results = run_probe(compiled, custom_course, custom_queries, output, "custom")
    rebuilt_results = run_probe(compiled, custom_course, custom_queries, output, "custom-rebuilt", rebuild=True)
    mismatch = [index for index, (first, second) in enumerate(zip(custom_results, rebuilt_results)) if first[:3] != second[:3]]
    summary = summarize(original_results, custom_results, ranges)
    maximum_displacement = max(math.dist(first, second) for before, after in zip(original_course["ribbon"], custom_course["ribbon"])
                               for first, second in zip(before, after))
    passed = not mismatch and all(not summary[name]["custom_missing"] for name in ("road", "ai_routes_including_guards", "rolling_lane_candidates"))
    artifacts = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in output.iterdir() if path.is_file()}
    report = {"passed": passed, "scope": "Actual compiled native layout and isolated PowerPC collision queries, not in-game driving",
              "design_sha256": hashlib.sha256(design_path.read_bytes()).hexdigest(),
              "compiled_crom_sha256": hashlib.sha256(compiled).hexdigest(),
              "probe_sha256": hashlib.sha256((ROOT / "build/native_course_probe").read_bytes()).hexdigest(),
              "compilation": compilation, "sample_groups": summary,
              "native_queries_executed": len(original_results) + len(custom_results) + len(rebuilt_results),
              "native_instructions": sum(result[3] for result in original_results + custom_results + rebuilt_results),
              "relocated_vs_scratch_grid_mismatches": mismatch,
              "other_course_geometry_and_routes_unchanged": True,
              "maximum_road_vertex_displacement": maximum_displacement,
              "artifacts_sha256": artifacts,
              "limitations": "No replacement scenery or minimap exists for this layout yet, and packaging is explicitly blocked. Native grid globals are initialized from decoded directory pointers by the isolated harness; the live game loader, rolling-start placement, AI behavior, recovery, checkpoints and complete laps still need new emulator captures. Lane-query Y is the segment's average ribbon height; this is a contact-availability probe, not the native spawn routine."}
    (output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "compiled", "design", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.source, args.compiled, args.design, args.output)
    print(f"Authored native layout probe: {'PASS' if report['passed'] else 'FAIL'}; {report['native_queries_executed']} native queries")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
