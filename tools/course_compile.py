"""Experimental course geometry compiler. Outputs are NOT installed or playable yet."""

import argparse
import copy
import hashlib
import json
import math
import struct
from pathlib import Path

from course_grid import build_grid, relocate_grid
from course_inspect import ROM_BASE, decode_course, load_crom, road_obj, road_svg, unpack
from course_layout import TYPE as COMPOSED_LAYOUT, heading_at, inspect_native_quads, normal_at, point_and_jacobian, validate_layout


def validate_design(design):
    if design.get("format") != "daytona-course-design-v1" or design.get("game") != "daytona2" or design.get("course") != 1:
        raise ValueError("Only the verified Battle on the Edge beginner prototype is supported")
    warp = design["warp"]
    if warp.get("type") == COMPOSED_LAYOUT:
        validate_layout(warp)
    elif warp.get("type") != "xz-shear-sine-cubed":
        raise ValueError("Unsupported course deformation")
    else:
        for key in ("start_z", "end_z", "amplitude", "speed_factor"):
            if not isinstance(warp[key], (float, int)) or not math.isfinite(warp[key]):
                raise ValueError(f"Invalid warp value: {key}")
        if warp["end_z"] - warp["start_z"] < 100 or abs(warp["amplitude"]) > 32:
            raise ValueError("Prototype deformation exceeds the current geometry limits")
        if not 0.25 <= warp["speed_factor"] <= 1:
            raise ValueError("Invalid route speed factor")
    policy = design.get("route_speed")
    if policy is not None:
        if policy.get("type") != "curvature-braking-v1":
            raise ValueError("Unsupported route speed policy")
        for key, lower, upper in (("lateral_acceleration", 0.001, 0.1),
                                  ("braking_acceleration", 0.001, 0.05), ("minimum_speed", 0.1, 1.0)):
            value = policy.get(key)
            if not isinstance(value, (int, float)) or not math.isfinite(value) or not lower <= value <= upper:
                raise ValueError(f"Invalid route speed policy: {key}")
    start = design.get("rolling_start")
    if start is not None:
        delay = start.get("extra_frames")
        if (start.get("type") != "course-scoped-delay-v1" or isinstance(delay, bool)
                or not isinstance(delay, int) or not 1 <= delay <= 1800):
            raise ValueError("Invalid course-scoped rolling start")
    pace = design.get("race_pace")
    if pace is not None:
        scale = pace.get("scale")
        if (pace.get("type") != "beginner-lap-budget-v1" or isinstance(scale, bool)
                or not isinstance(scale, (int, float)) or not math.isfinite(scale) or not 1 <= scale <= 3):
            raise ValueError("Invalid authored race pace")
    if "spawn_speed" in design and design["spawn_speed"] != {"type": "native-route-cap-v1"}:
        raise ValueError("Invalid authored spawn-speed policy")
    if "world_props" in design and design["world_props"] != {"type": "native-world-props-v1"}:
        raise ValueError("Invalid authored world-prop policy")
    if "local_props" in design and design["local_props"] != {"type": "native-rigid-props-v1"}:
        raise ValueError("Invalid authored local-prop policy")
    if "animated_meshes" in design and (design["animated_meshes"] != {"type": "native-local-mesh-warp-v1"}
                                        or design.get("local_props") != {"type": "native-rigid-props-v1"}):
        raise ValueError("Invalid authored animated-mesh policy or missing local placements")
    if "wrecks" in design and design["wrecks"] != {"type": "native-surface-wrecks-v1"}:
        raise ValueError("Invalid authored wreck policy")
    if "ai_corner_zones" in design:
        from course_ai_zones import validate_zones
        validate_zones(design["ai_corner_zones"])
    if "landmarks" in design:
        from course_landmarks import validate_landmarks
        validate_landmarks(design["landmarks"])


