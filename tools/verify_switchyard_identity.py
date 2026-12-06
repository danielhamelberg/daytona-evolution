"""Verify native portal geometry and matched driving state against the proven Switchyard base."""

import argparse
import csv
import hashlib
import json
import math
import struct
from pathlib import Path

from PIL import Image, ImageChops

from course_compile import compile_course
from course_inspect import decode_course, load_crom
from course_landmarks import ancestor_nodes
from course_model_bank_format import read_bank, write_bank
from course_model_environment import model_environment
from course_scene import BANK_SHA256, decode_model, inspect_scene, node_offset, radius_decode
from course_switchyard_identity import apply_identity, identity_polygons
from verify_course_animated_props import read_regions
from verify_course_landmarks import trace_prefix
from verify_course_laps import verify as verify_laps


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def image_difference(before, after):
    changed = ImageChops.difference(before.convert("RGB"), after.convert("RGB"))
    red, green, blue = changed.split()
    mask = ImageChops.lighter(red, ImageChops.lighter(green, blue))
    return {"bounds": mask.getbbox(), "changed_pixels": mask.width * mask.height - mask.histogram()[0]}


def inspect_geometry(crom, bank, old_entries, new_entries, report, design):
    course = decode_course(crom, "daytona2", 1)
    nodes, _ = inspect_scene(bank)
    before = {entry["address"]: entry for entry in old_entries}
    after = {entry["address"]: entry for entry in new_entries}
    results = []
    if len(report["records"]) != len(design["landmarks"]["gates"]):
        raise ValueError("Missing portal geometry report")
    for record, gate in zip(report["records"], design["landmarks"]["gates"]):
        address, origin = record["address"], record["world_origin"]
        original, output = before[address]["payload"], after[address]["payload"]
        expected_prefix = bytearray(original)
        terminal = record["original_terminal_header_offset"] + 4
        flags = struct.unpack_from("<I", expected_prefix, terminal)[0]
        if not flags & 4:
            raise ValueError("Reported host terminal does not terminate")
        struct.pack_into("<I", expected_prefix, terminal, flags & ~4)
        if output[:len(original)] != expected_prefix or record["original_bytes"] != len(original):
            raise ValueError("Existing host mesh changed beyond its terminal bit")
        actual, end = decode_model(output, address, origin, base_offset=address * 4, maximum_polygons=len(output) // 28 + 1)
        authored, _ = identity_polygons(course, gate)
        count = before[address]["polygons"]
        if (len(actual) != count + len(authored) or end != address * 4 + len(output)
                or record["original_polygons"] != count or after[address]["polygons"] != len(actual)):
            raise ValueError("Portal polygon counts or stream length differ")
        maximum_error, vertices = 0, []
        for polygon, expected in zip(actual[count:], authored):
            header = polygon["header"]
            color = sum(channel << shift for channel, shift in zip(expected["color"], (24, 16, 8)))
            if header[0] != 64 or header[1] & ~4 != 0x13 or header[2:4] != [0, 0] or header[4:] != [color, 0, 0x810000]:
                raise ValueError("Portal material is not opaque, untextured, unlit and no-LOS-return")
            for vertex, position in zip(polygon["vertices"], expected["positions"]):
                error = math.dist(vertex["position"], position)
                if not math.isfinite(error) or error > math.sqrt(3) / 4096:
                    raise ValueError("Packed portal position differs from authored geometry")
                maximum_error = max(maximum_error, error)
                vertices.append(vertex["position"])
        minimum = [min(point[axis] for point in vertices) for axis in range(3)]
        maximum = [max(point[axis] for point in vertices) for axis in range(3)]
        underlying = [surface for surface in course["surfaces"]
                      if all(max(point[axis] for point in surface["vertices"]) >= minimum[axis] - 1
                             and min(point[axis] for point in surface["vertices"]) <= maximum[axis] + 1 for axis in (0, 2))]
        if not underlying:
            raise ValueError("Portal has no underlying collision surfaces")
        clearance = minimum[1] - max(point[1] for surface in underlying for point in surface["vertices"])
        if clearance < 8 - 1 / 4096:
            raise ValueError("Portal does not clear native driving surfaces")
        for ancestor in ancestor_nodes(bank, nodes, record["reference_offset"]):
            radius = radius_decode(struct.unpack_from("<H", bank, node_offset(ancestor) + 36)[0])
            if max(math.dist(point, nodes[ancestor]["world"]) for point in vertices) > radius:
                raise ValueError("Portal leaves its native culling bounds")
        results.append({"segment": gate["segment"], "label": gate["label"], "faces": len(authored),
                        "minimum_vertical_clearance": clearance, "maximum_quantization_distance": maximum_error,
                        "host_bytes_preserved_except_terminal": True, "ancestor_bounds_contain_all_vertices": True})
    return results


def audit(base, reference, package, capture, source, design_path, require_finish=False):
    builds, regions, banks, captures, runs = [], [], [], [], []
    for packaged, recorded in ((base, reference), (package, capture)):
        model_environment({}, packaged)
        build = json.loads((packaged / "course-build.json").read_text())
        assembled = read_regions(packaged)
        if {name: hashlib.sha256(data).hexdigest() for name, data in assembled.items()} != build["region_sha256"]:
            raise ValueError("Packaged regions do not match build hashes")
        manifest = json.loads((recorded / "capture.json").read_text())
        for key, filename in (("custom_rom_sha256", "daytona2.zip"), ("custom_database_sha256", "games.xml"),
                              ("model_bank_sha256", "models.bin")):
            if manifest.get(key) != digest(packaged / filename):
                raise ValueError("Identity capture/package binding mismatch")
        if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged",
                                             "input_only_driver", "ai_trace", "actor_trace", "scene_trace")):
            raise ValueError("Identity comparison lacks preservation/diagnostic evidence")
        run = next(run for run in manifest["runs"] if run["mode"] == "custom")
        if run["exit_code"] or not run["screenshots"]:
            raise ValueError("Identity capture did not complete")
        for name, checksum in run["screenshots"].items():
            if digest(recorded / "custom" / name) != checksum:
                raise ValueError("Identity screenshot differs from its capture hash")
        builds.append(build)
        regions.append(assembled)
        banks.append(read_bank((packaged / "models.bin").read_bytes(), assembled))
        captures.append(manifest)
        runs.append(run)
    design = json.loads(design_path.read_text())
    revision = builds[1]["identity_revision"]
    if (revision["base_report_sha256"] != digest(base / "course-build.json")
            or revision["base_model_bank_sha256"] != digest(base / "models.bin")
            or revision["design_sha256"] != digest(design_path) or design != builds[1]["design"]):
        raise ValueError("Identity source/build binding mismatch")
    original_bank = (source / "banked_crom.bin").read_bytes()
    if hashlib.sha256(original_bank).hexdigest() != BANK_SHA256:
        raise ValueError("Invalid original source nodes")
    compiled, _, _ = compile_course(load_crom(source / "crom.bin", "daytona2"), design)
    if regions[0]["crom"] != regions[1]["crom"] or compiled != regions[1]["crom"]:
        raise ValueError("Identity changed fixed CROM physics/code")
    bank, entries, identity = apply_identity(compiled, original_bank, regions[0]["banked_crom"], banks[0], design)
    sidecar, vrom = write_bank(entries, dict(regions[0], banked_crom=bank))
    if (bank != regions[1]["banked_crom"] or vrom != regions[1]["vrom"] or sidecar != (package / "models.bin").read_bytes()
            or json.loads(json.dumps(identity)) != builds[1]["landmarks"]):
        raise ValueError("Package differs from isolated portal rewrite")
    geometry = inspect_geometry(compiled, bank, banks[0], banks[1], identity, design)
    for key in ("binary_sha256", "original_rom_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset"):
        if captures[0][key] != captures[1][key]:
            raise ValueError(f"Matched identity capture setting differs: {key}")
    frames = int(runs[1]["argv"][runs[1]["argv"].index("--run-frames") + 1])
    terminal = frames // 6 * 6
    identical = []
    for name in ("cars.csv", "ai.csv", "actors.csv"):
        if (capture / "custom" / name).read_bytes() != trace_prefix((reference / "custom" / name).read_bytes(), terminal):
            raise ValueError(f"Portals changed native telemetry: {name}")
        identical.append(name)
    for name in ("cars.csv.4800.ram", "cars.csv.6000.ram"):
        if (capture / "custom" / name).read_bytes() != (reference / "custom" / name).read_bytes():
            raise ValueError("Portals changed native RAM snapshot")
        identical.append(name)
    differences = {}
    for name in sorted(runs[0]["screenshots"].keys() & runs[1]["screenshots"].keys()):
        with Image.open(reference / "custom" / name) as old, Image.open(capture / "custom" / name) as new:
            differences[name] = image_difference(old, new)
    if not any(item["changed_pixels"] for item in differences.values()):
        raise ValueError("No visible change in matched screenshots")
    laps = verify_laps(capture, "custom")
    if not laps["passed_laps"] or require_finish and not laps["native_finish"]:
        raise ValueError("Identity capture did not complete the required native laps/finish")
    return {"passed": True, "scope": "Exact native portal geometry, culling/road clearance and matched driving state",
            "capture": str(capture.resolve()), "package": str(package.resolve()), "geometry": geometry,
            "unchanged_fixed_crom": True, "native_model_ids_unchanged": True,
            "byte_identical_native_files_or_prefixes": identical, "captured_frames": frames,
            "screenshot_differences": differences, "passed_laps": laps["passed_laps"], "native_finish": laps["native_finish"],
            "model_bank_sha256": digest(package / "models.bin"), "binary_sha256": captures[1]["binary_sha256"],
            "limitations": "Portals are suspended decoration, not new collision. Sampled captures do not establish continuous visibility, all camera modes or human-driving usability."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base-package", "reference", "package", "capture", "source", "design", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--require-finish", action="store_true")
    args = parser.parse_args()
    report = audit(args.base_package, args.reference, args.package, args.capture, args.source, args.design, args.require_finish)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"Native portal audit: PASS; {sum(item['faces'] for item in report['geometry'])} faces, {report['passed_laps']} verified laps")


if __name__ == "__main__":
    main()
