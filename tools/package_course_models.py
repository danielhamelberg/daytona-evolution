"""Package complete native course streams in an opt-in, ROM-bound host model bank."""

import argparse
import hashlib
import json
import math
import re
import struct
import zlib
from pathlib import Path

from course_compile import compile_course, transform_point
from course_inspect import load_crom
from course_layout import TYPE, displacement_bound
from course_local_props import compile_local_props
from course_minimap import PARTS, ROOT_OFFSET
from course_props import NODE_BLOCK, ROOT_COUNT, ROOT_TABLE, world_roots
from course_scene import BANK_SHA256, VROM_SHA256, decode_model, inspect_scene, radius_decode, radius_encode
from course_surface import load_field
from package_course import ROOT, package
from verify_course_model_streams import inspect_stream


MAGIC = b"D2MBANK1"
MARKER = 0x1420000
PLACEHOLDER = struct.pack("<19I", 0x300, 4, 0, 0, 0, 0, 0x800000, *([0] * 12))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def place_nodes(crom, bank, vrom, design):
    output = bytearray(bank)
    claimed, expected = set(), {}
    bound = displacement_bound(design["warp"])

    def expand(offset, amount, both=False):
        if offset in claimed:
            raise ValueError("Overlapping course node groups")
        claimed.add(offset)
        for half in range(2 if both else 1):
            position = offset + 36 + half * 2
            original = struct.unpack_from("<H", bank, position)[0]
            struct.pack_into("<H", output, position, radius_encode(radius_decode(original) + amount))

    def record(group, models):
        entries = expected.setdefault(group, [])
        for address, instance in sorted(models.items()):
            entries.append({"original_model": address, "origin": list(instance["world"]),
                            "reference_offsets": [entry["offset"] for entry in instance["references"]]})

    nodes, _ = inspect_scene(bank)
    for node in nodes.values():
        if node["words"][0] & 16:
            parent = transform_point(node["parent"], design["warp"])
            world = transform_point(node["world"], design["warp"])
            struct.pack_into("<3f", output, node["offset"] + 16, *[end - start for start, end in zip(parent, world)])
        expand(node["offset"], 2 * bound, both=True)
    _, models = inspect_scene(output)
    record("static", models)

    root = struct.unpack_from("<3f", bank, ROOT_OFFSET + 16)
    expected["minimap"] = []
    for offset in (ROOT_OFFSET, *(offset for offset, _ in PARTS)):
        expand(offset, bound, both=True)
    for offset, address in PARTS:
        origin = [parent + child for parent, child in zip(root, struct.unpack_from("<3f", bank, offset + 16))]
        expected["minimap"].append({"original_model": address, "origin": origin, "reference_offsets": [offset + 28]})

    nodes, models = inspect_scene(bank, [entry["root"] for entry in world_roots(crom, bank)], NODE_BLOCK)
    for node in nodes.values():
        expand(node["offset"], bound)
    record("world_props", models)

    _, placements = compile_local_props(crom, crom, design)
    roots = struct.unpack_from(f"<{ROOT_COUNT}I", bank, ROOT_TABLE)
    objects = []
    for placement in placements["records"]:
        if placement["function"] != 0x54AC8:
            continue
        table = struct.unpack_from(">I", crom, 0x600000 + placement["record_ram"] + 24)[0] + 0x600000
        if struct.unpack_from(">H", crom, table - 2)[0] != 16:
            raise ValueError("Unexpected waterfall frame count")
        frames = struct.unpack_from(">16H", crom, table)
        if any(frame & 0xC000 != 0x4000 or frame & 0x3FFF >= ROOT_COUNT for frame in frames):
            raise ValueError("Unsupported animated frame root")
        nodes, models = inspect_scene(bank, [roots[frame & 0x3FFF] for frame in frames], NODE_BLOCK)
        maximum_radius = 0
        for address, instance in models.items():
            polygons, _ = decode_model(vrom, address, instance["world"])
            maximum_radius = max(maximum_radius, max(math.hypot(vertex["position"][0], vertex["position"][2])
                                                     for polygon in polygons for vertex in polygon["vertices"]))
        yaw_delta = (placement["yaw"] - placement["original_yaw"]) * math.tau / 65536
        expansion = (bound + math.dist(placement["position"], placement["original_position"])
                     + 2 * abs(math.sin(yaw_delta / 2)) * maximum_radius)
        for node in nodes.values():
            expand(node["offset"], expansion)
        record("animated", models)
        objects.append({"record_ram": placement["record_ram"], "culling_expansion": expansion})
    if len(objects) != 5:
        raise ValueError("Expected five animated waterfall placements")
    return output, expected, {"nodes": len(claimed), "animated_objects": objects}


