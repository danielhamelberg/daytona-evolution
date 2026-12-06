"""Audit native animated-prop placement against a matched pre-placement race."""

import argparse
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

from course_compile import compile_course
from course_inspect import load_crom
from course_local_props import CODE_RANGES, LIST_END, LIST_START
from package_course import disassemble_chip


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_objects(before, after, records):
    if len(before) != 0x800000 or len(after) != 0x800000:
        raise ValueError("Expected complete 8 MiB RAM snapshots")
    targets = {(record["record_ram"] - (LIST_START - 0x600000)) // 32: record for record in records}
    if len(targets) != 8 or any(index < 0 or index >= 119 for index in targets):
        raise ValueError("Expected eight distinct native object records")
    address = struct.unpack_from(">I", before, 0x1058C4)[0]
    if address != struct.unpack_from(">I", after, 0x1058C4)[0]:
        raise ValueError("Object pool moved between matched captures")
    objects = []
    for index in range((LIST_END - LIST_START) // 32):
        if address < 0x100000 or address + 128 > len(before):
            raise ValueError("Object pool points outside valid RAM")
        original = before[address:address + 128]
        current = after[address:address + 128]
        if struct.unpack_from(">I", original, 8)[0] != 128:
            raise ValueError("Unexpected native object stride")
        expected = bytearray(original)
        if index in targets:
            record = targets[index]
            task = {0x54AC8: 0x54B38, 0x57868: 0x578A0}[record["function"]]
            if (struct.unpack_from(">I", original, 12)[0] != task
                    or list(struct.unpack_from(">3f", original, 28)) != record["original_position"]
                    or struct.unpack_from(">H", original, 42)[0] != record["original_yaw"]):
                raise ValueError("Reference object does not match the verified native record")
            struct.pack_into(">3f", expected, 28, *record["position"])
            struct.pack_into(">H", expected, 42, record["yaw"])
            objects.append({"record_ram": record["record_ram"], "object_ram": address,
                            "animation_frame": struct.unpack_from(">H", current, 6)[0],
                            "position": list(struct.unpack_from(">3f", current, 28)),
                            "yaw": struct.unpack_from(">H", current, 42)[0]})
        if current != expected:
            raise ValueError(f"Native object {index} differs beyond its expected pose")
        address += 128
    return objects


def verify_chips(reference, package, expected_crom):
    database = (package / "games.xml").read_text()
    match = re.search(r'<game\b[^>]*\bname="daytona2"[^>]*>.*?</game>', database, re.DOTALL)
    if match is None:
        raise ValueError("Missing custom game database entry")
    game = ET.fromstring(re.sub(r"<!--.*?-->", "", match.group(0), flags=re.DOTALL))
    region = game.find("roms/region[@name='crom']")
    if region is None or len(region.findall("file")) != 4:
        raise ValueError("Expected four fixed-CROM chips")
    with zipfile.ZipFile(reference / "daytona2.zip") as old, zipfile.ZipFile(package / "daytona2.zip") as new:
        if sorted(old.namelist()) != sorted(new.namelist()) or len(new.namelist()) != len(set(new.namelist())):
            raise ValueError("Package member lists differ or contain duplicates")
        members = {member.CRC: member for member in new.infolist()}
        fixed = set()
        for entry in region.findall("file"):
            member = members[int(entry.get("crc"), 0)]
            expected = disassemble_chip(expected_crom, int(entry.get("offset"), 0), int(region.get("stride")),
                                        int(region.get("chunk")), member.file_size, region.get("byte_swap") == "true")
            if new.read(member) != expected:
                raise ValueError("Packaged CROM differs from the native compiler output")
            fixed.add(member.filename)
        for name in set(new.namelist()) - fixed:
            if new.read(name) != old.read(name):
                raise ValueError(f"Local placement unexpectedly changed a non-CROM chip: {name}")
    return {"fixed_chips_checked": len(fixed), "other_chips_byte_identical": True}


def audit(reference, reference_package, capture, package, source):
    old = json.loads((reference / "capture.json").read_text())
    new = json.loads((capture / "capture.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    prior = json.loads((reference_package / "course-build.json").read_text())
    original = load_crom(source, "daytona2")
    expected, _, compiled_report = compile_course(original, build["design"])
    old_crom, _, _ = compile_course(original, prior["design"])
    records = compiled_report["local_props"]["records"]
    if build["physics"]["local_props"] != compiled_report["local_props"]:
        raise ValueError("Placement report differs from independently recompiled source")
    expected_changes = bytearray(old_crom)
    for record in records:
        offset = record["record_ram"] + 0x600000
        struct.pack_into(">3f", expected_changes, offset + 8, *record["position"])
        struct.pack_into(">H", expected_changes, offset + 2, record["yaw"])
    if expected != expected_changes:
        raise ValueError("Compilation changes more than the verified local poses")
    for manifest, directory in ((old, reference_package), (new, package)):
        if (manifest["custom_rom_sha256"] != digest(directory / "daytona2.zip")
                or manifest["custom_database_sha256"] != digest(directory / "games.xml")):
            raise ValueError("Capture/package hash mismatch")
        if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged")):
            raise ValueError("Original user data preservation failed")
    for key in ("binary_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset", "input_only_driver"):
        if old[key] != new[key]:
            raise ValueError(f"Matched capture settings differ: {key}")
    chips = verify_chips(reference_package, package, expected)
    if digest(reference / "custom/cars.csv") != digest(capture / "custom/cars.csv"):
        raise ValueError("Car telemetry changed after visual-only placement")
    snapshots = {}
    for frame in (4800, 6000):
        filename = f"custom/cars.csv.{frame}.ram"
        before, after = (reference / filename).read_bytes(), (capture / filename).read_bytes()
        for start, end in (*CODE_RANGES, (LIST_START, LIST_END + 4)):
            if (before[start - 0x600000:end - 0x600000] != old_crom[start:end]
                    or after[start - 0x600000:end - 0x600000] != expected[start:end]):
                raise ValueError("Live loader, animation code or object data differs from the compiled ROM")
        expected_program = bytearray(before[:0x100000])
        for record in records:
            struct.pack_into(">3f", expected_program, record["record_ram"] + 8, *record["position"])
            struct.pack_into(">H", expected_program, record["record_ram"] + 2, record["yaw"])
        if after[:0x100000] != expected_program:
            raise ValueError("Live program changed beyond the verified object poses")
        snapshots[frame] = {"objects": inspect_objects(before, after, records),
                            "reference_sha256": digest(reference / filename), "capture_sha256": digest(capture / filename)}
    old_run = next(run for run in old["runs"] if run["mode"] == "custom")
    new_run = next(run for run in new["runs"] if run["mode"] == "custom")
    if old_run["exit_code"] or new_run["exit_code"] or old_run["screenshots"].keys() != new_run["screenshots"].keys():
        raise ValueError("Incomplete matched capture")
    differences = {}
    for name in new_run["screenshots"]:
        before, after = reference / "custom" / name, capture / "custom" / name
        if digest(before) != old_run["screenshots"][name] or digest(after) != new_run["screenshots"][name]:
            raise ValueError("Screenshot hash mismatch")
        with Image.open(before) as first, Image.open(after) as second:
            if first.size != second.size:
                raise ValueError("Screenshot dimensions differ")
            differences[name] = ImageChops.difference(first.convert("RGB"), second.convert("RGB")).getbbox()
    if not any(differences.values()):
        raise ValueError("No visible evidence of the placement change")
    return {"passed": True, "scope": "Native rigid-prop placement and matched visual-only regression",
            "capture": str(capture.resolve()), "reference": str(reference.resolve()),
            "changed_records": compiled_report["local_props"]["changed_records"], "chips": chips,
            "all_car_telemetry_byte_identical": True, "snapshots": snapshots,
            "all_119_object_states_preserved_except_expected_poses": True,
            "screenshot_changed_bounds": differences,
            "limitations": "Two sampled native object states; not procedural actors, wreck scripts, human handling or complete visual design"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "reference-package", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.reference_package, args.capture, args.package, args.source)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Native local-prop placement audit: PASS")


if __name__ == "__main__":
    main()
