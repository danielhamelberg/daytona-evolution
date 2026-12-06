"""Audit the native corner-zone package and compare explicitly scoped AI race telemetry."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path

from course_ai_zones import compile_ai_zones, validate_zones
from course_compile import compile_course
from course_inspect import load_crom
from verify_course_ai import NORMAL_TASK, RETIRED_TASK, audit as audit_race
from verify_course_ai_trace import inspect_row, native_fields
from verify_course_local_props import digest, verify_chips


def summarize(rows, controls, ranges):
    indexed = {}
    for row in controls:
        key = (row["frame"], row["address"])
        if key in indexed:
            raise ValueError("Duplicate native AI sample")
        indexed[key] = row
    retirements = {}
    requests, saturated = [], 0
    for row in rows:
        if row["course"] != "1" or row["slot"] == "-1":
            continue
        if int(row["task"]) == RETIRED_TASK:
            retirements.setdefault(row["address"], {key: int(row[key]) for key in ("frame", "scene", "segment")})
        if (row["scene"] != "17" or int(row["task"]) != NORMAL_TASK or int(row["raw_laps"]) < 1
                or not any(start < int(row["segment"]) < end for start, end in ranges)):
            continue
        control = indexed.get((row["frame"], row["address"]))
        if control is None or control["slot"] != row["slot"]:
            raise ValueError("Missing or mismatched native AI sample")
        if int(control["field_b7"]):
            continue
        request = float(control["offset_31c"])
        if not math.isfinite(request):
            raise ValueError("Nonfinite lateral request")
        requests.append(abs(request))
        saturated += abs(int(control["steering"])) >= 32767
    if not requests:
        raise ValueError("No healthy interior-zone race samples")
    return {"race_retirements": sum(row["scene"] == 17 for row in retirements.values()),
            "capture_retirements_including_post_finish": len(retirements),
            "first_retirements": retirements, "healthy_interior_zone_samples": len(requests),
            "mean_absolute_lateral_request": sum(requests) / len(requests),
            "nonzero_lateral_requests": sum(value != 0 for value in requests),
            "saturated_steering_samples": saturated, "saturated_steering_fraction": saturated / len(requests)}


def audit(reference, reference_package, capture, package, source):
    original = load_crom(source, "daytona2")
    prior = json.loads((reference_package / "course-build.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    old_crom, _, _ = compile_course(original, prior["design"])
    crom, _, _ = compile_course(original, build["design"])
    expected, _ = compile_ai_zones(original, old_crom, build["design"])
    if crom != expected:
        raise ValueError("CROM changes exceed the beginner pointer and reserved corner table")
    for region in ("banked_crom", "vrom"):
        if build["region_sha256"][region] != prior["region_sha256"][region]:
            raise ValueError("Corner zones unexpectedly change graphics regions")
    chips = verify_chips(reference_package, package, crom)
    ranges = validate_zones(build["design"]["ai_corner_zones"])
    manifests, reports = [], {}
    for directory, packaged, compiled in ((reference, reference_package, old_crom), (capture, package, crom)):
        manifest = json.loads((directory / "capture.json").read_text())
        packaged_build = json.loads((packaged / "course-build.json").read_text())
        if (manifest["custom_rom_sha256"] != digest(packaged / "daytona2.zip")
                or manifest["custom_database_sha256"] != digest(packaged / "games.xml")
                or hashlib.sha256(compiled).hexdigest() != packaged_build["region_sha256"]["crom"]):
            raise ValueError("Capture/package/source hash mismatch")
        if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged",
                                             "visual_lab_settings_unchanged", "input_only_driver", "ai_trace")):
            raise ValueError("Capture lacks preservation checks or required telemetry")
        run = next(run for run in manifest["runs"] if run["mode"] == "custom")
        if run["exit_code"]:
            raise ValueError("Capture did not complete successfully")
        for name, checksum in run["screenshots"].items():
            if digest(directory / "custom" / name) != checksum:
                raise ValueError("Screenshot hash mismatch")
        race = audit_race(directory)
        if not race["passed"]:
            raise ValueError("Native grid, opponent laps or player finish did not pass")
        with (directory / "custom/cars.csv").open() as stream:
            rows = list(csv.DictReader(stream))
        with (directory / "custom/ai.csv").open() as stream:
            controls = list(csv.DictReader(stream))
        checked = 0
        for frame in (4800, 6000):
            ram = (directory / f"custom/cars.csv.{frame}.ram").read_bytes()
            samples = [row for row in controls if int(row["frame"]) == frame]
            if len(samples) != 40 or len({row["address"] for row in samples}) != 40:
                raise ValueError("Snapshot must contain 40 distinct cars")
            for row in samples:
                inspect_row(row, native_fields(ram, compiled, int(row["address"])))
                checked += 1
        report = summarize(rows, controls, ranges)
        if report["race_retirements"] != sum(opponent["first_race_retirement"] is not None
                                             for opponent in race["opponents"].values()):
            raise ValueError("Race retirement scopes disagree")
        report.update(native_snapshot_rows_checked=checked, native_player_finish=race["native_player_finish"],
                      minimum_complete_normal_laps_per_opponent=min(sum(lap["passed"] for lap in opponent["laps"])
                                                                   for opponent in race["opponents"].values()),
                      car_trace_sha256=digest(directory / "custom/cars.csv"),
                      ai_trace_sha256=digest(directory / "custom/ai.csv"))
        reports[str(directory.resolve())] = report
        manifests.append(manifest)
    for key in ("binary_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset"):
        if manifests[0][key] != manifests[1][key]:
            raise ValueError(f"Matched capture settings differ: {key}")
    return {"passed": True, "scope": "Native corner-zone data isolation and matched full-race traffic comparison",
            "chips": chips, "only_beginner_pointer_and_reserved_table_changed": True,
            "banked_crom_and_vrom_unchanged": True, "ranges": ranges, "comparisons": reports,
            "limitations": "Race retirements use scene 17; capture totals also include post-finish scenes. "
                           "Request statistics use normal-task NPCs, raw lap >= 1, field B7 zero and strict zone interiors. "
                           "Different race trajectories produce different sample counts. This single paired run does not "
                           "prove general crash rates, human handling or all settings. Native zones do not force positions or ban passing."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "reference-package", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.reference_package, args.capture, args.package, args.source)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Native corner-zone package and traffic audit: PASS")


if __name__ == "__main__":
    main()
