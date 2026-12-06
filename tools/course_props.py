"""Warp verified world-space, script-submitted beginner scenery without editing animation or race scripts."""

import hashlib
import struct

from course_inspect import SETS
from course_layout import TYPE as COMPOSED_LAYOUT, displacement_bound
from course_scene import MODEL_ARENA_END, MODEL_ARENA_START, decode_model, encode_model, inspect_scene, radius_decode, radius_encode


CROM_SHA256 = SETS["daytona2"]["sha256"]
ROOT_TABLE, ROOT_COUNT = 0x4E8C00, 483
NODE_BLOCK = (0xB7D5E, 0xC253A, 0x4E9DA8)
BANK_START, BANK_END = 0x4E8BF8, 0x4E9DA8 + 0xA7DC * 4
BANK_SHA256 = "49fbb8c73b0b8696c3b2efba178bbeecb52a1f82f94b9dc766134b72c29686da"
VROM_START, VROM_END = 0x3738260, 0x3951AB4
VROM_SHA256 = "c615a5094cfc322f6d658ed4ab4f5adedcfae7ddd1e32a20da0f6bdb5d6db46a"
DRAW_LISTS = (0x6C1D84, 0x6C1E10, 0x6C1DE0)


def world_roots(crom, bank):
    roots = struct.unpack_from("<" + "I" * ROOT_COUNT, bank, ROOT_TABLE)
    selected = []
    for pointer in DRAW_LISTS:
        for index in range(128):
            node, visibility = struct.unpack_from(">2H", crom, pointer + index * 4)
            if node == 65535:
                break
            if node & 0xC000 != 0x4000 or (node & 0x3FFF) >= ROOT_COUNT:
                raise ValueError("World-prop list references an unsupported node")
            selected.append({"node": node, "root": roots[node & 0x3FFF] & 0xFFFFFF, "visibility": visibility})
        else:
            raise ValueError("Unterminated world-prop draw list")
    return selected


def compile_props(crom, bank, vrom, design, arena_start):
    if (design.get("game") != "daytona2" or design.get("course") != 1
            or design.get("world_props") != {"type": "native-world-props-v1"}):
        raise ValueError("Unsupported world-prop design")
    if (hashlib.sha256(crom).hexdigest() != CROM_SHA256
            or hashlib.sha256(bank[BANK_START:BANK_END]).hexdigest() != BANK_SHA256
            or hashlib.sha256(vrom[VROM_START:VROM_END]).hexdigest() != VROM_SHA256):
        raise ValueError("World props do not match the verified BOTE sources")
    if (isinstance(arena_start, bool) or not isinstance(arena_start, int) or arena_start % 4
            or not MODEL_ARENA_START <= arena_start < MODEL_ARENA_END <= len(vrom)):
        raise ValueError("Invalid world-prop allocation arena")
    selected = world_roots(crom, bank)
    nodes, models = inspect_scene(bank, [entry["root"] for entry in selected], NODE_BLOCK)
    output_bank, output_vrom = bytearray(bank), bytearray(vrom)
    warp = design["warp"]
    cursor, mapping = arena_start, []
    for address, instance in sorted(models.items()):
        polygons, original_end = decode_model(vrom, address, instance["world"])
        positions_z = [vertex["position"][2] for polygon in polygons for vertex in polygon["vertices"]]
        if (warp.get("type") != COMPOSED_LAYOUT
                and (max(positions_z) <= warp["start_z"] or min(positions_z) >= warp["end_z"] or warp["amplitude"] == 0)):
            continue
        encoded, count = encode_model(polygons, instance["world"], warp)
        end = cursor + len(encoded)
        if end > MODEL_ARENA_END or vrom[cursor:end] != b"\xff" * len(encoded):
            raise ValueError("World props exceed the available blank VROM arena")
        output_vrom[cursor:end] = encoded
        for entry in instance["references"]:
            reference = (entry["reference"] & 0xFF000000) | (cursor // 4)
            struct.pack_into("<I", output_bank, entry["offset"], reference)
        mapping.append({"original_model": address, "original_end": original_end, "model": cursor // 4,
                        "world_origin": instance["world"], "references": instance["references"],
                        "original_polygons": len(polygons), "polygons": count, "bytes": len(encoded)})
        cursor = end
    if mapping:
        for node in nodes.values():
            radius = struct.unpack_from("<H", bank, node["offset"] + 36)[0]
            struct.pack_into("<H", output_bank, node["offset"] + 36,
                             radius_encode(radius_decode(radius) + displacement_bound(warp)))
    return bytes(output_bank), bytes(output_vrom), {
        "type": "native-world-props-v1", "roots": selected, "nodes": len(nodes),
        "models_considered": len(models), "models": mapping, "arena_start": arena_start,
        "allocated_bytes": cursor - arena_start, "arena_remaining_bytes": MODEL_ARENA_END - cursor,
        "scope": "Three verified world-space draw lists; node translations, LOD blend radii and selection flags preserved",
        "limitations": "Does not yet transform locally placed animated objects, moving actors or scripted wreck spawn coordinates"}
