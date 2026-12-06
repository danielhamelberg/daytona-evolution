"""Authored native polygon portals following the actual Switchyard road ribbon."""

import math
import struct

from course_landmarks import GLYPHS, HOSTS, ancestor_nodes, encode_beacon, strip
from course_inspect import decode_course
from course_scene import decode_model, inspect_scene, node_offset, radius_decode, radius_encode


TYPE = "native-switchyard-portals-v1"
ALPHABET = dict(GLYPHS, **{
    "D": [[(0, 0), (0, 1), (0.65, 1), (1, 0.75), (1, 0.25), (0.65, 0), (0, 0)]],
    "F": [[(0, 0), (0, 1), (1, 1)], [(0, 0.5), (0.8, 0.5)]],
    "G": [[(1, 0.8), (0.8, 1), (0.2, 1), (0, 0.8), (0, 0.2), (0.2, 0), (1, 0), (1, 0.5), (0.55, 0.5)]],
    "J": [[(0, 0.2), (0.2, 0), (0.8, 0), (1, 0.2), (1, 1)], [(0.5, 1), (1, 1)]],
    "L": [[(0, 1), (0, 0), (1, 0)]],
    "M": [[(0, 0), (0, 1), (0.5, 0.45), (1, 1), (1, 0)]],
    "N": [[(0, 0), (0, 1), (1, 0), (1, 1)]],
    "O": [[(0.2, 0), (0, 0.2), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.2), (0.8, 0), (0.2, 0)]],
    "Q": [[(0.2, 0), (0, 0.2), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.2), (0.8, 0), (0.2, 0)], [(0.6, 0.3), (1, 0)]],
    "R": [[(0, 0), (0, 1), (0.8, 1), (1, 0.8), (1, 0.6), (0.8, 0.5), (0, 0.5)], [(0.5, 0.5), (1, 0)]],
    "U": [[(0, 1), (0, 0.2), (0.2, 0), (0.8, 0), (1, 0.2), (1, 1)]],
    "V": [[(0, 1), (0.5, 0), (1, 1)]],
    "Y": [[(0, 1), (0.5, 0.5), (1, 1)], [(0.5, 0.5), (0.5, 0)]],
    "Z": [[(0, 1), (1, 1), (0, 0), (1, 0)]],
    "1": [[(0.2, 0.8), (0.5, 1), (0.5, 0)], [(0.15, 0), (0.85, 0)]],
    "3": [[(0, 1), (0.8, 1), (1, 0.8), (0.6, 0.5), (1, 0.2), (0.8, 0), (0, 0)], [(0.3, 0.5), (0.6, 0.5)]],
    "4": [[(0.8, 0), (0.8, 1), (0, 0.3), (1, 0.3)]],
    "5": [[(1, 1), (0, 1), (0, 0.55), (0.8, 0.55), (1, 0.35), (1, 0.2), (0.8, 0), (0, 0)]],
    "6": [[(1, 1), (0.2, 1), (0, 0.8), (0, 0.2), (0.2, 0), (0.8, 0), (1, 0.2), (1, 0.4), (0.8, 0.55), (0, 0.55)]],
    "7": [[(0, 1), (1, 1), (0.3, 0)]],
    "8": [[(0.2, 0.5), (0, 0.7), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.7), (0.8, 0.5), (0.2, 0.5), (0, 0.3), (0, 0.2), (0.2, 0), (0.8, 0), (1, 0.2), (1, 0.3), (0.8, 0.5)]],
    "9": [[(1, 0.45), (0.2, 0.45), (0, 0.6), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.2), (0.8, 0), (0, 0)]],
    "-": [[(0, 0.5), (1, 0.5)]],
})


def validate_identity(policy):
    if not isinstance(policy, dict) or set(policy) != {"type", "gates"} or policy["type"] != TYPE:
        raise ValueError("Invalid Switchyard identity policy")
    gates = policy["gates"]
    if not isinstance(gates, list) or not 1 <= len(gates) <= len(HOSTS):
        raise ValueError("Expected one or two verified portal hosts")
    seen = set()
    for gate in gates:
        if not isinstance(gate, dict) or set(gate) != {"segment", "label", "accent", "secondary", "ribs"}:
            raise ValueError("Invalid portal authoring fields")
        segment, label, ribs = gate["segment"], gate["label"], gate["ribs"]
        if isinstance(segment, bool) or not isinstance(segment, int) or segment not in HOSTS or segment in seen:
            raise ValueError("Unverified or duplicate portal host")
        if not isinstance(label, str) or not label.strip() or len(label) > 12 or any(letter not in ALPHABET for letter in label):
            raise ValueError("Portal label must use 1..12 authored vector characters")
        if isinstance(ribs, bool) or not isinstance(ribs, int) or not 2 <= ribs <= 4:
            raise ValueError("Portal must have two to four road-following ribs")
        for key in ("accent", "secondary"):
            color = gate[key]
            if (not isinstance(color, list) or len(color) != 3
                    or any(isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255 for value in color)):
                raise ValueError("Portal colors must be three RGB bytes")
        seen.add(segment)
    return gates


