"""Decode every exported native model stream and audit payload/reference/cache budgets."""

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from course_scene import decode_model


def inspect_stream(data, model):
    if len(data) != model["bytes"] or hashlib.sha256(data).hexdigest() != model["sha256"]:
        raise ValueError("Native model stream size/hash mismatch")
    origin = model["origin"]
    if len(origin) != 3 or not all(map(math.isfinite, origin)):
        raise ValueError("Invalid native model origin")
    polygons, end = decode_model(data, 0x100000, origin, base_offset=0x400000, maximum_polygons=len(data) // 28 + 1)
    if end != 0x400000 + len(data) or len(polygons) != model["polygons"]:
        raise ValueError("Native model terminator or polygon count mismatch")
    rendered = 0
    shared = 0
    for polygon in polygons:
        header = polygon["header"]
        shared += (header[0] & 15).bit_count()
        if header[0] & 0x300 != 0x300:
            rendered += (len(polygon["vertices"]) - 2) * 3 * (2 if header[1] & 16 else 1)
    return {"polygons": len(polygons), "shared_vertices": shared, "renderer_vertices": rendered}


def audit(manifest_path):
    manifest = json.loads(manifest_path.read_text())
    directory = Path(manifest["stream_directory"])
    summaries, references, payloads = {}, set(), {}
    for group, models in manifest["models"].items():
        totals = {"models": 0, "bytes": 0, "polygons": 0, "shared_vertices": 0, "renderer_vertices": 0}
        for model in models:
            checksum = model["sha256"]
            if not isinstance(checksum, str) or re.fullmatch("[0-9a-f]{64}", checksum) is None:
                raise ValueError("Invalid native model payload hash")
            data = (directory / f"{checksum}.bin").read_bytes()
            report = inspect_stream(data, model)
            payloads[checksum] = len(data)
            for offset in model["reference_offsets"]:
                if not isinstance(offset, int) or not 0 <= offset < 0x8000000 or offset % 4 or offset in references:
                    raise ValueError("Invalid or conflicting native model reference")
                references.add(offset)
            totals["models"] += 1
            totals["bytes"] += len(data)
            for key, value in report.items():
                totals[key] += value
        if any(totals[key] != manifest["groups"][group][key] for key in ("models", "bytes", "polygons")):
            raise ValueError("Native model group totals disagree")
        summaries[group] = totals
    if (sum(payloads.values()) != manifest["unique_encoded_stream_bytes"] or len(payloads) != manifest["unique_streams"]
            or sum(group["bytes"] for group in summaries.values()) != manifest["encoded_bytes"]):
        raise ValueError("Native model payload totals disagree")
    return {"passed": True, "scope": "Exported native model stream decoding and reference integrity; not in-game rendering",
            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "groups": summaries, "unique_payloads": len(payloads), "unique_payload_bytes": sum(payloads.values()),
            "distinct_native_reference_offsets": len(references),
            "all_models_renderer_vertices": sum(group["renderer_vertices"] for group in summaries.values()),
            "current_renderer_rom_vertex_limit": 1500000,
            "limitations": "Vertex total includes all animation frames/LODs, not a simultaneous visibility claim. The emulator does not yet load these external streams. Integration needs package binding, safe model IDs, bounded lookup, culling updates and renderer cache/buffer capacity changes, followed by actual race captures."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.manifest)
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"Native model stream audit: PASS; {report['unique_payloads']} payloads, {report['all_models_renderer_vertices']:,} potential cached vertices")


if __name__ == "__main__":
    main()
