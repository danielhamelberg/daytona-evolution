"""Compare decoded scenery triangles with sampled native collision heights."""

import argparse
import collections
import hashlib
import json
import math
import struct
from pathlib import Path

from course_scene import BANK_SHA256, VROM_SHA256, compile_scene, decode_model, inspect_scene


def height_at(triangle, position):
    first, second, third = triangle
    denominator = ((second[2] - third[2]) * (first[0] - third[0])
                   + (third[0] - second[0]) * (first[2] - third[2]))
    if abs(denominator) < 1e-8:
        return None
    left = ((second[2] - third[2]) * (position[0] - third[0])
            + (third[0] - second[0]) * (position[2] - third[2])) / denominator
    right = ((third[2] - first[2]) * (position[0] - third[0])
             + (first[0] - third[0]) * (position[2] - third[2])) / denominator
    bottom = 1 - left - right
    if min(left, right, bottom) < -1e-7:
        return None
    return left * first[1] + right * second[1] + bottom * third[1]


def triangle_grid(bank, vrom, model_streams=None):
    _, models = inspect_scene(bank)
    grid = collections.defaultdict(list)
    for address, instance in models.items():
        if model_streams is None:
            polygons, _ = decode_model(vrom, address, instance["world"])
        else:
            if address not in model_streams:
                raise ValueError("Missing host model stream for static scenery")
            stream = model_streams[address]
            polygons, _ = decode_model(stream, address, instance["world"], base_offset=address * 4,
                                       maximum_polygons=len(stream) // 28 + 1)
        for polygon in polygons:
            if polygon["header"][0] & 0x300 == 0x300:
                continue
            points = [vertex["position"] for vertex in polygon["vertices"]]
            for index in range(1, len(points) - 1):
                triangle = [points[0], points[index], points[index + 1]]
                if max(point[1] for point in triangle) < -5 or min(point[1] for point in triangle) > 30:
                    continue
                minimum = [math.floor(min(point[axis] for point in triangle) / 16) for axis in (0, 2)]
                maximum = [math.floor(max(point[axis] for point in triangle) / 16) for axis in (0, 2)]
                for column in range(minimum[0], maximum[0] + 1):
                    for row in range(minimum[1], maximum[1] + 1):
                        grid[(column, row)].append(triangle)
    return grid


def audit(bank, vrom, query_bytes, result_bytes, count=2880, model_streams=None):
    grid = triangle_grid(bank, vrom, model_streams)
    queries = list(struct.iter_unpack(">3f", query_bytes))[:count]
    results = list(struct.iter_unpack(">ifII", result_bytes))[:count]
    if len(queries) != count or len(results) != count:
        raise ValueError("Missing native road samples")
    differences, missing = [], []
    for index, (position, result) in enumerate(zip(queries, results)):
        heights = [height_at(triangle, position)
                   for triangle in grid[(math.floor(position[0] / 16), math.floor(position[2] / 16))]]
        heights = [height for height in heights if height is not None]
        if not heights or result[0] < 0:
            missing.append(index)
            differences.append(None)
        else:
            differences.append(min(abs(height - result[1]) for height in heights))
    finite = [value for value in differences if value is not None]
    center = [value for index, value in enumerate(differences) if index % 5 == 2 and value is not None]
    return {"samples": count, "missing_samples": missing, "height_errors": differences,
            "max_error": max(finite, default=None), "centerline_max_error": max(center, default=None),
            "above_0_2": sum(value > 0.2 for value in finite)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-data", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--design", type=Path)
    mode.add_argument("--package", type=Path, help="Audit installed native geometry and bound host model streams")
    parser.add_argument("--native-probe", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--surface-field", type=Path)
    args = parser.parse_args()
    bank = (args.original_data / "banked_crom.bin").read_bytes()
    vrom = (args.original_data / "vrom.bin").read_bytes()
    if args.package:
        from course_model_environment import model_environment
        from retime_course_models import timing_changes
        from verify_course_animated_props import read_regions
        if hashlib.sha256(bank).hexdigest() != BANK_SHA256 or hashlib.sha256(vrom).hexdigest() != VROM_SHA256:
            raise ValueError("Scene audit requires verified original source geometry")
        model_environment({}, args.package)
        build = json.loads((args.package / "course-build.json").read_text())
        regions = read_regions(args.package)
        if {name: hashlib.sha256(data).hexdigest() for name, data in regions.items()} != build["region_sha256"]:
            raise ValueError("Package region hashes differ from build")
        native_report = json.loads((args.native_probe / "report.json").read_text())
        if not native_report["passed"]:
            raise ValueError("Native geometry probe did not pass")
        for name in ("custom.crom", "custom.queries", "custom.results", "original.queries", "original.results"):
            if hashlib.sha256((args.native_probe / name).read_bytes()).hexdigest() != native_report["artifacts_sha256"][name]:
                raise ValueError("Native geometry probe artifact hash mismatch")
        probed = (args.native_probe / "custom.crom").read_bytes()
        if probed != regions["crom"]:
            timing_changes(build["design"], build["design"], probed, regions["crom"])
        data = (args.package / "models.bin").read_bytes()
        count = struct.unpack_from("<I", data, 12)[0]
        if not 1 <= count <= 4096:
            raise ValueError("Invalid host model count")
        model_streams = {}
        for index in range(count):
            address, offset, size = struct.unpack_from("<3I", data, 40 + index * 24)
            if not size or offset < count * 24 or offset + size > len(data) - 40 or address in model_streams:
                raise ValueError("Invalid host model bounds")
            model_streams[address] = memoryview(data)[40 + offset:40 + offset + size]
        report = {"check": "Nearest non-discarded static scenery-triangle height versus native collision samples",
                  "limitations": "Not material-filtered or occlusion-tested. Nearest triangle is not proof of actual visible road identity or continuous alignment.",
                  "model_bank_sha256": hashlib.sha256(data).hexdigest(), "region_sha256": build["region_sha256"]}
        for label, region_bank, region_vrom, streams in (("original", bank, vrom, None),
                ("custom", regions["banked_crom"], regions["vrom"], model_streams)):
            report[label] = audit(region_bank, region_vrom, (args.native_probe / f"{label}.queries").read_bytes(),
                                  (args.native_probe / f"{label}.results").read_bytes(), model_streams=streams)
        with args.output.open("x") as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write("\n")
        print({label: {key: report[label][key] for key in ("max_error", "centerline_max_error", "above_0_2", "missing_samples")}
               for label in ("original", "custom")})
        return
    design = json.loads(args.design.read_text())
    transform = None
    if args.surface_field:
        from course_compile import compile_course
        from course_inspect import load_crom
        from course_surface import load_field
        original_crom = load_crom(args.original_data / "crom.bin", "daytona2")
        compiled_crom, _, _ = compile_course(original_crom, design)
        transform = load_field(args.surface_field, design, bank, vrom, original_crom, compiled_crom)
    changed_bank, changed_vrom, compilation = compile_scene(bank, vrom, design, transform)
    report = {"check": "Nearest decoded scenery-triangle height versus native collision samples",
              "limitations": "Not material-filtered, occlusion-tested or a substitute for in-game driving",
              "scene_bank_sha256": compilation["output_bank_sha256"], "scene_vrom_sha256": compilation["output_vrom_sha256"]}
    for label, region_bank, region_vrom in (("original", bank, vrom), ("custom", changed_bank, changed_vrom)):
        report[label] = audit(region_bank, region_vrom, (args.native_probe / f"{label}.queries").read_bytes(),
                              (args.native_probe / f"{label}.results").read_bytes())
    report["worsened_by_more_than_0_1"] = [index for index, (first, second) in
                                          enumerate(zip(report["original"]["height_errors"], report["custom"]["height_errors"]))
                                          if first is not None and second is not None and second > first + 0.1]
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print({label: {key: report[label][key] for key in ("max_error", "centerline_max_error", "above_0_2")}
           for label in ("original", "custom")})
    print("Worsened by >0.1:", len(report["worsened_by_more_than_0_1"]))


if __name__ == "__main__":
    main()