def station(course, segment):
    ribbon = course["ribbon"]
    quad = ribbon[segment]
    center = [sum(point[axis] for point in quad) / 4 for axis in range(3)]
    before = [sum(point[axis] for point in ribbon[segment - 1]) / 4 for axis in range(3)]
    after = [sum(point[axis] for point in ribbon[segment + 1]) / 4 for axis in range(3)]
    length = math.hypot(after[0] - before[0], after[2] - before[2])
    if not math.isfinite(length) or length < 1:
        raise ValueError("Invalid portal station tangent")
    forward = [(after[0] - before[0]) / length, 0, (after[2] - before[2]) / length]
    right = [-forward[2], 0, forward[0]]
    edges = [[(quad[first][axis] + quad[second][axis]) / 2 for axis in range(3)] for first, second in ((0, 3), (1, 2))]
    span = math.dist(*edges) / 2 + 5
    if not 12 <= span <= 32:
        raise ValueError("Portal station width exceeds the authored range")
    return center, forward, right, span


def identity_polygons(course, gate):
    world, stations = [], []
    dark, white = [9, 17, 34], [226, 255, 255]
    for rib in range(gate["ribs"]):
        center, forward, right, span = station(course, gate["segment"] + rib)
        accent = gate["accent"] if rib % 2 == 0 else gate["secondary"]
        local = []

        def face(points, color):
            local.append({"positions": points, "color": color})

        def beam(first, second, width, color):
            front, back = strip(first, second, width, -0.5), strip(first, second, width, 0.5)
            face(front, color)
            face(back, gate["secondary"])
            for corner in range(4):
                following = (corner + 1) % 4
                face([front[corner], front[following], back[following], back[corner]], dark)
            face(strip(first, second, width * 0.18, -0.52), white)

        outline = [(-span, 0), (-span - 2, 3.2), (-span + 4, 7), (span - 4, 7), (span + 2, 3.2), (span, 0)]
        for first, second in zip(outline, outline[1:]):
            beam(first, second, 0.85 if rib == 0 else 0.5, accent)
        for side in (-1, 1):
            beam((side * (span + 2), 3.2), (side * (span + 6), 5.2), 0.7, gate["secondary"])
            beam((side * (span + 6), 5.2), (side * (span + 3), 0.5), 0.7, accent)
            for level in range(3):
                horizontal = side * (span - 1 - level * 0.65)
                face(strip((horizontal, 1 + level * 1.1), (horizontal - side * 0.8, 1.6 + level * 1.1), 0.2, -0.56), white)
        if rib == 0:
            panel = [[-span + 3, 2.4, -0.6], [span - 3, 2.4, -0.6], [span - 3, 6.4, -0.6], [-span + 3, 6.4, -0.6]]
            face(panel, dark)
            face(strip((-span + 3, 2.4), (span - 3, 2.4), 0.25, -0.64), gate["secondary"])
            advance = min(3.1, (span * 2 - 9) / len(gate["label"]))
            text_width = (len(gate["label"]) - 1) * advance + advance * 0.7
            for index, character in enumerate(gate["label"]):
                for path in ALPHABET[character]:
                    points = [[-text_width / 2 + index * advance + horizontal * advance * 0.7, 3 + vertical * 2.7]
                              for horizontal, vertical in path]
                    for first, second in zip(points, points[1:]):
                        face(strip(first, second, 0.28, -0.68), white)
        world.extend({"positions": [[center[axis] + point[0] * right[axis] + point[2] * forward[axis]
                                       + (point[1] if axis == 1 else 0) for axis in range(3)] for point in polygon["positions"]],
                      "color": polygon["color"]} for polygon in local)
        stations.append({"segment": gate["segment"] + rib, "center": center, "forward": forward, "half_span": span})
    vertices = [point for polygon in world for point in polygon["positions"]]
    minimum = [min(point[axis] for point in vertices) for axis in range(3)]
    maximum = [max(point[axis] for point in vertices) for axis in range(3)]
    underlying = [surface for surface in course["surfaces"]
                  if all(max(point[axis] for point in surface["vertices"]) >= minimum[axis] - 1
                         and min(point[axis] for point in surface["vertices"]) <= maximum[axis] + 1 for axis in (0, 2))]
    if not underlying:
        raise ValueError("Portal has no underlying collision surfaces")
    ceiling = max(point[1] for surface in underlying for point in surface["vertices"])
    lift = ceiling + 8 - minimum[1]
    for vertex in vertices:
        vertex[1] += lift
    return world, {"segment": gate["segment"], "label": gate["label"], "stations": stations,
                   "polygons": len(world), "minimum_vertical_clearance": 8,
                   "maximum_underlying_surface_height": ceiling, "vertical_lift": lift}


