"""Verify native beacon geometry, actual packaged chips and matched visual-only race behavior."""

import argparse
import csv
import hashlib
import json
import math
import struct
from pathlib import Path

from PIL import Image, ImageChops

from course_inspect import decode_course
from course_landmarks import beacon_polygons, compile_landmarks
from course_scene import decode_model
from verify_course_ai import audit as audit_race
from verify_course_animated_props import read_regions
from verify_course_local_props import digest
from verify_course_laps import verify as verify_laps


def trace_prefix(data, last_frame):
    if not data.endswith(b"\n") or last_frame < 6 or last_frame % 6:
        raise ValueError("Invalid complete trace or terminal sample frame")
    lines = data.splitlines(keepends=True)
    selected, latest = lines[:1], 0
    for line in lines[1:]:
        frame = int(line.partition(b",")[0])
        if frame > last_frame:
            break
        if frame < latest:
            raise ValueError("Trace frame order is not monotonic")
        selected.append(line)
        latest = frame
    if latest != last_frame:
        raise ValueError("Reference trace does not reach the requested sample frame")
    return b"".join(selected)


def inspect_presets(reference, captures):
    baseline = json.loads((reference / "capture.json").read_text())
    traces = {name: (reference / "custom" / name).read_bytes() for name in ("cars.csv", "ai.csv")}
    reports = {}
    for capture in captures:
        manifest = json.loads((capture / "capture.json").read_text())
        for key in ("binary_sha256", "custom_rom_sha256", "custom_database_sha256", "original_rom_sha256",
                    "seed_nvram_sha256", "config_sha256"):
            if manifest[key] != baseline[key]:
                raise ValueError(f"Preset capture settings/package differ: {key}")
        if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged",
                                             "visual_lab_settings_unchanged", "input_only_driver", "ai_trace")):
            raise ValueError("Preset capture lacks preservation/diagnostic checks")
        preset = manifest["visual_preset"]
        if preset not in ("original", "evolution", "arcade") or preset in reports:
            raise ValueError("Unknown or duplicate preset capture")
        run = next(run for run in manifest["runs"] if run["mode"] == "custom")
        frames = int(run["argv"][run["argv"].index("--run-frames") + 1])
        scale = int(run["argv"][run["argv"].index("--render-scale") + 1])
        if run["exit_code"] or scale != 2 or not run["screenshots"]:
            raise ValueError("Preset capture failed or is not the expected 2x smoke test")
        for name, data in traces.items():
            if (capture / "custom" / name).read_bytes() != trace_prefix(data, frames // 6 * 6):
                raise ValueError("Preset changed or truncated native driving/controller telemetry")
        for name, checksum in run["screenshots"].items():
            if digest(capture / "custom" / name) != checksum:
                raise ValueError("Preset screenshot hash mismatch")
        laps = verify_laps(capture, "custom")
        if laps["passed_laps"] < 1:
            raise ValueError("Preset smoke test did not complete a verified player lap")
        reports[preset] = {"capture": str(capture.resolve()), "run_frames": frames, "render_scale": scale,
                           "passed_player_laps": laps["passed_laps"], "native_trace_prefixes_byte_identical": True,
                           "screenshot_sha256": run["screenshots"],
                           "limitations": "Early-race preset smoke test, not a full-race or all-render-scales validation"}
    return reports


def inspect_geometry(crom, before, after, report, design):
    course = decode_course(crom, "daytona2", 1)
    results = []
    if len(report["records"]) != len(design["landmarks"]["gates"]):
        raise ValueError("Beacon report does not cover every authored station")
    for record, gate in zip(report["records"], design["landmarks"]["gates"]):
        old, old_end = decode_model(before, record["host_model"], record["world_origin"])
        actual, end = decode_model(after, record["model"], record["world_origin"])
        authored, _ = beacon_polygons(course, gate)
        if (len(old) != record["original_polygons"] or old_end - record["host_model"] * 4 != record["original_bytes"]
                or len(actual) != len(old) + len(authored) or end - record["model"] * 4 != record["bytes"]):
            raise ValueError("Beacon host or authored polygon count/length mismatch")
        expected_prefix = bytearray(before[record["host_model"] * 4:old_end])
        offset = record["original_terminal_header_offset"] + 4
        flags = struct.unpack_from("<I", expected_prefix, offset)[0]
        struct.pack_into("<I", expected_prefix, offset, flags & ~4)
        start = record["model"] * 4
        if after[start:start + len(expected_prefix)] != expected_prefix:
            raise ValueError("Existing host mesh changed beyond its termination flag")
        maximum_error, vertices = 0, []
        for polygon, expected in zip(actual[len(old):], authored):
            header = polygon["header"]
            color = sum(channel << shift for channel, shift in zip(expected["color"], (24, 16, 8)))
            if header[0] != 64 or header[1] & ~4 != 0x13 or header[2:4] != [0, 0] or header[4:] != [color, 0, 0x810000]:
                raise ValueError("Authored material is not opaque, untextured, unlit and no-LOS-return")
            if len(polygon["vertices"]) != len(expected["positions"]):
                raise ValueError("Beacon corner count mismatch")
            for vertex, position in zip(polygon["vertices"], expected["positions"]):
                distance = math.dist(vertex["position"], position)
                if not math.isfinite(distance) or distance > math.sqrt(3) / 4096:
                    raise ValueError("Packed beacon vertex differs from the authored world position")
                maximum_error = max(maximum_error, distance)
                vertices.append(vertex["position"])
        minimum = [min(point[axis] for point in vertices) for axis in range(3)]
        maximum = [max(point[axis] for point in vertices) for axis in range(3)]
        underlying = [surface for surface in course["surfaces"]
                      if all(max(point[axis] for point in surface["vertices"]) >= minimum[axis] - 1
                             and min(point[axis] for point in surface["vertices"]) <= maximum[axis] + 1 for axis in (0, 2))]
        ceiling = max(point[1] for surface in underlying for point in surface["vertices"])
        clearance = minimum[1] - ceiling
        if clearance < 8 - 1 / 4096:
            raise ValueError("Native beacon overlaps its reserved driving clearance")
        results.append({"segment": gate["segment"], "authored_polygons": len(authored), "vertices": len(vertices),
                        "maximum_quantization_distance": maximum_error, "minimum_vertical_clearance": clearance,
                        "original_host_bytes_preserved_except_termination": True})
    return results


def audit(reference, reference_package, capture, package, source):
    prior = json.loads((reference_package / "course-build.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    before, after = read_regions(reference_package), read_regions(package)
    arena = prior["world_props"]["arena_start"] + prior["world_props"]["allocated_bytes"]
    bank, vrom, report = compile_landmarks(before["crom"], (source / "banked_crom.bin").read_bytes(),
                                         before["banked_crom"], before["vrom"], build["design"], arena)
    if (after["crom"] != before["crom"] or after["banked_crom"] != bank or after["vrom"] != vrom
            or json.loads(json.dumps(report)) != build["landmarks"]):
        raise ValueError("Actual package differs from the isolated authored-beacon rewrite")
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in after.items()}
    if hashes != build["region_sha256"]:
        raise ValueError("Actual ROM regions disagree with their recorded hashes")
    geometry = inspect_geometry(after["crom"], before["vrom"], after["vrom"], report, build["design"])
    manifests = []
    for directory, packaged in ((reference, reference_package), (capture, package)):
        manifest = json.loads((directory / "capture.json").read_text())
        if (manifest["custom_rom_sha256"] != digest(packaged / "daytona2.zip")
                or manifest["custom_database_sha256"] != digest(packaged / "games.xml")
                or not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged",
                                                     "visual_lab_settings_unchanged", "input_only_driver", "ai_trace"))):
            raise ValueError("Capture/package hashes or preservation checks disagree")
        manifests.append(manifest)
    for key in ("binary_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset"):
        if manifests[0][key] != manifests[1][key]:
            raise ValueError(f"Matched capture settings differ: {key}")
    for name in ("cars.csv", "ai.csv"):
        if digest(reference / "custom" / name) != digest(capture / "custom" / name):
            raise ValueError(f"Beacon changed native driving/control telemetry: {name}")
    runs = [next(run for run in manifest["runs"] if run["mode"] == "custom") for manifest in manifests]
    if any(run["exit_code"] for run in runs) or runs[0]["screenshots"].keys() != runs[1]["screenshots"].keys():
        raise ValueError("Incomplete matched beacon captures")
    differences = {}
    for name in runs[0]["screenshots"]:
        paths = [directory / "custom" / name for directory in (reference, capture)]
        if any(digest(path) != run["screenshots"][name] for path, run in zip(paths, runs)):
            raise ValueError("Screenshot hash mismatch")
        with Image.open(paths[0]) as first, Image.open(paths[1]) as second:
            if first.size != second.size:
                raise ValueError("Screenshot sizes differ")
            differences[name] = ImageChops.difference(first.convert("RGB"), second.convert("RGB")).getbbox()
    if not any(differences.values()):
        raise ValueError("No captured visible effect from authored beacons")
    race = audit_race(capture)
    if not race["passed"]:
        raise ValueError("Native grid, opponent laps or player race did not pass")
    with (capture / "custom/scene.csv").open() as stream:
        submitted = {int(row["model"]) for row in csv.DictReader(stream)}
    return {"passed": True, "scope": "Native authored geometry, unchanged physics and visible matched-race evidence",
            "region_sha256": hashes, "crom_byte_identical": True, "all_car_and_controller_telemetry_byte_identical": True,
            "geometry": geometry, "changed_screenshot_bounds": differences,
            "beacon_models_submitted_at_6000": [record["model"] for record in report["records"] if record["model"] in submitted],
            "native_player_finish": race["native_player_finish"], "opponents_with_complete_normal_lap": race["opponents_with_complete_normal_lap"],
            "race_retirements": sum(opponent["first_race_retirement"] is not None for opponent in race["opponents"].values()),
            "limitations": "One paired input-driven race. Eight-unit clearance is a conservative vertex-height bound over overlapping "
                           "native surface bounds, not a new collision mesh. Does not verify every camera, setting, manual handling or moving actors."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "reference-package", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--preset-capture", type=Path, nargs="+", default=[])
    args = parser.parse_args()
    report = audit(args.reference, args.reference_package, args.capture, args.package, args.source)
    if args.preset_capture:
        report["preset_smoke_tests"] = inspect_presets(args.capture, args.preset_capture)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Native beacons, collision clearance and unchanged driving audit: PASS")


if __name__ == "__main__":
    main()
