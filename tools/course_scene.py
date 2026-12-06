"""Experimental native Real3D scenery reconstruction for the BOTE beginner course."""

import hashlib
import math
import struct

from course_compile import deformation, transform_normal, transform_point
from course_layout import TYPE as COMPOSED_LAYOUT, displacement_bound
from course_tessellate import subdivide_composed


BANK_SHA256 = "17d1f27426c384b436e29434fa2b91be111c6c6cf82229aedf3bb8f00583dec0"
VROM_SHA256 = "ca8605950829e536477529ad29100aefdbff835d300ed0f5b958c5b5ca16e969"
NODE_START, NODE_END, NODE_FILE = 0xC8000, 0xD09A8, 0x608A0C
MODEL_ARENA_START, MODEL_ARENA_END = 0x1420000, 0x1800000


def signed(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def node_offset(address, words=10, block=None):
    start, end, file_offset = block or (NODE_START, NODE_END, NODE_FILE)
    if not start <= address or address + words > end:
        raise ValueError(f"Scenery reference leaves verified node block: {address:#x}")
    return file_offset + (address - start) * 4


def inspect_scene(bank, roots=None, block=None):
    if roots is None:
        roots = struct.unpack_from("<817I", bank, 0x607D40)
    nodes, models, visiting = {}, {}, set()

    def walk(address, parent=(0.0, 0.0, 0.0)):
        address &= 0xFFFFFF
        if address in visiting:
            raise ValueError("Cyclic scenery node graph")
        if address in nodes:
            if nodes[address]["parent"] != parent:
                raise ValueError("Instanced node has incompatible world transforms")
            return
        visiting.add(address)
        offset = node_offset(address, block=block)
        words = list(struct.unpack_from("<10I", bank, offset))
        if words[3] & 0xFFF or words[0] & 0x80 or words[1] & 1:
            raise ValueError("Scenery uses an unsupported matrix, reset or model scale")
        if (words[0] & 3) == 0:
            raise ValueError("Unexpected viewport in scenery block")
        sibling = words[8] & 0x1FFFFFF
        if words[0] & 7 != 6 and sibling and not sibling & 0x1000000:
            walk(sibling, parent)
        translation = struct.unpack_from("<3f", bank, offset + 16)
        world = tuple(first + second for first, second in zip(parent, translation)) if words[0] & 16 else parent
        if not all(map(math.isfinite, world)):
            raise ValueError("Non-finite scenery translation")
        nodes[address] = {"offset": offset, "words": words, "parent": parent, "world": world}

        def model(reference, location):
            model_address = reference & 0xFFFFFF
            if model_address < 0x100000:
                raise ValueError("Unexpected RAM model in scenery")
            if model_address in models:
                if models[model_address]["world"] != world:
                    raise ValueError("Shared scenery mesh has incompatible world transforms")
                models[model_address]["references"].append({"offset": location, "reference": reference})
            else:
                models[model_address] = {"world": world, "reference_offset": location, "reference": reference,
                                         "references": [{"offset": location, "reference": reference}]}

        child = words[7] & 0x7FFFFFF
        if words[0] & 8:
            table = node_offset(child & 0xFFFFFF, 4, block=block)
            for index, entry in enumerate(struct.unpack_from("<4I", bank, table)):
                if entry & 0xFFFFFF:
                    if words[3] & 0x20000000:
                        walk(entry, world)
                    else:
                        model(entry, table + index * 4)
        elif child >> 24 == 1:
            model(words[7], offset + 28)
        elif child >> 24 in (0, 2):
            walk(child, world)
        else:
            raise ValueError("Unexpected scenery pointer-list node")
        visiting.remove(address)

    for root in roots:
        walk(root)
    return nodes, models


def decode_model(vrom, address, origin, base_offset=0, maximum_polygons=10000):
    if base_offset < 0 or base_offset % 4 or maximum_polygons < 1:
        raise ValueError("Invalid native model stream bounds")
    offset = address * 4 - base_offset
    previous = []
    polygons = []
    for _ in range(maximum_polygons):
        if offset < 0 or offset + base_offset < 0x400000 or offset + 28 > len(vrom):
            raise ValueError("Invalid VROM polygon address")
        header = list(struct.unpack_from("<7I", vrom, offset))
        if not header[6]:
            raise ValueError("Unexpected zero polygon header")
        count = 4 if header[0] & 64 else 3
        vertices = []
        for corner in range(4):
            if header[0] & (1 << corner):
                if corner >= len(previous):
                    raise ValueError("Polygon shares an undefined vertex")
                vertices.append(previous[corner])
        if len(vertices) > count:
            raise ValueError("Too many shared polygon vertices")
        offset += 28
        while len(vertices) < count:
            if offset + 16 > len(vrom):
                raise ValueError("Truncated polygon vertex")
            words = struct.unpack_from("<4I", vrom, offset)
            position = [(signed(words[axis], 32) >> 8) / 2048 + origin[axis] for axis in range(3)]
            auxiliary = [signed(word & 255, 8) for word in words[:3]]
            if header[1] & 32 and not header[1] & 8 and header[0] & 128:
                auxiliary[0] = words[0] & 255
            vertices.append({"position": position, "aux": auxiliary, "uv": [words[3] >> 16, words[3] & 65535]})
            offset += 16
        polygons.append({"header": header, "vertices": vertices})
        previous = vertices
        if header[1] & 4:
            return polygons, offset + base_offset
    raise ValueError("Unterminated Real3D model")


def interpolate(first, second, ratio):
    return {key: [start + (end - start) * ratio for start, end in zip(first[key], second[key])]
            for key in ("position", "aux", "uv")}


def clip_polygon(vertices, plane, keep_above):
    output = []
    for first, second in zip(vertices, vertices[1:] + vertices[:1]):
        first_inside = first["position"][2] >= plane if keep_above else first["position"][2] <= plane
        second_inside = second["position"][2] >= plane if keep_above else second["position"][2] <= plane
        if first_inside:
            output.append(first)
        if first_inside != second_inside:
            ratio = (plane - first["position"][2]) / (second["position"][2] - first["position"][2])
            vertex = interpolate(first, second, ratio)
            vertex["position"][2] = plane
            output.append(vertex)
    unique = []
    for vertex in output:
        if not unique or math.dist(unique[-1]["position"], vertex["position"]) > 1e-8:
            unique.append(vertex)
    if len(unique) > 1 and math.dist(unique[0]["position"], unique[-1]["position"]) < 1e-8:
        unique.pop()
    return unique


def subdivide(vertices, warp, spacing=4.0):
    if warp.get("type") == COMPOSED_LAYOUT:
        return subdivide_composed(vertices, warp)
    if not math.isfinite(spacing) or spacing <= 0:
        raise ValueError("Subdivision spacing must be positive")
    minimum = min(vertex["position"][2] for vertex in vertices)
    maximum = max(vertex["position"][2] for vertex in vertices)
    planes = [warp["start_z"] + index * spacing
              for index in range(math.ceil((warp["end_z"] - warp["start_z"]) / spacing) + 1)]
    planes.append(warp["end_z"])
    planes = sorted({plane for plane in planes if minimum + 1e-7 < plane < maximum - 1e-7
                     and plane <= warp["end_z"]})
    pieces, remainder = [], vertices
    for plane in planes:
        lower = clip_polygon(remainder, plane, False)
        if len(lower) >= 3:
            pieces.append(lower)
        remainder = clip_polygon(remainder, plane, True)
    if len(remainder) >= 3:
        pieces.append(remainder)
    result = []
    for piece in pieces:
        if len(piece) <= 4:
            result.append(piece)
        else:
            result.extend([[piece[0], piece[index], piece[index + 1]] for index in range(1, len(piece) - 1)])
    return result


def tessellate_polygon(polygon, warp):
    vertices = polygon["vertices"]
    triangles = [[vertices[0], vertices[index], vertices[index + 1]] for index in range(1, len(vertices) - 1)]
    return [piece for triangle in triangles for piece in subdivide(triangle, warp)]


def shared_vertex_stream(vertices, previous):
    best_mask, best_vertices, best_count = 0, vertices, 0
    for rotation in range(len(vertices) if len(vertices) == 3 else 1):
        rotated = vertices[rotation:] + vertices[:rotation]
        for mask in range(1, 1 << len(previous)):
            shared = [vertex for index, vertex in enumerate(previous) if mask & (1 << index)]
            if best_count < len(shared) <= len(rotated) and shared == rotated[:len(shared)]:
                best_mask, best_vertices, best_count = mask, rotated, len(shared)
    return best_mask, best_vertices, best_vertices[best_count:]


def encode_model(polygons, origin, warp, vertex_transform=None, normal_transform=None):
    output = bytearray()
    last_header = None
    polygon_count = 0
    composed = warp.get("type") == COMPOSED_LAYOUT
    for polygon in polygons:
        previous_words = []
        for vertices in tessellate_polygon(polygon, warp):
            header = polygon["header"].copy()
            header[0] = (header[0] & ~0x4F) | (64 if len(vertices) == 4 else 0)
            header[1] &= ~4
            center = [sum(vertex["position"][axis] for vertex in vertices) / len(vertices) for axis in range(3)]
            normal_position = center if composed else center[2]
            if normal_transform is not None or composed or deformation(center[2], warp)[1] != 0:
                normal = [(signed(header[axis + 1], 32) >> 8) / 4194304 for axis in range(3)]
                if math.sqrt(sum(value * value for value in normal)) > 1e-6:
                    normal = normal_transform(normal, normal_position) if normal_transform else transform_normal(normal, normal_position, warp)
                    for axis in range(3):
                        quantized = max(-8388608, min(8388607, round(normal[axis] * 4194304)))
                        header[axis + 1] = ((quantized & 0xFFFFFF) << 8) | (header[axis + 1] & 255)
            vertex_words = []
            for vertex in vertices:
                world = vertex_transform(vertex["position"]) if vertex_transform else transform_point(vertex["position"], warp)
                auxiliary = vertex["aux"]
                if header[1] & 8 and (normal_transform is not None or composed or deformation(vertex["position"][2], warp)[1] != 0):
                    if sum(value * value for value in auxiliary) > 0:
                        normal_position = vertex["position"] if composed else vertex["position"][2]
                        normal = (normal_transform(auxiliary, normal_position) if normal_transform
                                  else transform_normal(auxiliary, normal_position, warp))
                        auxiliary = [value * 127 for value in normal]
                words = []
                for axis in range(3):
                    coordinate = round((world[axis] - origin[axis]) * 2048)
                    if not -8388608 <= coordinate <= 8388607:
                        raise ValueError("Transformed mesh exceeds native fixed-point coordinates")
                    words.append(((coordinate & 0xFFFFFF) << 8) | (round(auxiliary[axis]) & 255))
                texture_u, texture_v = [max(0, min(65535, round(value))) for value in vertex["uv"]]
                vertex_words.append(tuple([*words, texture_u << 16 | texture_v]))
            if composed:
                sharing, previous_words, emitted = shared_vertex_stream(vertex_words, previous_words)
                header[0] |= sharing
            else:
                emitted = vertex_words
            last_header = len(output)
            output.extend(struct.pack("<7I", *header))
            for words in emitted:
                output.extend(struct.pack("<4I", *words))
            polygon_count += 1
    if last_header is None:
        raise ValueError("Scenery model became empty")
    final_flags = struct.unpack_from("<I", output, last_header + 4)[0] | 4
    struct.pack_into("<I", output, last_header + 4, final_flags)
    return bytes(output), polygon_count


def radius_decode(value):
    exponent = value >> 10
    if exponent > 31:
        exponent -= 64
    return (1 + (value & 1023) / 1024) * 2 ** exponent


def radius_encode(value):
    exponent = math.floor(math.log2(value))
    mantissa = math.ceil((value / 2 ** exponent - 1) * 1024)
    if mantissa == 1024:
        mantissa = 0
        exponent += 1
    if not -32 <= exponent <= 31:
        raise ValueError("Culling radius is not representable")
    return ((exponent & 63) << 10) | mantissa


def compile_scene(bank, vrom, design, vertex_transform=None):
    if design["warp"].get("type") == COMPOSED_LAYOUT and vertex_transform is None:
        raise ValueError("Composed layouts require a verified native surface field before packaging scenery")
    if hashlib.sha256(bank).hexdigest() != BANK_SHA256 or hashlib.sha256(vrom).hexdigest() != VROM_SHA256:
        raise ValueError("Scenery input is not the verified original BOTE ROM data")
    if vrom[MODEL_ARENA_START:MODEL_ARENA_END] != b"\xff" * (MODEL_ARENA_END - MODEL_ARENA_START):
        raise ValueError("Replacement-model arena is not blank")
    nodes, models = inspect_scene(bank)
    output_bank, output_vrom = bytearray(bank), bytearray(vrom)
    warp = design["warp"]
    for node in nodes.values():
        if node["words"][0] & 16:
            parent = transform_point(node["parent"], warp)
            world = transform_point(node["world"], warp)
            struct.pack_into("<3f", output_bank, node["offset"] + 16,
                             *[end - start for start, end in zip(parent, world)])
        radius_word = node["words"][9]
        radii = [radius_decode(radius_word & 65535), radius_decode(radius_word >> 16)]
        expanded = [radius_encode(radius + 2 * displacement_bound(warp)) for radius in radii]
        struct.pack_into("<I", output_bank, node["offset"] + 36, expanded[0] | expanded[1] << 16)
    _, placed_models = inspect_scene(output_bank)
    cursor, original_polygons, new_polygons = MODEL_ARENA_START, 0, 0
    mapping = []
    for address, instance in sorted(models.items()):
        polygons, original_end = decode_model(vrom, address, instance["world"])
        origin = placed_models[address]["world"]
        encoded, count = encode_model(polygons, origin, warp, vertex_transform)
        if cursor + len(encoded) > MODEL_ARENA_END:
            raise ValueError("Subdivided scenery exceeds the verified blank VROM arena")
        output_vrom[cursor:cursor + len(encoded)] = encoded
        for entry in instance["references"]:
            reference = (entry["reference"] & 0xFF000000) | (cursor // 4)
            struct.pack_into("<I", output_bank, entry["offset"], reference)
        mapping.append({"original_word_address": address, "new_word_address": cursor // 4,
                        "original_bytes": original_end - address * 4, "new_bytes": len(encoded),
                        "original_origin": instance["world"], "new_origin": origin})
        cursor += len(encoded)
        original_polygons += len(polygons)
        new_polygons += count
    report = {"status": "Experimental native scenery rewrite; in-game validation required",
              "native_surface_field": vertex_transform is not None,
              "nodes": len(nodes), "models": len(models), "original_polygons": original_polygons,
              "new_polygons": new_polygons, "allocated_bytes": cursor - MODEL_ARENA_START,
              "arena_start": MODEL_ARENA_START, "arena_limit": MODEL_ARENA_END,
              "input_bank_sha256": BANK_SHA256, "input_vrom_sha256": VROM_SHA256,
              "output_bank_sha256": hashlib.sha256(output_bank).hexdigest(),
              "output_vrom_sha256": hashlib.sha256(output_vrom).hexdigest(), "models_relocated": mapping,
              "limitations": ["blank arena not yet verified against all runtime texture reads",
                              "visible collision alignment and AI driving need in-game checks",
                              "dynamic course objects outside the scenery block are not transformed"]}
    return bytes(output_bank), bytes(output_vrom), report