def append_polygons(stream, address, origin, polygons):
    decoded, end = decode_model(stream, address, origin, base_offset=address * 4, maximum_polygons=len(stream) // 28 + 1)
    if end != address * 4 + len(stream):
        raise ValueError("Host model has trailing bytes")
    cursor, terminal = 0, None
    while cursor < len(stream):
        terminal = cursor
        flags = struct.unpack_from("<I", stream, cursor)[0]
        cursor += 28 + ((4 if flags & 64 else 3) - (flags & 15).bit_count()) * 16
    if cursor != len(stream) or terminal is None:
        raise ValueError("Invalid host polygon stream")
    output = bytearray(stream)
    flags = struct.unpack_from("<I", output, terminal + 4)[0]
    struct.pack_into("<I", output, terminal + 4, flags & ~4)
    output.extend(encode_beacon(polygons, origin))
    return bytes(output), len(decoded), terminal


def apply_identity(crom, original_bank, bank, entries, design):
    gates = validate_identity(design["landmarks"])
    course = decode_course(crom, "daytona2", 1)
    _, originals = inspect_scene(original_bank)
    nodes, models = inspect_scene(bank)
    lookup = {entry["address"]: index for index, entry in enumerate(entries)}
    if len(lookup) != len(entries):
        raise ValueError("Duplicate model bank IDs")
    output, output_bank, records, required = [dict(entry) for entry in entries], bytearray(bank), [], {}
    for gate in gates:
        source = originals[HOSTS[gate["segment"]]]
        if len(source["references"]) != 1:
            raise ValueError("Portal needs a unique native host reference")
        offset = source["references"][0]["offset"]
        reference = struct.unpack_from("<I", bank, offset)[0]
        address = reference & 0xFFFFFF
        if reference >> 24 != 1 or address not in models or address not in lookup or len(models[address]["references"]) != 1:
            raise ValueError("Unexpected or instanced portal host")
        entry = output[lookup[address]]
        polygons, geometry = identity_polygons(course, gate)
        payload, count, terminal = append_polygons(entry["payload"], address, models[address]["world"], polygons)
        if count != entry["polygons"]:
            raise ValueError("Host polygon count differs from bank entry")
        records.append(dict(geometry, address=address, world_origin=models[address]["world"], reference_offset=offset,
                            original_bytes=len(entry["payload"]), original_polygons=count,
                            original_terminal_header_offset=terminal))
        entry.update(payload=payload, polygons=count + len(polygons),
                     renderer_vertices=entry["renderer_vertices"] + len(polygons) * 12)
        for ancestor in ancestor_nodes(bank, nodes, offset):
            radius = max(math.dist(point, nodes[ancestor]["world"]) for polygon in polygons for point in polygon["positions"])
            required[ancestor] = max(required.get(ancestor, 0), radius + 0.01)
    changes = []
    for address, radius in sorted(required.items()):
        offset = node_offset(address) + 36
        before = struct.unpack_from("<H", bank, offset)[0]
        after = radius_encode(max(radius_decode(before), radius))
        if before != after:
            struct.pack_into("<H", output_bank, offset, after)
            changes.append({"offset": offset, "before": before, "after": after})
    return bytes(output_bank), output, {"type": TYPE, "records": records, "radius_changes": changes,
                                      "scope": "Suspended native polygon portals; no new drivable or collidable structure"}
