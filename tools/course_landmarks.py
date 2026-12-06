"""Author suspended, untextured Real3D course beacons without changing driving geometry."""

import hashlib
import math
import struct

from course_inspect import decode_course
from course_scene import BANK_SHA256, MODEL_ARENA_END, MODEL_ARENA_START, decode_model, inspect_scene, node_offset, radius_decode, radius_encode


HOSTS = {8: 0x63DC77, 81: 0x647EC9}
GLYPHS = {
    "S": [[(1, 1), (0.15, 1), (0, 0.85), (0, 0.65), (1, 0.35), (1, 0.15), (0.85, 0), (0, 0)]],
    "W": [[(0, 1), (0.15, 0), (0.5, 0.55), (0.85, 0), (1, 1)]],
    "I": [[(0, 1), (1, 1)], [(0.5, 1), (0.5, 0)], [(0, 0), (1, 0)]],
    "T": [[(0, 1), (1, 1)], [(0.5, 1), (0.5, 0)]],
    "C": [[(1, 1), (0.15, 1), (0, 0.85), (0, 0.15), (0.15, 0), (1, 0)]],
    "H": [[(0, 1), (0, 0)], [(1, 1), (1, 0)], [(0, 0.5), (1, 0.5)]],
    "B": [[(0, 0), (0, 1), (0.8, 1), (1, 0.8), (1, 0.65), (0.8, 0.5), (0, 0.5)],
          [(0.8, 0.5), (1, 0.35), (1, 0.2), (0.8, 0), (0, 0)]],
    "A": [[(0, 0), (0, 0.7), (0.3, 1), (0.7, 1), (1, 0.7), (1, 0)], [(0, 0.4), (1, 0.4)]],
    "K": [[(0, 0), (0, 1)], [(1, 1), (0, 0.45), (1, 0)]],
    "P": [[(0, 0), (0, 1), (0.8, 1), (1, 0.8), (1, 0.6), (0.8, 0.45), (0, 0.45)]],
    "E": [[(1, 1), (0, 1), (0, 0), (1, 0)], [(0, 0.5), (0.85, 0.5)]],
    "X": [[(0, 0), (1, 1)], [(0, 1), (1, 0)]],
    "0": [[(0.2, 0), (0, 0.2), (0, 0.8), (0.2, 1), (0.8, 1), (1, 0.8), (1, 0.2), (0.8, 0), (0.2, 0)]],
    "2": [[(0, 1), (0.8, 1), (1, 0.8), (1, 0.65), (0, 0.1), (0, 0), (1, 0)]],
    " ": [],
}


def validate_landmarks(policy):
    if isinstance(policy, dict) and policy.get("type") == "native-switchyard-portals-v1":
        from course_switchyard_identity import validate_identity
        return validate_identity(policy)
    if not isinstance(policy, dict) or set(policy) != {"type", "gates"} or policy["type"] != "native-apex-beacons-v1":
        raise ValueError("Invalid native course-beacon policy")
    gates = policy["gates"]
    if not isinstance(gates, list) or not 1 <= len(gates) <= len(HOSTS):
        raise ValueError("Expected one or two verified course beacons")
    seen = set()
    for gate in gates:
        if not isinstance(gate, dict) or set(gate) != {"segment", "label", "accent"}:
            raise ValueError("Invalid course-beacon fields")
        segment, label, accent = gate["segment"], gate["label"], gate["accent"]
        if isinstance(segment, bool) or not isinstance(segment, int) or segment not in HOSTS or segment in seen:
            raise ValueError("Unverified or duplicate course-beacon station")
        if not isinstance(label, str) or not 1 <= len(label) <= 10 or not label.strip() or any(char not in GLYPHS for char in label):
            raise ValueError("Course-beacon lettering must use the authored vector alphabet")
        if (not isinstance(accent, list) or len(accent) != 3
                or any(isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 255 for value in accent)):
            raise ValueError("Course-beacon accent must be three RGB bytes")
        seen.add(segment)
    return gates


def strip(first, second, width, depth):
    length = math.dist(first, second)
    if length <= 0 or width <= 0:
        raise ValueError("Degenerate beacon stroke")
    normal = [-(second[1] - first[1]) / length * width / 2, (second[0] - first[0]) / length * width / 2]
    return [[point[0] + side * normal[0], point[1] + side * normal[1], depth]
            for point, side in ((first, 1), (second, 1), (second, -1), (first, -1))]


