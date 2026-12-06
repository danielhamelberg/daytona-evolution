"""Verify native wreck-table placement, collision surfaces, original spawn code and race regression."""

import argparse
import csv
import json
import math
import struct
import subprocess
from pathlib import Path

from course_compile import compile_course
from course_inspect import decode_course, load_crom
from course_wrecks import GUARDED_RANGES
from verify_course_grid import ROOT, run_probe
from verify_course_local_props import digest, verify_chips


def inspect_controllers(before, after, groups):
    if len(before) != 0x800000 or len(after) != 0x800000:
        raise ValueError("Expected full native RAM snapshots")
    address = struct.unpack_from(">I", before, 0x1058C4)[0]
    if address != struct.unpack_from(">I", after, 0x1058C4)[0]:
        raise ValueError("Native object pools differ")
    targets = {(group["controller_ram"] - 0xBA8DC) // 32: group["records"][0] for group in groups}
    if set(targets) != {112, 113, 114}:
        raise ValueError("Unexpected native wreck controllers")
    controllers = []
    for index in range(119):
        if address < 0x100000 or address + 128 > len(before):
            raise ValueError("Native object outside valid RAM")
        old, current = before[address:address + 128], after[address:address + 128]
        if struct.unpack_from(">I", old, 8)[0] != 128:
            raise ValueError("Unexpected native object stride")
        expected = bytearray(old)
        if index in targets:
            record = targets[index]
            if list(struct.unpack_from(">3f", old, 28)) != record["original_position"]:
                raise ValueError("Reference controller does not match the source position")
            struct.pack_into(">3f", expected, 28, *record["position"])
            controllers.append({"object_ram": address, "position": record["position"],
                                "task": struct.unpack_from(">I", current, 12)[0], "state": current[0x72]})
        if current != expected:
            raise ValueError(f"Native object {index} changed beyond the expected controller placement")
        address += 128
    return controllers


def observe_spawns(trace, records):
    found = {}
    with trace.open() as source:
        for row in csv.DictReader(source):
            if row["slot"] == "-1" or int(row["task"]) not in (0x28804, 0x28834):
                continue
            for record in records:
                if record["kind"] != "wreck":
                    continue
                if math.hypot(float(row["x"]) - record["position"][0], float(row["z"]) - record["position"][2]) < 0.001:
                    key = f'{record["position_ram"]}:{row["address"]}'
                    found.setdefault(key, {"table_record": record["position_ram"], "car": int(row["address"]), "first_frame": int(row["frame"])})
    return list(found.values())


def audit(reference, reference_package, capture, package, source, output):
    old = json.loads((reference / "capture.json").read_text())
    new = json.loads((capture / "capture.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    prior = json.loads((reference_package / "course-build.json").read_text())
    original = load_crom(source, "daytona2")
    compiled, course, compilation = compile_course(original, build["design"])
    old_crom, _, _ = compile_course(original, prior["design"])
    wrecks = compilation["wrecks"]
    if wrecks != build["physics"]["wrecks"]:
        raise ValueError("Wreck report differs from independently compiled source")
    records = [record for group in wrecks["groups"] for record in group["records"]]
    expected = bytearray(old_crom)
    for record in records:
        offset = record["position_ram"] + 0x600000
        struct.pack_into(">3f", expected, offset, *record["position"])
        if record["kind"] == "wreck":
            struct.pack_into(">H", expected, offset + 14, record["yaw"])
    if compiled != expected:
        raise ValueError("Compilation changes more than the verified wreck placements")
    for manifest, directory in ((old, reference_package), (new, package)):
        if (manifest["custom_rom_sha256"] != digest(directory / "daytona2.zip")
                or manifest["custom_database_sha256"] != digest(directory / "games.xml")
                or not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged"))
                or any(run["exit_code"] for run in manifest["runs"])):
            raise ValueError("Capture/package hash, completion or preservation mismatch")
    for key in ("binary_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset", "input_only_driver"):
        if old[key] != new[key]:
            raise ValueError(f"Matched capture settings differ: {key}")
    chips = verify_chips(reference_package, package, compiled)
    snapshots = {}
    for frame in (4800, 6000):
        filename = f"custom/cars.csv.{frame}.ram"
        before, after = (reference / filename).read_bytes(), (capture / filename).read_bytes()
        for start, end in GUARDED_RANGES:
            if before[start - 0x600000:end - 0x600000] != old_crom[start:end] or after[start - 0x600000:end - 0x600000] != compiled[start:end]:
                raise ValueError("Live wreck tables or code differ from the compiled ROM")
        expected_live = bytearray(before[:0x100000])
        for record in records:
            struct.pack_into(">3f", expected_live, record["position_ram"], *record["position"])
            if record["kind"] == "wreck":
                struct.pack_into(">H", expected_live, record["position_ram"] + 14, record["yaw"])
        if expected_live != after[:0x100000]:
            raise ValueError("Unexpected native program change")
        snapshots[frame] = inspect_controllers(before, after, wrecks["groups"])
    output.mkdir(parents=True, exist_ok=False)
    collision = run_probe(compiled, course, [record["position"] for record in records], output, "authored")
    original_collision = run_probe(original, decode_course(original, "daytona2", 1),
                                   [record["original_position"] for record in records], output, "original")
    for record, old_hit, new_hit in zip(records, original_collision, collision):
        if (old_hit[0] != record["surface"] or new_hit[0] != record["surface"] or old_hit[2] != new_hit[2]
                or not math.isfinite(old_hit[1]) or not math.isfinite(new_hit[1])):
            raise ValueError("Wreck placement crossed a native surface/material boundary")
    probe = ROOT / "build/native_course_wreck_probe"
    for label in ("original", "authored"):
        command = [str(probe), str(output / f"{label}.crom"), str(capture / "custom/cars.csv.6000.ram")]
        result = subprocess.run(command, capture_output=True, text=True, check=True)
        (output / f"{label}-spawn.log").write_text(result.stdout + result.stderr)
    unchanged = digest(reference / "custom/cars.csv") == digest(capture / "custom/cars.csv")
    return {"passed": True, "scope": "Native authored wreck positions, collision and isolated original spawn/retirement code",
            "capture": str(capture.resolve()), "package": str(package.resolve()), "chips": chips,
            "snapshots": snapshots, "records": records, "original_collision": original_collision, "authored_collision": collision,
            "native_ground_height_changes": [new_hit[1] - old_hit[1] for old_hit, new_hit in zip(original_collision, collision)],
            "native_spawn_cases_per_rom": 9, "spawn_probe_sha256": digest(probe),
            "collision_probe_sha256": digest(ROOT / "build/native_course_probe"),
            "all_car_telemetry_byte_identical": unchanged,
            "naturally_observed_scripted_spawn_matches": observe_spawns(capture / "custom/cars.csv", records),
            "limitations": "Isolated native spawn calls exercise selected slots, not the full event eligibility/activation state machine; matched race may not trigger a scripted accident"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "reference-package", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.reference_package, args.capture, args.package, args.source, args.output)
    (args.output / "proof.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print("Native wreck placement and spawn-code audit: PASS")
    print("Naturally observed scripted spawn matches:", len(report["naturally_observed_scripted_spawn_matches"]))


if __name__ == "__main__":
    main()
