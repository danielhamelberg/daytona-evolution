"""Verify packaged animated geometry, every frame/LOD vertex, and a matched native race capture."""

import argparse
import csv
import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from PIL import Image, ImageChops

from course_animated_props import compile_animated_props, to_world
from course_compile import transform_point
from course_scene import decode_model, tessellate_polygon
from verify_course_local_props import digest, inspect_objects


def read_regions(package):
    """Reassemble chip bytes, including BOTE's half-filled 32 MiB bank-slot mirrors."""
    match = re.search(r'<game\b[^>]*\bname="daytona2"[^>]*>.*?</game>', (package / "games.xml").read_text(), re.DOTALL)
    if match is None:
        raise ValueError("Missing Daytona 2 package entry")
    game = ET.fromstring(re.sub(r"<!--.*?-->", "", match.group(0), flags=re.DOTALL))
    sizes = {"crom": 0x800000, "banked_crom": 0x8000000, "vrom": 0x4000000}
    regions = {}
    with zipfile.ZipFile(package / "daytona2.zip") as archive:
        members = {member.CRC: member for member in archive.infolist()}
        for region in game.findall("roms/region"):
            name = region.get("name")
            if name not in sizes:
                continue
            data = bytearray(b"\xff" * sizes[name])
            stride, chunk = int(region.get("stride")), int(region.get("chunk"))
            slot_extents = {}
            if stride < chunk or chunk not in (1, 2):
                raise ValueError("Unsupported packaged chip layout")
            for entry in region.findall("file"):
                chip = archive.read(members[int(entry.get("crc"), 0)])
                offset = int(entry.get("offset"), 0)
                if not chip or len(chip) % chunk or offset < 0 or offset + (len(chip) // chunk - 1) * stride + chunk > len(data):
                    raise ValueError("Packaged chip extends beyond its region")
                for lane in range(chunk):
                    address = offset + (chunk - lane - 1 if region.get("byte_swap") == "true" else lane)
                    data[address:address + (len(chip) // chunk - 1) * stride + 1:stride] = chip[lane::chunk]
                base = offset // 0x2000000 * 0x2000000
                extent = offset - base + (len(chip) // chunk - 1) * stride + chunk
                slot_extents[base] = max(slot_extents.get(base, 0), extent)
            if name == "banked_crom":
                if slot_extents != {0: 0x2000000, 0x2000000: 0x2000000, 0x4000000: 0x1000000, 0x6000000: 0x1000000}:
                    raise ValueError("Unexpected BOTE bank-slot population")
                for base in (0x4000000, 0x6000000):
                    data[base + 0x1000000:base + 0x2000000] = data[base:base + 0x1000000]
            regions[name] = bytes(data)
    if regions.keys() != sizes.keys():
        raise ValueError("Missing packaged ROM region")
    return regions


def inspect_geometry(original_vrom, vrom, report, warp):
    maximum, vertices, models = 0, 0, 0
    for obj in report["objects"]:
        record = obj["placement"]
        for model in obj["models"]:
            polygons, _ = decode_model(original_vrom, model["original_model"], model["local_origin"])
            required = []
            for polygon in polygons:
                world = dict(polygon, vertices=[dict(vertex, position=to_world(vertex["position"], record["original_position"], record["original_yaw"]))
                                                for vertex in polygon["vertices"]])
                for piece in tessellate_polygon(world, warp):
                    required.append([transform_point(vertex["position"], warp) for vertex in piece])
            actual, end = decode_model(vrom, model["model"], model["local_origin"])
            if len(actual) != len(required) or end != model["model"] * 4 + model["bytes"]:
                raise ValueError("Animated polygon count or allocation length mismatch")
            for polygon, expected in zip(actual, required):
                if len(polygon["vertices"]) != len(expected):
                    raise ValueError("Animated polygon corner count mismatch")
                for vertex, position in zip(polygon["vertices"], expected):
                    world = to_world(vertex["position"], record["position"], record["yaw"])
                    distance = math.dist(world, position)
                    if not math.isfinite(distance) or distance > 0.0005:
                        raise ValueError("Animated vertex does not follow the authored world deformation")
                    maximum = max(maximum, distance)
                    vertices += 1
            models += 1
    return {"models": models, "vertices": vertices, "maximum_world_quantization_distance": maximum}


def audit(reference, reference_package, capture, package, source):
    old = json.loads((reference / "capture.json").read_text())
    new = json.loads((capture / "capture.json").read_text())
    build = json.loads((package / "course-build.json").read_text())
    for manifest, directory in ((old, reference_package), (new, package)):
        if (manifest["custom_rom_sha256"] != digest(directory / "daytona2.zip")
                or manifest["custom_database_sha256"] != digest(directory / "games.xml")
                or not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged"))):
            raise ValueError("Capture/package hashes or original-data preservation disagree")
    for key in ("binary_sha256", "config_sha256", "seed_nvram_sha256", "visual_preset", "input_only_driver"):
        if old[key] != new[key]:
            raise ValueError(f"Matched capture settings differ: {key}")
    before, after = read_regions(reference_package), read_regions(package)
    original = {name: (source / (name + ".bin")).read_bytes() for name in before}
    bank, vrom, report = compile_animated_props(original["crom"], original["banked_crom"], original["vrom"],
                                               before["banked_crom"], before["vrom"], build["design"])
    if (after["crom"] != before["crom"] or after["banked_crom"] != bank or after["vrom"] != vrom
            or json.loads(json.dumps(report)) != build["animated_meshes"]):
        raise ValueError("Packaged regions differ from the isolated animated-mesh rewrite")
    region_hashes = {name: hashlib.sha256(data).hexdigest() for name, data in after.items()}
    if region_hashes != build["region_sha256"]:
        raise ValueError("Package region hashes differ from the build report")
    geometry = inspect_geometry(original["vrom"], after["vrom"], report, build["design"]["warp"])
    if digest(reference / "custom/cars.csv") != digest(capture / "custom/cars.csv"):
        raise ValueError("Animated scenery changed car telemetry")
    records = [dict(record, original_position=record["position"], original_yaw=record["yaw"])
               for record in build["physics"]["local_props"]["records"]]
    snapshots = {}
    for frame in (4800, 6000):
        filename = f"custom/cars.csv.{frame}.ram"
        old_ram, new_ram = (reference / filename).read_bytes(), (capture / filename).read_bytes()
        if old_ram[:0x100000] != new_ram[:0x100000]:
            raise ValueError("Native program/object data changed after the mesh-only rewrite")
        snapshots[frame] = inspect_objects(old_ram, new_ram, records)
    old_run = next(run for run in old["runs"] if run["mode"] == "custom")
    new_run = next(run for run in new["runs"] if run["mode"] == "custom")
    if old_run["exit_code"] or new_run["exit_code"] or old_run["screenshots"].keys() != new_run["screenshots"].keys():
        raise ValueError("Incomplete matched capture")
    differences = {}
    for name in new_run["screenshots"]:
        first, second = reference / "custom" / name, capture / "custom" / name
        if digest(first) != old_run["screenshots"][name] or digest(second) != new_run["screenshots"][name]:
            raise ValueError("Screenshot hash mismatch")
        with Image.open(first) as first_image, Image.open(second) as second_image:
            if first_image.size != second_image.size:
                raise ValueError("Screenshot dimensions differ")
            differences[name] = ImageChops.difference(first_image.convert("RGB"), second_image.convert("RGB")).getbbox()
    if not any(differences.values()):
        raise ValueError("No captured visible effect from rebuilt animated meshes")
    replacements = {model["model"] for obj in report["objects"] for model in obj["models"]}
    with (capture / "custom/scene.csv").open() as scene:
        rendered = replacements & {int(row["model"]) for row in csv.DictReader(scene)}
    return {"passed": True, "scope": "All packaged animated frame/LOD meshes plus matched native regression",
            "region_sha256": region_hashes, "geometry": geometry, "snapshots": snapshots,
            "all_car_telemetry_byte_identical": True, "screenshot_changed_bounds": differences,
            "replacement_models_submitted_at_frame_6000": sorted(rendered),
            "limitations": "Vertex correspondence and sampled captures, not complete visual continuity, human handling, procedural actors or wreck scripts"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("reference", "reference-package", "capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.reference, args.reference_package, args.capture, args.package, args.source)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print("Packaged animated geometry and matched native race audit: PASS")


if __name__ == "__main__":
    main()
