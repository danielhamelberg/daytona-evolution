"""Rebuild local animated waterfall meshes through the course's world-coordinate deformation."""

import hashlib
import math
import struct

from course_compile import transform_normal, transform_point
from course_layout import displacement_bound
from course_local_props import compile_local_props
from course_props import NODE_BLOCK, ROOT_COUNT, ROOT_TABLE
from course_scene import BANK_SHA256, VROM_SHA256, decode_model, encode_model, inspect_scene, radius_decode, radius_encode


ARENAS = ((0x1847000, 0x1880000), (0x1948000, 0x1980000), (0x1F08000, 0x2000000),
          (0x228D000, 0x2400000), (0x3D81000, 0x4000000))


def rotate(vector, yaw):
    angle = yaw * math.tau / 65536
    sine, cosine = math.sin(angle), math.cos(angle)
    return [cosine * vector[0] + sine * vector[2], vector[1], -sine * vector[0] + cosine * vector[2]]


def to_world(position, anchor, yaw):
    return [value + offset for value, offset in zip(rotate(position, yaw), anchor)]


def from_world(position, anchor, yaw):
    return rotate([value - offset for value, offset in zip(position, anchor)], -yaw)


def encode_animated_model(polygons, origin, record, warp):
    world_polygons = []
    for polygon in polygons:
        vertices = [dict(vertex, position=to_world(vertex["position"], record["original_position"], record["original_yaw"]))
                    for vertex in polygon["vertices"]]
        world_polygons.append(dict(polygon, vertices=vertices))

    def position_transform(position):
        return from_world(transform_point(position, warp), record["position"], record["yaw"])

    def normal_transform(normal, position):
        world = rotate(normal, record["original_yaw"])
        local = rotate(transform_normal(world, position, warp), -record["yaw"])
        length = math.sqrt(sum(value * value for value in local))
        return [value / length for value in local]

    return encode_model(world_polygons, origin, warp, position_transform, normal_transform)


def compile_animated_props(crom, original_bank, original_vrom, bank, vrom, design):
    if design.get("animated_meshes") != {"type": "native-local-mesh-warp-v1"}:
        raise ValueError("Unsupported animated-mesh policy")
    _, placement = compile_local_props(crom, crom, design)
    if (hashlib.sha256(original_bank).hexdigest() != BANK_SHA256
            or hashlib.sha256(original_vrom).hexdigest() != VROM_SHA256):
        raise ValueError("Animated meshes require verified original BOTE regions")
    if len(bank) != len(original_bank) or len(vrom) != len(original_vrom):
        raise ValueError("Animated-mesh region sizes changed")
    for start, end in ARENAS:
        if not 0x400000 <= start < end <= len(vrom) or vrom[start:end] != b"\xff" * (end - start):
            raise ValueError("Animated-mesh allocation arena is not blank or out of range")
    output_bank, output_vrom = bytearray(bank), bytearray(vrom)
    arena_index, cursor, seen_models, seen_nodes, objects = 0, ARENAS[0][0], set(), set(), []
    allocations = [{"start": start, "end": end, "used_bytes": 0} for start, end in ARENAS]
    for record in placement["records"]:
        if record["function"] != 0x54AC8:
            continue
        table = struct.unpack_from(">I", crom, record["record_ram"] + 0x600000 + 24)[0] + 0x600000
        if struct.unpack_from(">H", crom, table - 2)[0] != 16:
            raise ValueError("Unexpected waterfall frame count")
        frames = struct.unpack_from(">16H", crom, table)
        if any(node & 0xC000 != 0x4000 or node & 0x3FFF >= ROOT_COUNT for node in frames):
            raise ValueError("Animated frame references an unsupported root")
        roots = [struct.unpack_from("<I", original_bank, ROOT_TABLE + (node & 0x3FFF) * 4)[0] & 0xFFFFFF
                 for node in frames]
        nodes, models = inspect_scene(original_bank, roots, NODE_BLOCK)
        if seen_models.intersection(models) or seen_nodes.intersection(nodes):
            raise ValueError("Animated frames are shared across incompatible object placements")
        seen_models.update(models)
        seen_nodes.update(nodes)
        mapping, maximum_radius = [], 0
        for address, instance in sorted(models.items()):
            polygons, original_end = decode_model(original_vrom, address, instance["world"])
            if vrom[address * 4:original_end] != original_vrom[address * 4:original_end]:
                raise ValueError("Animated source mesh was already changed")
            maximum_radius = max(maximum_radius, max(math.hypot(vertex["position"][0], vertex["position"][2])
                                                    for polygon in polygons for vertex in polygon["vertices"]))
            encoded, count = encode_animated_model(polygons, instance["world"], record, design["warp"])
            while cursor + len(encoded) > ARENAS[arena_index][1]:
                arena_index += 1
                if arena_index >= len(ARENAS):
                    raise ValueError("Animated meshes exceed the verified blank VROM arenas")
                cursor = ARENAS[arena_index][0]
            output_vrom[cursor:cursor + len(encoded)] = encoded
            for entry in instance["references"]:
                offset = entry["offset"]
                if bank[offset:offset + 4] != original_bank[offset:offset + 4]:
                    raise ValueError("Animated model reference was already changed")
                struct.pack_into("<I", output_bank, offset, (entry["reference"] & 0xFF000000) | (cursor // 4))
            mapping.append({"original_model": address, "model": cursor // 4, "local_origin": instance["world"],
                            "original_polygons": len(polygons), "polygons": count, "bytes": len(encoded),
                            "references": instance["references"]})
            cursor += len(encoded)
            allocations[arena_index]["used_bytes"] += len(encoded)
        yaw_delta = (record["yaw"] - record["original_yaw"]) * math.tau / 65536
        expansion = (displacement_bound(design["warp"]) + math.dist(record["position"], record["original_position"])
                     + 2 * abs(math.sin(yaw_delta / 2)) * maximum_radius)
        for node in nodes.values():
            offset = node["offset"]
            if bank[offset:offset + 40] != original_bank[offset:offset + 40]:
                raise ValueError("Animated node was already changed")
            radius = struct.unpack_from("<H", bank, offset + 36)[0]
            struct.pack_into("<H", output_bank, offset + 36, radius_encode(radius_decode(radius) + expansion))
        objects.append({"placement": record, "frames": list(frames), "models": mapping, "culling_expansion": expansion})
    if len(objects) != 5:
        raise ValueError("Expected five native animated waterfalls")
    return bytes(output_bank), bytes(output_vrom), {
        "type": "native-local-mesh-warp-v1", "objects": objects,
        "arenas": allocations, "allocated_bytes": sum(arena["used_bytes"] for arena in allocations),
        "scope": "All sixteen native animation frames and all model LODs for five local waterfalls",
        "preserved": "Frame selection code/tables, material flags, UV animation, LOD selection and original meshes",
        "limitations": "Procedural actors and wreck scripts remain separate; new allocation requires in-game checks"}
