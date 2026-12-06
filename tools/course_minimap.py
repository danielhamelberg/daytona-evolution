"""Rebuild the native beginner HUD map in the same world coordinates as the authored road."""

import hashlib
import math
import struct

from course_scene import MODEL_ARENA_END, MODEL_ARENA_START, decode_model, encode_model, radius_decode, radius_encode
from course_layout import displacement_bound


ROOT_OFFSET = 0x4A1548
NODES_END = 0x4A15E8
MODEL_START = 0xBA0DC1 * 4
MODEL_END = 0x2E84884
NODES_SHA256 = "4b3aac842dc824d8142711faa1ab95470881bc0a26bf15e2b75c124af2f3ce0e"
MODELS_SHA256 = "6a70bde3c6cf0c8394095df6a4298ac695dcffe667137cb7c4ac9f63c83adb64"
PARTS = ((0x4A1570, 0xBA0DC1), (0x4A1598, 0xBA0EAF), (0x4A15C0, 0xBA10C0))


def compile_minimap(bank, vrom, design, arena_start):
    if design.get("game") != "daytona2" or design.get("course") != 1:
        raise ValueError("Only the verified BOTE beginner minimap is supported")
    if design.get("minimap") != {"type": "native-road-warp-v1"}:
        raise ValueError("Unsupported minimap policy")
    if (hashlib.sha256(bank[ROOT_OFFSET:NODES_END]).hexdigest() != NODES_SHA256
            or hashlib.sha256(vrom[MODEL_START:MODEL_END]).hexdigest() != MODELS_SHA256):
        raise ValueError("Minimap source does not match the verified original native meshes")
    if (isinstance(arena_start, bool) or not isinstance(arena_start, int) or arena_start % 4
            or not MODEL_ARENA_START <= arena_start < MODEL_ARENA_END <= len(vrom)):
        raise ValueError("Invalid minimap allocation arena")
    root = struct.unpack_from("<3f", bank, ROOT_OFFSET + 16)
    output_bank, output_vrom = bytearray(bank), bytearray(vrom)
    expansion = displacement_bound(design["warp"])
    if not math.isfinite(expansion):
        raise ValueError("Minimap deformation must be finite")
    for node_offset in (ROOT_OFFSET, *(offset for offset, _ in PARTS)):
        radii = struct.unpack_from("<2H", bank, node_offset + 36)
        struct.pack_into("<2H", output_bank, node_offset + 36,
                         *(radius_encode(radius_decode(radius) + expansion) for radius in radii))
    cursor, mapping = arena_start, []
    for node_offset, address in PARTS:
        translation = struct.unpack_from("<3f", bank, node_offset + 16)
        origin = tuple(parent + child for parent, child in zip(root, translation))
        polygons, original_end = decode_model(vrom, address, origin)
        if any(vertex["position"][1] != 0 for polygon in polygons for vertex in polygon["vertices"]):
            raise ValueError("Native minimap is not planar")
        encoded, count = encode_model(polygons, origin, design["warp"])
        end = cursor + len(encoded)
        if end > MODEL_ARENA_END or vrom[cursor:end] != b"\xff" * len(encoded):
            raise ValueError("Minimap allocation exceeds the available blank arena")
        output_vrom[cursor:end] = encoded
        struct.pack_into("<I", output_bank, node_offset + 28, 0x1000000 | cursor // 4)
        mapping.append({"original_model": address, "original_end": original_end, "model": cursor // 4,
                        "node_file_offset": node_offset, "world_origin": origin,
                        "original_polygons": len(polygons), "polygons": count, "bytes": len(encoded)})
        cursor = end
    return bytes(output_bank), bytes(output_vrom), {
        "type": "native-road-warp-v1", "native_root_index": 1287,
        "arena_start": arena_start, "allocated_bytes": cursor - arena_start, "models": mapping,
        "culling_radius_expansion": expansion,
        "scope": "Native beginner map meshes only; marker code, matrices, other maps and original meshes unchanged",
        "limitations": "Retains original map simplification; not a per-pixel collision overlay"}