def deformation(position_z, warp):
    if warp.get("type") == COMPOSED_LAYOUT:
        raise ValueError("Composed layouts require the complete XYZ position, not a Z-only deformation")
    progress = (position_z - warp["start_z"]) / (warp["end_z"] - warp["start_z"])
    if not 0 < progress < 1:
        return 0.0, 0.0, 1.0
    angle = 2 * math.pi * progress
    sine, cosine = math.sin(angle), math.cos(angle)
    displacement = warp["amplitude"] * sine ** 3
    derivative = warp["amplitude"] * 3 * sine ** 2 * cosine * 2 * math.pi / (warp["end_z"] - warp["start_z"])
    speed = 1 - (1 - warp["speed_factor"]) * math.sin(math.pi * progress) ** 2
    return displacement, derivative, speed


def transform_point(point, warp):
    if warp.get("type") == COMPOSED_LAYOUT:
        mapped, _ = point_and_jacobian(point, warp)
        return list(struct.unpack(">3f", struct.pack(">3f", *mapped)))
    displacement, _, _ = deformation(point[2], warp)
    return list(struct.unpack(">3f", struct.pack(">3f", point[0] + displacement, point[1], point[2])))


def transform_normal(normal, position, warp):
    if warp.get("type") == COMPOSED_LAYOUT:
        return normal_at(normal, position, warp)
    position_z = position[2] if isinstance(position, (list, tuple)) else position
    _, derivative, _ = deformation(position_z, warp)
    if derivative == 0:
        return list(normal)
    transformed = [normal[0], normal[1], normal[2] - derivative * normal[0]]
    length = math.sqrt(sum(value * value for value in transformed))
    if length < 0.000001:
        raise ValueError("Cannot transform a zero surface normal")
    return [value / length for value in transformed]


def transform_heading(heading, position, warp):
    if warp.get("type") == COMPOSED_LAYOUT:
        return heading_at(heading, position, warp)
    position_z = position[2] if isinstance(position, (list, tuple)) else position
    _, derivative, _ = deformation(position_z, warp)
    if derivative == 0:
        return heading
    angle = heading * (2 * math.pi / 65536)
    transformed = math.atan2(math.sin(angle) + derivative * math.cos(angle), math.cos(angle))
    return round(transformed * (65536 / (2 * math.pi))) & 65535


def decode_routes(data, course):
    table = unpack(data, ">16I", course["table_offsets"][1])
    routes = []
    for lane in range(8):
        pointer, count = table[lane * 2:lane * 2 + 2]
        if count != course["segment_count"]:
            raise ValueError("Unsupported route point count")
        offset = pointer - ROM_BASE
        points = []
        for index in range(count + 8):
            values = unpack(data, ">4f6H", offset + index * 28)
            if values[-1] >= len(course["surfaces"]):
                raise ValueError("Route references an invalid surface")
            points.append({"position": list(values[:3]), "speed": values[3], "fields": list(values[4:])})
        for index in range(8):
            if points[count + index]["position"] != points[index]["position"]:
                raise ValueError("Route look-ahead coordinates do not wrap")
        routes.append({"offset": offset, "count": count, "points": points})
    return routes


def route_speed_envelope(route, warp, policy=None):
    points = route["points"]
    count = route["count"]
    speeds = [point["speed"] * (warp["speed_factor"] if warp.get("type") == COMPOSED_LAYOUT
                               else deformation(point["position"][2], warp)[2]) for point in points]
    if policy is None:
        return speeds
    original = [point["position"] for point in points[:count]]
    transformed = [transform_point(point, warp) for point in original]

    def curvature(vertices, index):
        before, current, after = vertices[(index - 1) % count], vertices[index], vertices[(index + 1) % count]
        first = [current[axis] - before[axis] for axis in (0, 2)]
        second = [after[axis] - current[axis] for axis in (0, 2)]
        denominator = math.hypot(*first) * math.hypot(*second) * math.hypot(after[0] - before[0], after[2] - before[2])
        if denominator < 1e-8:
            raise ValueError("Degenerate route cannot support a curvature speed envelope")
        return 2 * abs(first[0] * second[1] - first[1] * second[0]) / denominator

    limits = [math.inf] * count
    for index in range(count):
        custom_curve = curvature(transformed, index)
        if custom_curve > curvature(original, index) + 0.001:
            limits[index] = max(policy["minimum_speed"], math.sqrt(policy["lateral_acceleration"] / custom_curve))
    distances = [math.dist(transformed[index], transformed[(index + 1) % count]) for index in range(count)]
    for index in range(count * 2 - 1, -1, -1):
        current, following = index % count, (index + 1) % count
        limit = math.sqrt(limits[following] ** 2 + 2 * policy["braking_acceleration"] * distances[current])
        limits[current] = min(limits[current], limit)
    for index in range(count):
        speeds[index] = min(speeds[index], limits[index])
    for index in range(count, len(points)):
        speeds[index] = min(speeds[index], limits[index - count])
    return speeds


