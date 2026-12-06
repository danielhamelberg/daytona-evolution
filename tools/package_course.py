"""Build an isolated, local-only experimental Daytona 2 ROM copy and CRC database."""

import argparse
import hashlib
import json
import re
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from course_scene import compile_scene


ROOT = Path(__file__).resolve().parents[1]


def disassemble_chip(image, offset, stride, chunk, size, swap):
    if size % chunk or stride < chunk or chunk not in (1, 2):
        raise ValueError("Unsupported chip layout")
    result = bytearray(size)
    for lane in range(chunk):
        address = offset + (chunk - lane - 1 if swap else lane)
        last = address + (size // chunk - 1) * stride
        if address < 0 or last >= len(image):
            raise ValueError("Chip extends beyond the assembled region")
        result[lane::chunk] = image[address:last + 1:stride]
    return bytes(result)


def package(source, regions, destination, database_path):
    database = database_path.read_text()
    match = re.search(r'<game\b[^>]*\bname="daytona2"[^>]*>.*?</game>', database, re.DOTALL)
    if match is None:
        raise ValueError("Source database does not contain daytona2")
    game_text = match.group(0)
    game = ET.fromstring(re.sub(r"<!--.*?-->", "", game_text, flags=re.DOTALL))
    replacements, revisions = {}, []
    with zipfile.ZipFile(source) as archive:
        members = {member.CRC: member for member in archive.infolist()}
        for region in game.findall("roms/region"):
            name = region.get("name")
            if name not in regions:
                continue
            image = regions[name]
            for entry in region.findall("file"):
                checksum = int(entry.get("crc"), 0)
                member = members.get(checksum)
                if member is None:
                    raise ValueError(f"Original ROM chip missing: {entry.get('name')}")
                original = archive.read(member)
                replacement = disassemble_chip(image, int(entry.get("offset"), 0), int(region.get("stride")),
                                               int(region.get("chunk")), len(original), region.get("byte_swap") == "true")
                if replacement == original:
                    continue
                replacements[member.filename] = replacement
                new_checksum = zlib.crc32(replacement)
                pattern = r'<file\b[^>]*\bname="' + re.escape(entry.get("name")) + r'"[^>]*/>'
                game_text, changes = re.subn(pattern, lambda found: re.sub(r'\bcrc="[^"]*"',
                                                  f'crc="0x{new_checksum:08x}"', found.group(0)), game_text)
                if changes != 1:
                    raise ValueError("Could not uniquely update the local chip CRC")
                revisions.append({"region": name, "member": member.filename, "original_crc32": checksum,
                                  "new_crc32": new_checksum, "bytes": len(replacement)})
        if not revisions:
            raise ValueError("Package contains no changed chips")
        destination.mkdir(parents=True, exist_ok=False)
        with zipfile.ZipFile(destination / "daytona2.zip", "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as output:
            for member in archive.infolist():
                data = replacements[member.filename] if member.filename in replacements else archive.read(member)
                output.writestr(member.filename, data)
    (destination / "games.xml").write_text(database[:match.start()] + game_text + database[match.end():])
    return revisions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original daytona2.zip, read-only")
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--original-data", type=Path, required=True, help="Verified extracted banked_crom.bin and vrom.bin")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--surface-field", type=Path, help="Native road-surface vertex mapping from course_surface.py")
    args = parser.parse_args()
    design = json.loads(args.design.read_text())
    original_crom = load_crom(args.source, "daytona2")
    crom, _, physics_report = compile_course(original_crom, design)
    original_bank = (args.original_data / "banked_crom.bin").read_bytes()
    original_vrom = (args.original_data / "vrom.bin").read_bytes()
    transform = None
    if args.surface_field:
        from course_surface import load_field
        transform = load_field(args.surface_field, design, original_bank, original_vrom, original_crom, crom)
    bank, vrom, scene_report = compile_scene(original_bank, original_vrom, design, transform)
    minimap_report = None
    arena = scene_report["arena_start"] + scene_report["allocated_bytes"]
    if "minimap" in design:
        from course_minimap import compile_minimap
        bank, vrom, minimap_report = compile_minimap(bank, vrom, design, arena)
        arena += minimap_report["allocated_bytes"]
    props_report = None
    if "world_props" in design:
        from course_props import compile_props
        bank, vrom, props_report = compile_props(original_crom, bank, vrom, design, arena)
        arena += props_report["allocated_bytes"]
    animated_report = None
    if "animated_meshes" in design:
        from course_animated_props import compile_animated_props
        bank, vrom, animated_report = compile_animated_props(original_crom, original_bank, original_vrom, bank, vrom, design)
    landmarks_report = None
    if "landmarks" in design:
        from course_landmarks import compile_landmarks
        bank, vrom, landmarks_report = compile_landmarks(crom, original_bank, bank, vrom, design, arena)
    regions = {"crom": crom, "banked_crom": bank, "vrom": vrom}
    revisions = package(args.source, regions, args.output, ROOT / "vendor/Keisho/data/games.xml")
    report = {"status": "Experimental local ROM copy; not validated as a playable course",
              "source_archive": str(args.source.resolve()), "design": design,
              "physics": physics_report, "scenery": scene_report, "minimap": minimap_report, "changed_chips": revisions,
              "world_props": props_report,
              "animated_meshes": animated_report,
              "landmarks": landmarks_report,
              "region_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in regions.items()},
              "launch_rule": "Run from this directory so only this process uses the modified games.xml",
              "distribution": "Local ROM-derived research only. Do not redistribute."}
    (args.output / "course-build.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    (args.output / "EXPERIMENTAL.txt").write_text(
        "Experimental native course data, NOT validated as playable.\n"
        "The original ROM archive and global games database are unchanged.\n"
        "Use a separate config/NVRAM directory for diagnostic runs.\n"
        "Do not redistribute this ROM-derived local build.\n")
    print(f"Created local experimental package: {args.output.resolve()}")
    print(f"Changed {len(revisions)} chips; original ZIP and installed game database unchanged.")


if __name__ == "__main__":
    main()
