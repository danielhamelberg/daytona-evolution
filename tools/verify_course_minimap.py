"""Check isolated minimap changes against a same-course, same-preset full-race capture."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageChops

from verify_course_laps import verify


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare_images(original, changed):
    if original.size != changed.size or original.size != (992, 768):
        raise ValueError("Minimap isolation check requires matching 2x 4:3 captures")
    difference = ImageChops.difference(original.convert("RGB"), changed.convert("RGB"))
    bounds = difference.getbbox()
    return {"changed_bounds": bounds,
            "within_minimap_region": bounds is None or (bounds[0] >= 600 and bounds[1] >= 420)}


def audit(reference, capture, package, reference_scene):
    old = json.loads((reference / "capture.json").read_text())
    new = json.loads((capture / "capture.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    old_run = next(run for run in old["runs"] if run["mode"] == "custom")
    new_run = next(run for run in new["runs"] if run["mode"] == "custom")
    if new["custom_rom_sha256"] != digest(package / "daytona2.zip"):
        raise ValueError("Capture/package ROM mismatch")
    if new["custom_database_sha256"] != digest(package / "games.xml"):
        raise ValueError("Capture/package database mismatch")
    if old["visual_preset"] != new["visual_preset"] or old["input_only_driver"] != new["input_only_driver"]:
        raise ValueError("Visual preset or input automation differs")
    laps = verify(capture, "custom")
    original_rows = list(csv.DictReader(reference_scene.open()))
    changed_rows = list(csv.DictReader((capture / "custom/scene.csv").open()))
    replacements = {str(model["original_model"]): str(model["model"]) for model in build["minimap"]["models"]}
    submitted = {row["model"] for row in changed_rows if row["priority"] == "3"}
    map_rows_match = all(any(dict(row, model=replacements[row["model"]]) == candidate for candidate in changed_rows)
                        for row in original_rows if row["model"] in replacements)
    originals_present = replacements.keys() <= {row["model"] for row in original_rows}
    frames = {}
    for path in sorted((capture / "custom").glob("frame_*.png")):
        other = reference / "custom" / path.name
        if path.name not in new_run["screenshots"] or digest(path) != new_run["screenshots"][path.name]:
            raise ValueError("Capture screenshot hash mismatch")
        if path.name not in old_run["screenshots"] or digest(other) != old_run["screenshots"][path.name]:
            raise ValueError("Reference screenshot hash mismatch")
        with Image.open(other) as original, Image.open(path) as changed:
            frames[path.name] = compare_images(original, changed)
    unchanged_trace = digest(reference / "custom/cars.csv") == digest(capture / "custom/cars.csv")
    complete_images = frames.keys() == new_run["screenshots"].keys()
    isolated = bool(frames) and complete_images and all(frame["within_minimap_region"] for frame in frames.values())
    visibly_changed = any(frame["changed_bounds"] for frame in frames.values())
    map_models_present = set(replacements.values()) <= submitted
    passed = (unchanged_trace and isolated and visibly_changed and originals_present and map_models_present
              and map_rows_match and laps["native_finish"] is not None and new["visual_lab_settings_unchanged"])
    return {"passed": passed, "capture": str(capture.resolve()), "reference": str(reference.resolve()),
            "package": str(package.resolve()), "trace_sha256": digest(capture / "custom/cars.csv"),
            "reference_scene_sha256": digest(reference_scene),
            "scene_sha256": digest(capture / "custom/scene.csv"), "all_car_telemetry_byte_identical": unchanged_trace,
            "relocated_models_submitted": map_models_present, "map_matrices_unchanged": originals_present and map_rows_match,
            "screenshots": frames, "native_finish": laps["native_finish"],
            "limitations": "Sampled frame isolation and native finish, not complete AI, manual-control or scenery validation"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--reference-scene", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.capture, args.package, args.reference_scene)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Minimap isolation and full-race audit:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
