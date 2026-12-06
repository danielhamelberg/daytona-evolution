"""Editable, invertible two-axis course layouts using composed smooth shears."""

import math


TYPE = "xz-composed-splines-v1"


def validate_layout(layout):
    if (not isinstance(layout, dict) or set(layout) - {"height_scale"} != {"type", "x_by_z", "z_by_x", "speed_factor"}
            or layout["type"] != TYPE):
        raise ValueError("Invalid composed course-layout fields")
    height_scale = layout.get("height_scale", 1)
    if (isinstance(height_scale, bool) or not isinstance(height_scale, (int, float))
            or not math.isfinite(height_scale) or not 0.125 <= height_scale <= 1):
        raise ValueError("Invalid city height scale")
    speed = layout["speed_factor"]
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not math.isfinite(speed) or not 0.25 <= speed <= 1:
        raise ValueError("Invalid composed layout speed factor")
    for axis in ("x_by_z", "z_by_x"):
        knots = layout[axis]
        if not isinstance(knots, list) or not 2 <= len(knots) <= 32:
            raise ValueError("A layout axis needs 2 to 32 ordered control points")
        for knot in knots:
            if (not isinstance(knot, list) or len(knot) != 2
                    or any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in knot)
                    or not -512 <= knot[0] <= 512 or abs(knot[1]) > 128):
                raise ValueError("Invalid layout control point")
        if knots[0][1] != 0 or knots[-1][1] != 0 or any(second[0] - first[0] < 16 for first, second in zip(knots, knots[1:])):
            raise ValueError("Layout endpoints must return to zero and controls must be at least 16 units apart")


def curve(coordinate, knots):
    if not math.isfinite(coordinate):
        raise ValueError("Non-finite layout coordinate")
    if coordinate <= knots[0][0] or coordinate >= knots[-1][0]:
        return 0.0, 0.0
    for first, second in zip(knots, knots[1:]):
        if coordinate <= second[0]:
            span = second[0] - first[0]
            progress = (coordinate - first[0]) / span
            blend = progress ** 3 * (10 + progress * (-15 + 6 * progress))
            derivative = 30 * progress ** 2 * (1 - progress) ** 2 / span
            delta = second[1] - first[1]
            return first[1] + delta * blend, delta * derivative
    raise ValueError("Layout control points do not bracket the coordinate")


def point_and_jacobian(position, layout):
    if not isinstance(position, (list, tuple)) or len(position) != 3 or not all(map(math.isfinite, position)):
        raise ValueError("Composed layouts need a finite XYZ position")
    height_scale = layout.get("height_scale", 1)
    if height_scale != 1 and abs(position[1]) > 512:
        raise ValueError("City height exceeds the bounded native transform")
    displacement_x, derivative_x = curve(position[2], layout["x_by_z"])
    mapped_x = position[0] + displacement_x
    displacement_z, derivative_z = curve(mapped_x, layout["z_by_x"])
    return ([mapped_x, position[1] * height_scale, position[2] + displacement_z],
            ((1.0, derivative_x), (derivative_z, 1 + derivative_x * derivative_z)))


def inverse_point(position, layout):
    if not isinstance(position, (list, tuple)) or len(position) != 3 or not all(map(math.isfinite, position)):
        raise ValueError("Composed layouts need a finite XYZ position")
    original_z = position[2] - curve(position[0], layout["z_by_x"])[0]
    original_x = position[0] - curve(original_z, layout["x_by_z"])[0]
    return [original_x, position[1] / layout.get("height_scale", 1), original_z]


def normal_at(normal, position, layout):
    _, jacobian = point_and_jacobian(position, layout)
    if jacobian == ((1.0, 0.0), (0.0, 1.0)) and layout.get("height_scale", 1) == 1:
        return list(normal)
    transformed = [jacobian[1][1] * normal[0] - jacobian[1][0] * normal[2], normal[1] / layout.get("height_scale", 1),
                   -jacobian[0][1] * normal[0] + jacobian[0][0] * normal[2]]
    length = math.sqrt(sum(value * value for value in transformed))
    if not math.isfinite(length) or length < 1e-6:
        raise ValueError("Cannot transform a zero or non-finite layout normal")
    return [value / length for value in transformed]


def heading_at(heading, position, layout):
    _, jacobian = point_and_jacobian(position, layout)
    if jacobian == ((1.0, 0.0), (0.0, 1.0)):
        return heading
    angle = heading * math.tau / 65536
    direction_x, direction_z = math.sin(angle), math.cos(angle)
    mapped_x = jacobian[0][0] * direction_x + jacobian[0][1] * direction_z
    mapped_z = jacobian[1][0] * direction_x + jacobian[1][1] * direction_z
    return round(math.atan2(mapped_x, mapped_z) * 65536 / math.tau) & 65535


def displacement_bound(layout):
    if layout.get("type") != TYPE:
        return abs(layout["amplitude"])
    return math.hypot(*(max(abs(knot[1]) for knot in layout[axis]) for axis in ("x_by_z", "z_by_x")),
                      512 * (1 - layout.get("height_scale", 1)))


def inspect_native_quads(original, changed):
    def turns(quad):
        result = []
        for index in range(4):
            first, second, third = [quad[(index + offset) % 4] for offset in range(3)]
            result.append((second[0] - first[0]) * (third[2] - second[2])
                          - (second[2] - first[2]) * (third[0] - second[0]))
        return result

    if len(original) != len(changed):
        raise ValueError("Layout changed the number of native quads")
    for index, (before, after) in enumerate(zip(original, changed)):
        for source_turn, target_turn in zip(turns(before), turns(after)):
            if abs(source_turn) > 1e-6 and source_turn * target_turn <= 0:
                raise ValueError(f"Layout reverses a native quad corner: {index}")
        for corner in range(4):
            following = (corner + 1) % 4
            if math.dist(before[corner], before[following]) > 1e-6 and math.dist(after[corner], after[following]) < 1e-6:
                raise ValueError(f"Layout collapses a native quad edge: {index}")
