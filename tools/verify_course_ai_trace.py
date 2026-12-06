"""Check read-only native AI telemetry against RAM snapshots and a pre-observer race."""

import argparse
import csv
import hashlib
import json
import math
import struct
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from verify_course_local_props import digest, verify_chips


def native_fields(ram, crom, address):
    if not 0x100000 <= address <= len(ram) - 0x1000 or address % 4:
        raise ValueError("Invalid AI car address")
    fields = {}
    layouts = {"route": (0x118, ">I"), "velocity_yaw": (0x48, ">H"), "path_heading": (0x302, ">H"),
               "lateral_offset": (0x30C, ">f"), "steering": (0xC0, ">i"), "throttle": (0x100, ">I"),
               "brake": (0xBC, ">I"), "controller": (0xF18, ">I"), "field_b7": (0xB7, ">B"),
               "field_c8": (0xC8, ">B"), "surface_flags": (0x1B4, ">H"), "recovery_timer": (0x8C, ">H"),
               "field_18": (0x18, ">I"), "field_90": (0x90, ">f"), "acceleration_ratio": (0x2E0, ">f"),
               "field_2c4": (0x2C4, ">f"), "offset_318": (0x318, ">f"), "offset_31c": (0x31C, ">f")}
    for name, (offset, layout) in layouts.items():
        fields[name] = struct.unpack_from(layout, ram, address + offset)[0]
    offset = struct.unpack_from(">H", ram, address + 0x116)[0]
    route, record = fields["route"], None
    point = route + offset
    if offset % 28 == 0 and offset < 200 * 28:
        if route >= 0xFF800000 and point + 28 <= 0xFF800000 + len(crom):
            record = crom[point - 0xFF800000:point - 0xFF800000 + 28]
        elif route >= 0x100000 and point + 28 <= len(ram):
            record = ram[point:point + 28]
    fields["route_valid"] = int(record is not None)
    fields["route_speed"] = struct.unpack_from(">f", record, 12)[0] if record is not None else 0.0
    return fields


def inspect_row(row, expected):
    for name, value in expected.items():
        actual = float(row[name]) if isinstance(value, float) else int(row[name])
        if isinstance(value, float):
            if not math.isfinite(value) or not math.isfinite(actual) or not math.isclose(value, actual, rel_tol=1e-8, abs_tol=1e-8):
                raise ValueError(f"Native AI float mismatch: {name}")
        elif actual != value:
            raise ValueError(f"Native AI integer mismatch: {name}")


def audit(reference, capture, package, source):
    old = json.loads((reference / "capture.json").read_text())
    new = json.loads((capture / "capture.json").read_text())
    for key in ("custom_rom_sha256", "custom_database_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset", "input_only_driver"):
        if old[key] != new[key]:
            raise ValueError(f"Observer comparison settings differ: {key}")
    if (new["custom_rom_sha256"] != digest(package / "daytona2.zip")
            or new["custom_database_sha256"] != digest(package / "games.xml") or not new["ai_trace"]):
        raise ValueError("Observer capture/package mismatch")
    old_run = next(run for run in old["runs"] if run["mode"] == "custom")
    new_run = next(run for run in new["runs"] if run["mode"] == "custom")
    if old_run["exit_code"] or new_run["exit_code"] or old_run["screenshots"] != new_run["screenshots"]:
        raise ValueError("Observer changed screenshots or did not complete")
    for name, checksum in new_run["screenshots"].items():
        if digest(capture / "custom" / name) != checksum or digest(reference / "custom" / name) != checksum:
            raise ValueError("Observer screenshot files do not match their recorded hashes")
    if digest(capture / "custom/cars.csv") != digest(reference / "custom/cars.csv"):
        raise ValueError("Observer changed native car telemetry")
    build = json.loads((package / "course-build.json").read_text())
    crom, _, _ = compile_course(load_crom(source, "daytona2"), build["design"])
    if hashlib.sha256(crom).hexdigest() != build["region_sha256"]["crom"]:
        raise ValueError("Observer source compilation does not match package CROM")
    verify_chips(package, package, crom)
    with (capture / "custom/ai.csv").open() as source_file:
        rows = list(csv.DictReader(source_file))
    checked = 0
    for frame in (4800, 6000):
        ram = (capture / f"custom/cars.csv.{frame}.ram").read_bytes()
        samples = [row for row in rows if int(row["frame"]) == frame]
        if len(samples) != 40 or len({row["address"] for row in samples}) != 40:
            raise ValueError("Observer snapshot does not contain all 40 distinct cars")
        for row in samples:
            inspect_row(row, native_fields(ram, crom, int(row["address"])))
            checked += 1
    return {"passed": True, "scope": "Native AI controller telemetry and observational noninterference",
            "native_snapshot_rows_checked": checked, "ai_trace_sha256": digest(capture / "custom/ai.csv"),
            "car_trace_byte_identical": True, "screenshots_byte_identical": True,
            "reference_binary_sha256": old["binary_sha256"], "observer_binary_sha256": new["binary_sha256"],
            "limitations": "Two RAM snapshots validate field interpretation; route_speed is the current nominal point, not the final next-point/modifier-adjusted AI target. Main cars.csv input_* fields are shared player inputs, not NPC controls."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.capture, args.package, args.source)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Read-only AI observer and native field audit: PASS")


if __name__ == "__main__":
    main()
