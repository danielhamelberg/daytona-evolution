"""Run original Daytona 2 PowerPC collision code against original/rebuilt grids."""

import argparse
import hashlib
import json
import random
import struct
import subprocess
from pathlib import Path

from course_compile import compile_course
from course_grid import build_grid
from course_inspect import ROM_BASE, decode_course, load_crom


ROOT = Path(__file__).resolve().parents[1]


def probe_ram(data, course, rebuild=False):
    ram = bytearray(0x800000)
    ram[:0x100000] = data[0x600000:0x700000]
    for address, entry in ((0x105F90, 5), (0x105F98, 7), (0x105F9C, 8), (0x105FA4, 9)):
        struct.pack_into(">I", ram, address, ROM_BASE + course["table_offsets"][entry])
    if rebuild:
        index, records = build_grid(course["surfaces"], course["grid"])
        if len(index) > 0x100000 or len(records) > 0x100000:
            raise ValueError("Probe grid exceeds reserved scratch space")
        ram[0x200000:0x200000 + len(index)] = index
        ram[0x300000:0x300000 + len(records)] = records
        struct.pack_into(">I", ram, 0x105F90, 0x200000)
        struct.pack_into(">I", ram, 0x105F98, 0x300000)
    return ram


def interpolate_quad(quad, along, across):
    weights = ((1 - along) * (1 - across), (1 - along) * across, along * across, along * (1 - across))
    return [sum(weight * point[axis] for point, weight in zip(quad, weights)) for axis in range(3)]


def sample_course(course):
    road = [interpolate_quad(quad, along, across) for quad in course["ribbon"]
            for along in (0.17, 0.5, 0.83) for across in (0.05, 0.25, 0.5, 0.75, 0.95)]
    surfaces = [surface["center"] for surface in course["surfaces"]]
    generator = random.Random(137)
    bias = course["grid"]["bias"]
    height = course["bounds"]["max"][1]
    scattered = [[generator.uniform(-bias, bias), generator.uniform(-5, height + 10),
                  generator.uniform(-bias, bias)] for _ in range(5000)]
    return road + surfaces + scattered, len(road)


def run_probe(data, course, queries, output, label, rebuild=False):
    crom_path, ram_path = output / f"{label}.crom", output / f"{label}.ram"
    query_path, result_path = output / f"{label}.queries", output / f"{label}.results"
    crom_path.write_bytes(data)
    ram_path.write_bytes(probe_ram(data, course, rebuild))
    query_path.write_bytes(b"".join(struct.pack(">3f", *point) for point in queries))
    command = [str(ROOT / "build/native_course_probe"), str(crom_path), str(ram_path),
               str(query_path), str(result_path)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    (output / f"{label}.log").write_text(result.stdout + result.stderr)
    results = list(struct.iter_unpack(">ifII", result_path.read_bytes()))
    if len(results) != len(queries):
        raise ValueError("Native probe returned an incomplete sample set")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--course", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--design", type=Path, help="Also probe an experimental custom layout")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = load_crom(args.source, "daytona2")
    course = decode_course(data, "daytona2", args.course)
    queries, road_count = sample_course(course)
    args.output.mkdir(parents=True, exist_ok=False)
    original = run_probe(data, course, queries, args.output, "original")
    rebuilt = run_probe(data, course, queries, args.output, "rebuilt", rebuild=True)
    mismatches = [{"sample": index, "position": queries[index], "original": first, "rebuilt": second}
                  for index, (first, second) in enumerate(zip(original, rebuilt)) if first[:3] != second[:3]]
    report = {
        "check": "Original PowerPC surface/height/material routine with a regenerated grid",
        "game": "daytona2", "course_id": args.course,
        "crom_sha256": hashlib.sha256(data).hexdigest(),
        "probe_sha256": hashlib.sha256((ROOT / "build/native_course_probe").read_bytes()).hexdigest(),
        "samples": len(queries), "road_samples": road_count,
        "original_road_misses": sum(result[0] < 0 for result in original[:road_count]),
        "rebuilt_road_misses": sum(result[0] < 0 for result in rebuilt[:road_count]),
        "mismatches": mismatches,
        "original_instructions": sum(result[3] for result in original),
        "rebuilt_instructions": sum(result[3] for result in rebuilt),
        "passed": not mismatches,
        "limitations": "Isolated native collision routine, not full emulator driving, AI or lap validation",
    }
    if args.design:
        if args.course != 1:
            parser.error("The custom design compiler currently supports only beginner")
        compiled, custom, compilation = compile_course(data, json.loads(args.design.read_text()))
        custom_queries, custom_road_count = sample_course(custom)
        custom_results = run_probe(compiled, custom, custom_queries, args.output, "custom")
        missing = [index for index, result in enumerate(custom_results[:custom_road_count]) if result[0] < 0]
        changed_surfaces = [index for index, (first, second) in
                            enumerate(zip(original[:road_count], custom_results[:custom_road_count])) if first[0] != second[0]]
        report["custom_geometry"] = {
            "compilation": compilation, "road_samples": custom_road_count,
            "missing_road_samples": missing, "changed_road_surface_ids": changed_surfaces,
            "native_instructions": sum(result[3] for result in custom_results),
            "passed_road_point_coverage": not missing,
            "warning": "This checks sampled native collision coverage, not visible mesh alignment or driving",
        }
        report["passed"] = report["passed"] and not missing
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"{len(queries)} native queries: {len(mismatches)} changed surface/height/material results")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