def encode_bank(crom, bank, vrom, models, payloads, counts):
    count = len(models)
    if not 1 <= count <= 4096 or len(payloads) != count or len(counts) != count:
        raise ValueError("Invalid model bank count")
    if len(crom) != 0x800000 or len(bank) < 0x4000000 or len(vrom) != 0x4000000:
        raise ValueError("Invalid model bank ROM sizes")
    end = MARKER + 64 + count * len(PLACEHOLDER)
    if vrom[MARKER:end] != b"\xff" * (end - MARKER):
        raise ValueError("Model ID arena is not blank")
    output_bank, output_vrom = bytearray(bank), bytearray(vrom)
    table, streams, seen = bytearray(), bytearray(), set()
    vertices = 0
    for index, (model, payload, rendered) in enumerate(zip(models, payloads, counts)):
        if not payload or len(payload) % 4 or len(payload) > 0x800000:
            raise ValueError("Invalid model payload size")
        address = (MARKER + 64 + index * len(PLACEHOLDER)) // 4
        for offset in model["reference_offsets"]:
            if not isinstance(offset, int) or offset % 4 or not 0 <= offset <= len(bank) - 4 or offset in seen:
                raise ValueError("Invalid or conflicting model reference")
            seen.add(offset)
            original = struct.unpack_from("<I", bank, offset)[0]
            if original & 0xFFFFFF != model["original_model"]:
                raise ValueError("Model reference does not match original graph")
            struct.pack_into("<I", output_bank, offset, (original & 0xFF000000) | address)
        if not model["reference_offsets"]:
            raise ValueError("Unreferenced course model")
        table.extend(struct.pack("<6I", address, count * 24 + len(streams), len(payload),
                                 zlib.crc32(payload), model["polygons"], rendered))
        streams.extend(payload)
        vertices += rendered
        output_vrom[address * 4:address * 4 + len(PLACEHOLDER)] = PLACEHOLDER
    body = table + streams
    if vertices > 5000000 or len(body) + 40 > 0x8000000:
        raise ValueError("Course model bank exceeds runtime budgets")
    body_crc, crom_crc = zlib.crc32(body), zlib.crc32(crom)
    output_vrom[MARKER:MARKER + 64] = struct.pack("<8s3I44x", MAGIC, body_crc, count, crom_crc)
    header = struct.pack("<8s8I", MAGIC, 1, count, len(body), body_crc, crom_crc,
                         zlib.crc32(output_bank[:0x4000000]), zlib.crc32(output_vrom), vertices)
    return bytes(output_bank), bytes(output_vrom), header + body


def build(source, original_data, design_path, field_path, manifest_path, destination):
    if destination.exists():
        raise ValueError("Output package already exists")
    design = json.loads(design_path.read_text())
    manifest = json.loads(manifest_path.read_text())
    policies = {"minimap": "native-road-warp-v1", "world_props": "native-world-props-v1",
                "animated_meshes": "native-local-mesh-warp-v1"}
    if design["warp"].get("type") != TYPE or any(design.get(key) != {"type": value} for key, value in policies.items()):
        raise ValueError("Host model packaging requires the complete composed-layout render design")
    if "landmarks" in design:
        raise ValueError("Host bank landmark compilation is not implemented")
    original_crom = load_crom(source, "daytona2")
    crom, _, physics = compile_course(original_crom, design)
    bank, vrom = [(original_data / f"{name}.bin").read_bytes() for name in ("banked_crom", "vrom")]
    bindings = {"design_sha256": sha256(design_path.read_bytes()), "surface_field_sha256": sha256(field_path.read_bytes()),
                "source_bank_sha256": sha256(bank), "source_vrom_sha256": sha256(vrom), "compiled_crom_sha256": sha256(crom)}
    if bindings["source_bank_sha256"] != BANK_SHA256 or bindings["source_vrom_sha256"] != VROM_SHA256:
        raise ValueError("Host bank requires verified original source regions")
    if any(manifest.get(key) != value for key, value in bindings.items()):
        raise ValueError("Exported streams do not match design, field or ROMs")
    load_field(field_path, design, bank, vrom, original_crom, crom)
    placed, expected, scenery = place_nodes(original_crom, bank, vrom, design)
    if set(expected) != set(manifest["models"]):
        raise ValueError("Incomplete native model groups")
    models, payloads, counts = [], [], []
    for group, entries in expected.items():
        exported = manifest["models"][group]
        if len(entries) != len(exported):
            raise ValueError("Incomplete native model group")
        for entry, model in zip(entries, exported):
            if any(model.get(key) != value for key, value in entry.items()):
                raise ValueError("Exported model origin/reference graph disagrees with placed native graph")
            checksum = model["sha256"]
            if not isinstance(checksum, str) or re.fullmatch("[0-9a-f]{64}", checksum) is None:
                raise ValueError("Invalid model payload hash")
            payload = (Path(manifest["stream_directory"]) / f"{checksum}.bin").read_bytes()
            inspection = inspect_stream(payload, model)
            models.append(model)
            payloads.append(payload)
            counts.append(inspection["renderer_vertices"])
        print(f"Validated {group}: {len(entries)} native streams", flush=True)
    bank, vrom, sidecar = encode_bank(crom, placed, vrom, models, payloads, counts)
    regions = {"crom": crom, "banked_crom": bank, "vrom": vrom}
    revisions = package(source, regions, destination, ROOT / "vendor/Keisho/data/games.xml")
    (destination / "models.bin").write_bytes(sidecar)
    report = {"status": "Experimental host model bank; in-game playability NOT validated", "design": design,
              "source_archive": str(source.resolve()), "source_archive_sha256": sha256(source.read_bytes()),
              "physics": physics, "scenery": scenery, "changed_chips": revisions,
              "region_sha256": {name: sha256(data) for name, data in regions.items()},
              "stream_manifest_sha256": sha256(manifest_path.read_bytes()),
              "model_bank": {"format": "D2MBANK1", "file": "models.bin", "sha256": sha256(sidecar),
                             "archive_sha256": sha256((destination / "daytona2.zip").read_bytes()),
                             "database_sha256": sha256((destination / "games.xml").read_bytes()),
                             "models": len(models), "renderer_vertices": sum(counts), "bytes": len(sidecar)},
              "distribution": "Local ROM-derived research only. Do not redistribute.",
              "limitations": "Requires modified Keisho and opt-in loader. Not original-hardware compatible. Driving, AI, lap completion, visual alignment and performance remain unverified."}
    (destination / "course-build.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Created guarded experimental package: {destination.resolve()}", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    for name in ("original-data", "design", "field", "manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.source, args.original_data, args.design, args.field, args.manifest, args.output)


if __name__ == "__main__":
    main()