def beacon_polygons(course, gate):
    segment = gate["segment"]
    ribbon = course["ribbon"]
    edges = [[(ribbon[segment][first][axis] + ribbon[segment][second][axis]) / 2 for axis in range(3)]
             for first, second in ((0, 3), (1, 2))]
    center = [(first + second) / 2 for first, second in zip(*edges)]
    ahead = [sum(point[axis] for point in ribbon[segment + 1]) / 4 for axis in range(3)]
    behind = [sum(point[axis] for point in ribbon[segment - 1]) / 4 for axis in range(3)]
    length = math.hypot(ahead[0] - behind[0], ahead[2] - behind[2])
    if not math.isfinite(length) or length < 1:
        raise ValueError("Invalid beacon station tangent")
    forward = [(ahead[0] - behind[0]) / length, 0, (ahead[2] - behind[2]) / length]
    right = [-forward[2], 0, forward[0]]
    half_span = math.dist(edges[0], edges[1]) / 2 + 5
    if not 12 <= half_span <= 25:
        raise ValueError("Beacon station width exceeds the verified range")
    accent, white, dark = gate["accent"], [225, 251, 255], [12, 24, 42]
    local = []

    def face(points, color):
        local.append({"positions": points, "color": color})

    def beam(first, second, width, color):
        front, back = strip(first, second, width, -0.75), strip(first, second, width, 0.75)
        face(front, color)
        face(back, dark)
        for index in range(4):
            following = (index + 1) % 4
            face([front[index], front[following], back[following], back[index]], dark)

    beam((-half_span, 0), (-half_span + 3, 5), 1.1, accent)
    beam((-half_span + 3, 5), (half_span - 3, 5), 1.1, accent)
    beam((half_span - 3, 5), (half_span, 0), 1.1, accent)
    beam((-half_span + 3, 1.1), (half_span - 3, 1.1), 0.5, accent)
    face([[-half_span + 3, 1.35, -0.6], [half_span - 3, 1.35, -0.6],
          [half_span - 3, 4.65, -0.6], [-half_span + 3, 4.65, -0.6]], dark)
    face(strip((-half_span + 3, 5), (half_span - 3, 5), 0.16, -0.78), white)
    for side in (-1, 1):
        for height in (0.9, 2.0, 3.1):
            outer = side * (half_span - height * 0.6)
            face(strip((outer, height), (outer - side * 0.65, height + 0.55), 0.16, -0.78), white)
    advance = min(2.45, (2 * half_span - 8) / len(gate["label"]))
    text_width = (len(gate["label"]) - 1) * advance + advance * 0.7
    for index, character in enumerate(gate["label"]):
        for path in GLYPHS[character]:
            points = [[-text_width / 2 + index * advance + horizontal * advance * 0.7, 1.8 + vertical * 2.35]
                      for horizontal, vertical in path]
            for first, second in zip(points, points[1:]):
                face(strip(first, second, 0.24, -0.8), white)
    world = [{"positions": [[center[axis] + point[0] * right[axis] + point[2] * forward[axis]
                              + (point[1] if axis == 1 else 0) for axis in range(3)] for point in polygon["positions"]],
              "color": polygon["color"]} for polygon in local]
    vertices = [point for polygon in world for point in polygon["positions"]]
    minimum = [min(point[axis] for point in vertices) for axis in range(3)]
    maximum = [max(point[axis] for point in vertices) for axis in range(3)]
    overlapping = [surface for surface in course["surfaces"]
                   if all(max(point[axis] for point in surface["vertices"]) >= minimum[axis] - 1
                          and min(point[axis] for point in surface["vertices"]) <= maximum[axis] + 1 for axis in (0, 2))]
    if not overlapping:
        raise ValueError("Beacon has no underlying native surface bounds")
    ceiling = max(point[1] for surface in overlapping for point in surface["vertices"])
    lift = ceiling + 8 - minimum[1]
    for point in vertices:
        point[1] += lift
    return world, {"segment": segment, "label": gate["label"], "accent": accent, "center": center,
                   "forward": forward, "right": right, "half_span": half_span, "underlying_surface_count": len(overlapping),
                   "maximum_underlying_surface_height": ceiling, "minimum_landmark_height": minimum[1] + lift,
                   "minimum_vertical_clearance": 8, "polygons": len(world)}


def encode_beacon(polygons, origin):
    output = bytearray()
    for index, polygon in enumerate(polygons):
        points = polygon["positions"]
        if len(points) != 4:
            raise ValueError("Beacon faces must have four vertices")
        color = polygon["color"]
        header = [64, 0x13 | (4 if index == len(polygons) - 1 else 0), 0, 0,
                  color[0] << 24 | color[1] << 16 | color[2] << 8, 0, 0x810000]
        output.extend(struct.pack("<7I", *header))
        for point in points:
            values = [round((value - anchor) * 2048) for value, anchor in zip(point, origin)]
            if any(not -8388608 <= value <= 8388607 for value in values):
                raise ValueError("Beacon exceeds native coordinate range")
            output.extend(struct.pack("<4I", *[((value & 0xFFFFFF) << 8) for value in values], 0))
    if not output:
        raise ValueError("Empty course beacon")
    return bytes(output)


def append_model(vrom, address, origin, polygons):
    original, end = decode_model(vrom, address, origin)
    output = bytearray(vrom[address * 4:end])
    cursor, last = 0, None
    while cursor < len(output):
        last = cursor
        flags = struct.unpack_from("<I", output, cursor)[0]
        cursor += 28 + ((4 if flags & 64 else 3) - (flags & 15).bit_count()) * 16
    if cursor != len(output) or last is None:
        raise ValueError("Invalid host polygon stream")
    flags = struct.unpack_from("<I", output, last + 4)[0]
    struct.pack_into("<I", output, last + 4, flags & ~4)
    output.extend(encode_beacon(polygons, origin))
    return bytes(output), len(original), end, last