def compile_course(data, design):
    validate_design(design)
    course = decode_course(data, design["game"], design["course"])
    routes = decode_routes(data, course)
    warp = design["warp"]
    offsets = course["table_offsets"]
    compiled = bytearray(data)
    modified = copy.deepcopy(course)
    seam_positions, seam_report = {}, None
    if warp.get("type") == COMPOSED_LAYOUT:
        from course_seams import conform_vertices
        seam_positions, seam_report = conform_vertices([surface["vertices"] for surface in course["surfaces"]],
                                                       lambda point: transform_point(point, warp))

    def mapped_point(point):
        return seam_positions[tuple(point)] if tuple(point) in seam_positions else transform_point(point, warp)

    for index, quad in enumerate(course["ribbon"]):
        transformed = [mapped_point(point) for point in quad]
        modified["ribbon"][index] = transformed
        struct.pack_into(">12f", compiled, offsets[12] + index * 64,
                         *[value for point in transformed for value in point])
    for index, surface in enumerate(course["surfaces"]):
        transformed = [mapped_point(point) for point in surface["vertices"]]
        modified["surfaces"][index]["vertices"] = transformed
        if transformed == surface["vertices"]:
            continue
        coordinates = [value for point in transformed for value in (point[0], point[2])]
        coordinates += [point[1] for point in transformed]
        coordinates += [sum(point[axis] for point in transformed) / 4 for axis in range(3)]
        struct.pack_into(">15f", compiled, offsets[8] + index * 64, *coordinates)
        struct.pack_into(">H", compiled, offsets[8] + index * 64 + 62,
                         transform_heading(surface["tag"], surface["center"], warp))
        normals = [transform_normal(normal, point, warp)
                   for normal, point in zip(surface["normals"], surface["vertices"])]
        struct.pack_into(">12f", compiled, offsets[9] + index * 48,
                         *[value for normal in normals for value in normal])
    for route in routes:
        speeds = route_speed_envelope(route, warp, design.get("route_speed"))
        for index, point in enumerate(route["points"]):
            position = transform_point(point["position"], warp)
            struct.pack_into(">4f", compiled, route["offset"] + index * 28,
                             *position, speeds[index])
    for pointer in unpack(data, ">8I", offsets[13]):
        for index in range(course["segment_count"]):
            address = pointer - ROM_BASE + index * 8
            position_x, position_z = unpack(data, ">2f", address)
            if warp.get("type") == COMPOSED_LAYOUT:
                from course_seams import map_lane
                position = map_lane([position_x, position_z], course["ribbon"][index], modified["ribbon"][index])
            else:
                position = transform_point([position_x, 0, position_z], warp)
            struct.pack_into(">2f", compiled, address, position[0], position[2])
    index_bytes, record_bytes = build_grid(modified["surfaces"], course["grid"])
    if offsets[6] != offsets[7] or len(index_bytes) != offsets[6] - offsets[5]:
        raise ValueError("Unsupported spatial table placement")
    capacity = offsets[8] - offsets[7]
    relocation = None
    if len(record_bytes) > capacity:
        if warp.get("type") != COMPOSED_LAYOUT:
            raise ValueError(f"Rebuilt spatial table needs {len(record_bytes)} bytes; capacity is {capacity}")
        compiled, relocation = relocate_grid(compiled, course["directory_offset"], index_bytes, record_bytes)
        capacity = relocation["arena_end"] - relocation["records_offset"]
    else:
        compiled[offsets[5]:offsets[6]] = index_bytes
        compiled[offsets[7]:offsets[8]] = record_bytes + bytes(capacity - len(record_bytes))
    result = decode_course(compiled, design["game"], design["course"])
    if warp.get("type") == COMPOSED_LAYOUT:
        inspect_native_quads(course["ribbon"], result["ribbon"])
        inspect_native_quads([surface["vertices"] for surface in course["surfaces"]],
                             [surface["vertices"] for surface in result["surfaces"]])
    decode_routes(compiled, result)
    if compiled[0x600000:] != data[0x600000:]:
        raise ValueError("Course compiler unexpectedly touched game code")
    start_report = None
    if design.get("rolling_start"):
        from course_start import extend_course_start
        compiled, start_report = extend_course_start(compiled, design["rolling_start"]["extra_frames"])
    pace_report = None
    if design.get("race_pace"):
        from course_race import scale_lap_budget
        compiled, pace_report = scale_lap_budget(compiled, design["race_pace"]["scale"])
    spawn_report = None
    if design.get("spawn_speed"):
        from course_spawn import cap_spawn_speed
        compiled, spawn_report = cap_spawn_speed(compiled)
    local_report = None
    if design.get("local_props"):
        from course_local_props import compile_local_props
        compiled, local_report = compile_local_props(data, compiled, design)
    wreck_report = None
    if design.get("wrecks"):
        from course_wrecks import compile_wrecks
        compiled, wreck_report = compile_wrecks(data, compiled, design)
    zones_report = None
    if design.get("ai_corner_zones"):
        from course_ai_zones import compile_ai_zones
        compiled, zones_report = compile_ai_zones(data, compiled, design)
    result["status"] = "EXPERIMENTAL custom collision/routes; visible scenery NOT updated; NOT playable yet"
    result["course_name"] = design.get("name", "composed-layout-prototype") if warp.get("type") == COMPOSED_LAYOUT else "switchback-prototype"
    report = {
        "status": result["status"], "design": design,
        "original_crom_sha256": hashlib.sha256(data).hexdigest(),
        "compiled_crom_sha256": hashlib.sha256(compiled).hexdigest(),
        "changed_bytes": sum(first != second for first, second in zip(data, compiled)),
        "grid_record_bytes": len(record_bytes), "grid_capacity": capacity,
        "native_route_points_including_guards": sum(len(route["points"]) for route in routes),
        "native_surface_headings_changed": sum(first["tag"] != second["tag"]
                                               for first, second in zip(course["surfaces"], result["surfaces"])),
        "rolling_start": start_report,
        "race_pace": pace_report,
        "spawn_speed": spawn_report,
        "local_props": local_report,
        "wrecks": wreck_report,
        "ai_corner_zones": zones_report,
        "unverified": ["visible mesh alignment", "AI driving", "spawn and reset behavior",
                       "checkpoint/lap behavior", "recorded route orientation fields", "full-lap playability"],
    }
    if relocation is not None:
        report["grid_relocation"] = relocation
    if seam_report is not None:
        report["collision_seams"] = seam_report
        report["lane_mapping"] = {"type": "native-ribbon-interior-v1", "parameter_edge_inset": 0.0001}
    return bytes(compiled), result, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    design = json.loads(args.design.read_text())
    data = load_crom(args.source, "daytona2")
    compiled, course, report = compile_course(data, design)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "crom.bin").write_bytes(compiled)
    (args.output / "course.json").write_text(json.dumps(course, indent=2, allow_nan=False) + "\n")
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    (args.output / "road.obj").write_text(road_obj(course))
    preview = road_svg(course).replace("Original ROM road ribbon — inspection, NOT a new playable course",
                                     "CUSTOM GEOMETRY PROTOTYPE — not installed or playable yet")
    (args.output / "road.svg").write_text(preview)
    print(f"Compiled {report['changed_bytes']} changed CROM bytes; no ROM archive or emulator was modified.")
    print(report["status"])


if __name__ == "__main__":
    main()
