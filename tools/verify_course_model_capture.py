"""Bind captured rendering to complete exported model payloads and actual packaged native regions."""

import argparse
import csv
import hashlib
import json
import struct
import zlib
from pathlib import Path

from course_compile import compile_course
from course_inspect import load_crom
from course_model_environment import model_environment
from package_course_models import MAGIC, MARKER, PLACEHOLDER
from verify_course_animated_props import read_regions


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def audit(package, capture, manifest_path, source):
    model_environment({}, package)
    build = json.loads((package / "course-build.json").read_text())
    manifest = json.loads(manifest_path.read_text())
    recorded = json.loads((capture / "capture.json").read_text())
    if build["stream_manifest_sha256"] != digest(manifest_path):
        raise ValueError("Package does not bind this exported model manifest")
    for key, path in (("custom_rom_sha256", package / "daytona2.zip"),
                      ("custom_database_sha256", package / "games.xml"),
                      ("model_bank_sha256", package / "models.bin")):
        if recorded.get(key) != digest(path):
            raise ValueError(f"Capture/package binding mismatch: {key}")
    if not all(recorded[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged")):
        raise ValueError("Capture did not preserve original files")
    run = next(run for run in recorded["runs"] if run["mode"] == "custom")
    if run["exit_code"] or not run["screenshots"] or not recorded["scene_trace"]:
        raise ValueError("Incomplete capture or missing model trace")
    for name, checksum in run["screenshots"].items():
        if digest(capture / "custom" / name) != checksum:
            raise ValueError("Screenshot differs from capture hash")
    regions = read_regions(package)
    if {name: hashlib.sha256(data).hexdigest() for name, data in regions.items()} != build["region_sha256"]:
        raise ValueError("Packaged regions do not match build hashes")
    compiled, _, _ = compile_course(load_crom(source / "crom.bin", "daytona2"), build["design"])
    if regions["crom"] != compiled:
        raise ValueError("Actual fixed CROM disagrees with editable course design")
    data = (package / "models.bin").read_bytes()
    magic, version, count, size, checksum, crom_crc, bank_crc, vrom_crc, vertices = struct.unpack_from("<8s8I", data)
    body = memoryview(data)[40:]
    models = [(group, model) for group, entries in manifest["models"].items() for model in entries]
    if magic != MAGIC or version != 1 or count != len(models) or size != len(body) or checksum != zlib.crc32(body):
        raise ValueError("Model bank header/body mismatch")
    if (crom_crc != zlib.crc32(compiled) or bank_crc != zlib.crc32(regions["banked_crom"][:0x4000000])
            or vrom_crc != zlib.crc32(regions["vrom"])):
        raise ValueError("Model bank ROM checksum binding mismatch")
    if regions["vrom"][MARKER:MARKER + 64] != struct.pack("<8s3I44x", MAGIC, checksum, count, crom_crc):
        raise ValueError("Model bank marker binding mismatch")
    groups, references, addresses = {}, set(), {}
    offset, total_vertices = count * 24, 0
    for index, (group, model) in enumerate(models):
        address, payload_offset, length, payload_crc, polygons, rendered = struct.unpack_from("<6I", body, index * 24)
        payload = body[payload_offset:payload_offset + length]
        if (address != (MARKER + 64 + index * 76) // 4 or payload_offset != offset or length != model["bytes"]
                or polygons != model["polygons"] or zlib.crc32(payload) != payload_crc
                or hashlib.sha256(payload).hexdigest() != model["sha256"]):
            raise ValueError("Model stream differs from complete exported payload")
        if regions["vrom"][address * 4:address * 4 + 76] != PLACEHOLDER:
            raise ValueError("Native reserved model placeholder differs")
        for reference in model["reference_offsets"]:
            if reference in references or struct.unpack_from("<I", regions["banked_crom"], reference)[0] & 0xFFFFFF != address:
                raise ValueError("Native model reference not installed correctly")
            references.add(reference)
        addresses[address] = group
        groups.setdefault(group, {"packaged_models": 0, "traced_unique_models": 0})["packaged_models"] += 1
        offset += length
        total_vertices += rendered
    if offset != len(body) or total_vertices != vertices:
        raise ValueError("Model bank totals disagree")
    with (capture / "custom/scene.csv").open() as stream:
        observed = {int(row["model"]) for row in csv.DictReader(stream)}
    for address in observed.intersection(addresses):
        groups[addresses[address]]["traced_unique_models"] += 1
    if not groups["static"]["traced_unique_models"] or not groups["minimap"]["traced_unique_models"]:
        raise ValueError("Captured scene did not submit the custom road and minimap models")
    return {"passed": True, "scope": "Exact exported payloads, native references, compiled course and captured model submissions",
            "capture": str(capture.resolve()), "package": str(package.resolve()), "groups": groups,
            "models": count, "native_reference_offsets": len(references), "renderer_vertices": vertices,
            "capture_manifest_sha256": digest(capture / "capture.json"), "binary_sha256": recorded["binary_sha256"],
            "model_bank_sha256": digest(package / "models.bin"), "screenshots_verified": len(run["screenshots"]),
            "limitations": "Model submissions are one frame, not full visibility/occlusion proof. Does not prove pixel-level collision alignment, continuous performance, AI, lap completion or human controls."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package", "capture", "manifest", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.package, args.capture, args.manifest, args.source)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"Host model capture: PASS; {report['models']} complete payloads, {report['native_reference_offsets']} native references")


if __name__ == "__main__":
    main()