def ancestor_nodes(bank, nodes, reference_offset):
    parents = {address: set() for address in nodes}
    host = [address for address, node in nodes.items() if node["offset"] + 28 == reference_offset]
    if len(host) != 1:
        raise ValueError("Beacon host must use a direct model node")
    for address, node in nodes.items():
        words, children = node["words"], []
        child = words[7] & 0x7FFFFFF
        if words[0] & 8:
            if words[3] & 0x20000000:
                children = [entry & 0xFFFFFF for entry in struct.unpack_from("<4I", bank, node_offset(child & 0xFFFFFF, 4))
                            if entry & 0xFFFFFF]
        elif child >> 24 in (0, 2):
            children = [child & 0xFFFFFF]
        for child in children:
            visited = set()
            while child:
                if child not in nodes or child in visited:
                    raise ValueError("Invalid beacon ancestor graph")
                visited.add(child)
                parents[child].add(address)
                words = nodes[child]["words"]
                sibling = words[8] & 0x1FFFFFF
                child = sibling if words[0] & 7 != 6 and not sibling & 0x1000000 else 0
    result, pending = set(), host
    while pending:
        address = pending.pop()
        if address not in result:
            result.add(address)
            pending.extend(parents[address])
    return result


def compile_landmarks(crom, original_bank, bank, vrom, design, arena_start):
    if design.get("landmarks", {}).get("type") != "native-apex-beacons-v1":
        raise ValueError("This landmark style requires the dedicated host-model decorator")
    gates = validate_landmarks(design.get("landmarks"))
    if design.get("game") != "daytona2" or design.get("course") != 1 or hashlib.sha256(original_bank).hexdigest() != BANK_SHA256:
        raise ValueError("Course beacons require verified BOTE beginner source nodes")
    if (isinstance(arena_start, bool) or not isinstance(arena_start, int) or arena_start % 4
            or not MODEL_ARENA_START <= arena_start < MODEL_ARENA_END <= len(vrom) or len(bank) != len(original_bank)):
        raise ValueError("Invalid course-beacon allocation")
    course = decode_course(crom, "daytona2", 1)
    _, originals = inspect_scene(original_bank)
    nodes, models = inspect_scene(bank)
    output_bank, output_vrom, cursor, records = bytearray(bank), bytearray(vrom), arena_start, []
    required_radii = {}
    for gate in gates:
        source = originals[HOSTS[gate["segment"]]]
        if len(source["references"]) != 1:
            raise ValueError("Beacon host must have one verified native reference")
        offset = source["references"][0]["offset"]
        reference = struct.unpack_from("<I", bank, offset)[0]
        address = reference & 0xFFFFFF
        if reference >> 24 != 1 or address not in models or len(models[address]["references"]) != 1:
            raise ValueError("Unexpected or instanced beacon host")
        instance = models[address]
        polygons, geometry = beacon_polygons(course, gate)
        encoded, count, end, terminal = append_model(vrom, address, instance["world"], polygons)
        if cursor + len(encoded) > MODEL_ARENA_END or vrom[cursor:cursor + len(encoded)] != b"\xff" * len(encoded):
            raise ValueError("Course beacons exceed the blank model arena")
        output_vrom[cursor:cursor + len(encoded)] = encoded
        struct.pack_into("<I", output_bank, offset, (reference & 0xFF000000) | cursor // 4)
        records.append(dict(geometry, original_model=HOSTS[gate["segment"]], host_model=address,
                            model=cursor // 4, world_origin=instance["world"], reference_offset=offset,
                            original_polygons=count, original_bytes=end - address * 4,
                            original_terminal_header_offset=terminal, bytes=len(encoded)))
        for ancestor in ancestor_nodes(bank, nodes, offset):
            required = max(math.dist(point, nodes[ancestor]["world"]) for polygon in polygons for point in polygon["positions"])
            required_radii[ancestor] = max(required_radii.get(ancestor, 0), required)
        cursor += len(encoded)
    radius_changes = []
    for address, required in sorted(required_radii.items()):
        offset = node_offset(address) + 36
        before = struct.unpack_from("<H", bank, offset)[0]
        after = radius_encode(max(radius_decode(before), required + 0.01))
        if before != after:
            struct.pack_into("<H", output_bank, offset, after)
            radius_changes.append({"offset": offset, "before": before, "after": after})
    return bytes(output_bank), bytes(output_vrom), {"type": "native-apex-beacons-v1", "records": records,
            "arena_start": arena_start, "allocated_bytes": cursor - arena_start, "radius_changes": radius_changes,
            "scope": "Original authored vector lettering and suspended opaque native meshes; no new textures or game code",
            "limitations": "Decorative overhead geometry only; no collision added. Native segment visibility still controls the host models."}
