"""Rebind an existing host course package after verified timing-only design changes."""

import argparse
import hashlib
import json
import struct
import zlib
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from course_model_environment import model_environment
from course_race import PACE_OFFSET
from course_start import ARENA_CROM
from package_course import ROOT, package
from package_course_models import MARKER
from verify_course_animated_props import read_regions


def timing_changes(original_design, design, original, compiled):
    keys = {"rolling_start", "race_pace", "name"}
    if ({key: value for key, value in original_design.items() if key not in keys}
            != {key: value for key, value in design.items() if key not in keys}):
        raise ValueError("Only rolling-start delay, race pace and display name may change")
    if len(original) != 0x800000 or len(compiled) != len(original):
        raise ValueError("Invalid fixed CROM size")
    allowed = set(range(ARENA_CROM + 30, ARENA_CROM + 32))
    for difficulty in range(4):
        allowed.update(range(PACE_OFFSET + difficulty * 8 + 4, PACE_OFFSET + difficulty * 8 + 8))
    changed = [offset for offset, (before, after) in enumerate(zip(original, compiled)) if before != after]
    if not changed or not set(changed).issubset(allowed):
        raise ValueError("Timing-only compilation modified unexpected bytes or changed nothing")
    return changed


def retime(source_package, source_archive, design_path, destination):
    if destination.exists():
        raise ValueError("Output package already exists")
    model_environment({}, source_package)
    report = json.loads((source_package / "course-build.json").read_text())
    if "model_bank" not in report:
        raise ValueError("Source is not a host model bank package")
    if hashlib.sha256(source_archive.read_bytes()).hexdigest() != report["source_archive_sha256"]:
        raise ValueError("Timing revision requires the same original ROM archive")
    design = json.loads(design_path.read_text())
    original = load_crom(source_archive, "daytona2")
    expected, _, _ = compile_course(original, report["design"])
    compiled, _, physics = compile_course(original, design)
    changes = timing_changes(report["design"], design, expected, compiled)
    regions = read_regions(source_package)
    if any(hashlib.sha256(data).hexdigest() != report["region_sha256"][name] for name, data in regions.items()):
        raise ValueError("Reassembled source regions do not match package report")
    if regions["crom"] != expected:
        raise ValueError("Source fixed CROM does not match its compiled design")
    sidecar = bytearray((source_package / "models.bin").read_bytes())
    vrom = bytearray(regions["vrom"])
    checksum = zlib.crc32(compiled)
    struct.pack_into("<I", sidecar, 24, checksum)
    struct.pack_into("<I", vrom, MARKER + 16, checksum)
    struct.pack_into("<I", sidecar, 32, zlib.crc32(vrom))
    regions.update(crom=compiled, vrom=bytes(vrom))
    revisions = package(source_archive, regions, destination, ROOT / "vendor/Keisho/data/games.xml")
    (destination / "models.bin").write_bytes(sidecar)
    report.update(status="Experimental timing revision; new in-game capture required", design=design, physics=physics,
                  source_archive=str(source_archive.resolve()),
                  changed_chips=revisions,
                  region_sha256={name: hashlib.sha256(data).hexdigest() for name, data in regions.items()},
                  timing_revision={"source_package": str(source_package.resolve()),
                                   "source_report_sha256": hashlib.sha256((source_package / "course-build.json").read_bytes()).hexdigest(),
                                   "changed_crom_offsets": changes,
                                   "preserved": "All road/collision/route/spawn/scenery geometry and model payload bytes",
                                   "model_payload_sha256": hashlib.sha256(sidecar[40:]).hexdigest()})
    report["model_bank"].update(sha256=hashlib.sha256(sidecar).hexdigest(),
                                archive_sha256=hashlib.sha256((destination / "daytona2.zip").read_bytes()).hexdigest(),
                                database_sha256=hashlib.sha256((destination / "games.xml").read_bytes()).hexdigest())
    (destination / "course-build.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Created timing-only revision; {len(changes)} fixed CROM bytes changed: {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "original", "design", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    retime(args.package, args.original, args.design, args.output)


if __name__ == "__main__":
    main()
