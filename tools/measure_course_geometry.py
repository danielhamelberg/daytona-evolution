"""Measure complete encoded course geometry without allocating models or writing a ROM."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

from course_animated_props import encode_animated_model
from course_compile import compile_course, transform_point
from course_inspect import load_crom
from course_local_props import compile_local_props
from course_minimap import PARTS, ROOT_OFFSET
from course_props import NODE_BLOCK, ROOT_COUNT, ROOT_TABLE, world_roots
from course_scene import BANK_SHA256, VROM_SHA256, decode_model, encode_model, inspect_scene
from course_surface import load_field


def measure(source, design_path, field_path, stream_directory=None):
    design = json.loads(design_path.read_text())
    crom = load_crom(source / "crom.bin", "daytona2")
    bank, vrom = [(source / f"{name}.bin").read_bytes() for name in ("banked_crom", "vrom")]
    if hashlib.sha256(bank).hexdigest() != BANK_SHA256 or hashlib.sha256(vrom).hexdigest() != VROM_SHA256:
        raise ValueError("Geometry measurement requires verified original source regions")
    compiled, _, _ = compile_course(crom, design)
    transform = load_field(field_path, design, bank, vrom, crom, compiled)
    if stream_directory is not None:
        stream_directory.mkdir(parents=True, exist_ok=False)
    groups, streams = {}, {}

    def record(group, address, encoded, count, origin, references):
        checksum = hashlib.sha256(encoded).hexdigest()
        if stream_directory is not None and checksum not in streams:
            with (stream_directory / f"{checksum}.bin").open("xb") as stream:
                stream.write(encoded)
        streams[checksum] = len(encoded)
        groups.setdefault(group, []).append({"original_model": address, "bytes": len(encoded),
                                             "polygons": count, "sha256": checksum, "origin": origin,
                                             "reference_offsets": references})

    nodes, models = inspect_scene(bank)
    placed = bytearray(bank)
    for node in nodes.values():
        if node["words"][0] & 16:
            parent = transform_point(node["parent"], design["warp"])
            world = transform_point(node["world"], design["warp"])
            struct.pack_into("<3f", placed, node["offset"] + 16, *[end - start for start, end in zip(parent, world)])
    _, placed_models = inspect_scene(placed)
    for address, instance in sorted(models.items()):
        polygons, _ = decode_model(vrom, address, instance["world"])
        encoded, count = encode_model(polygons, placed_models[address]["world"], design["warp"], transform)
        record("static", address, encoded, count, placed_models[address]["world"],
               [reference["offset"] for reference in instance["references"]])
    print(f"Static models: {sum(item['bytes'] for item in groups['static']):,} bytes", flush=True)
    if "minimap" in design:
        root = struct.unpack_from("<3f", bank, ROOT_OFFSET + 16)
        for offset, address in PARTS:
            origin = [parent + child for parent, child in zip(root, struct.unpack_from("<3f", bank, offset + 16))]
            polygons, _ = decode_model(vrom, address, origin)
            encoded, count = encode_model(polygons, origin, design["warp"])
            record("minimap", address, encoded, count, origin, [offset + 28])
    if "world_props" in design:
        selected = world_roots(crom, bank)
        _, props = inspect_scene(bank, [entry["root"] for entry in selected], NODE_BLOCK)
        for address, instance in sorted(props.items()):
            polygons, _ = decode_model(vrom, address, instance["world"])
            encoded, count = encode_model(polygons, instance["world"], design["warp"])
            record("world_props", address, encoded, count, instance["world"],
                   [reference["offset"] for reference in instance["references"]])
        print(f"World props: {sum(item['bytes'] for item in groups['world_props']):,} bytes", flush=True)
    if "animated_meshes" in design:
        _, placements = compile_local_props(crom, crom, design)
        roots = struct.unpack_from(f"<{ROOT_COUNT}I", bank, ROOT_TABLE)
        for placement in placements["records"]:
            if placement["function"] != 0x54AC8:
                continue
            table = struct.unpack_from(">I", crom, 0x600000 + placement["record_ram"] + 24)[0] + 0x600000
            frames = struct.unpack_from(">16H", crom, table)
            _, animated = inspect_scene(bank, [roots[frame & 0x3FFF] for frame in frames], NODE_BLOCK)
            for address, instance in sorted(animated.items()):
                polygons, _ = decode_model(vrom, address, instance["world"])
                encoded, count = encode_animated_model(polygons, instance["world"], placement, design["warp"])
                record("animated", address, encoded, count, instance["world"],
                       [reference["offset"] for reference in instance["references"]])
            print(f"Animated object {placement['record_ram']:#x} measured", flush=True)
    summary = {group: {"models": len(items), "polygons": sum(item["polygons"] for item in items),
                       "bytes": sum(item["bytes"] for item in items)} for group, items in groups.items()}
    return {"scope": "Complete encoded stream sizes, not an allocated ROM or a rendering/playability proof",
            "design_sha256": hashlib.sha256(design_path.read_bytes()).hexdigest(),
            "surface_field_sha256": hashlib.sha256(field_path.read_bytes()).hexdigest(),
            "source_bank_sha256": BANK_SHA256, "source_vrom_sha256": VROM_SHA256,
            "compiled_crom_sha256": hashlib.sha256(compiled).hexdigest(),
            "stream_directory": str(stream_directory.resolve()) if stream_directory else None,
            "groups": summary, "models": groups,
            "encoded_bytes": sum(value["bytes"] for value in summary.values()),
            "unique_encoded_stream_bytes": sum(streams.values()),
            "unique_streams": len(streams),
            "limitations": "Content deduplication is measured, not implemented. Reusing model addresses across different transforms needs separate graph/renderer validation. No geometry is omitted to meet an allocation budget."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "design", "field", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--streams", type=Path, help="Export unique native model streams to a new directory; does not install them")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    report = measure(args.source, args.design, args.field, args.streams)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"All encoded geometry: {report['encoded_bytes']:,} bytes; unique streams: {report['unique_encoded_stream_bytes']:,} bytes")


if __name__ == "__main__":
    main()
