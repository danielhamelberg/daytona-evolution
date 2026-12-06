"""Add authored native Switchyard portals to a proven host-model race package."""

import argparse
import hashlib
import json
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from course_model_bank_format import read_bank, write_bank
from course_model_environment import model_environment
from course_scene import BANK_SHA256
from course_switchyard_identity import apply_identity
from package_course import ROOT, package
from verify_course_animated_props import read_regions


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def decorate(base, original, source, design_path, destination):
    if destination.exists():
        raise ValueError("Output package already exists")
    model_environment({}, base)
    report = json.loads((base / "course-build.json").read_text())
    design = json.loads(design_path.read_text())
    if "landmarks" in report["design"] or "model_bank" not in report:
        raise ValueError("Decoration requires a base host bank without existing landmarks")
    if ({key: value for key, value in design.items() if key not in ("name", "landmarks")}
            != {key: value for key, value in report["design"].items() if key != "name"}):
        raise ValueError("Identity pass must not change course physics or other design fields")
    if digest(original) != report["source_archive_sha256"]:
        raise ValueError("Identity pass requires the same original ROM archive")
    regions = read_regions(base)
    if {name: hashlib.sha256(data).hexdigest() for name, data in regions.items()} != report["region_sha256"]:
        raise ValueError("Base ROM regions differ from build")
    compiled, _, _ = compile_course(load_crom(original, "daytona2"), design)
    if compiled != regions["crom"]:
        raise ValueError("Identity pass changed native physics/code")
    original_bank = (source / "banked_crom.bin").read_bytes()
    if hashlib.sha256(original_bank).hexdigest() != BANK_SHA256:
        raise ValueError("Identity pass requires verified original source nodes")
    entries = read_bank((base / "models.bin").read_bytes(), regions)
    bank, entries, identity = apply_identity(regions["crom"], original_bank, regions["banked_crom"], entries, design)
    regions["banked_crom"] = bank
    sidecar, regions["vrom"] = write_bank(entries, regions)
    revisions = package(original, regions, destination, ROOT / "vendor/Keisho/data/games.xml")
    (destination / "models.bin").write_bytes(sidecar)
    report.update(status="Experimental authored native portals; matched in-game validation required", design=design,
                  landmarks=identity, changed_chips=revisions,
                  region_sha256={name: hashlib.sha256(data).hexdigest() for name, data in regions.items()},
                  identity_revision={"base_package": str(base.resolve()), "base_report_sha256": digest(base / "course-build.json"),
                                     "base_model_bank_sha256": digest(base / "models.bin"),
                                     "design_sha256": digest(design_path),
                                     "preserved": "Fixed CROM and all original model geometry except required terminal bits; only authored portal tails and culling bounds added"})
    report["model_bank"].update(sha256=digest(destination / "models.bin"), archive_sha256=digest(destination / "daytona2.zip"),
                                database_sha256=digest(destination / "games.xml"), bytes=len(sidecar),
                                renderer_vertices=sum(entry["renderer_vertices"] for entry in entries))
    (destination / "course-build.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Created native portal package: {destination}; added {sum(record['polygons'] for record in identity['records'])} faces")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "original", "source", "design", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    decorate(args.package, args.original, args.source, args.design, args.output)


if __name__ == "__main__":
    main()
