"""Deterministic adaptive source-space triangles for composed native course layouts."""

import math

from course_layout import curve, point_and_jacobian


def blend(vertices, weights):
    return {key: [sum(weight * vertex[key][axis] for vertex, weight in zip(vertices, weights))
                  for axis in range(len(vertices[0][key]))] for key in ("position", "aux", "uv")}


def affected(positions, layout):
    minimum_z, maximum_z = min(point[2] for point in positions), max(point[2] for point in positions)
    if any((first[1] or second[1]) and minimum_z <= second[0] and maximum_z >= first[0]
           for first, second in zip(layout["x_by_z"], layout["x_by_z"][1:])):
        return True
    minimum_x, maximum_x = min(point[0] for point in positions), max(point[0] for point in positions)
    return any((first[1] or second[1]) and minimum_x <= second[0] and maximum_x >= first[0]
               for first, second in zip(layout["z_by_x"], layout["z_by_x"][1:]))


def alias_span(first, second, layout):
    minimum_z, maximum_z = sorted((first[2], second[2]))
    controls = layout["x_by_z"]
    displacement = [curve(coordinate, controls)[0] for coordinate in (minimum_z, maximum_z)]
    displacement.extend(value for coordinate, value in controls if minimum_z <= coordinate <= maximum_z)
    minimum_x = min(first[0], second[0]) + min(displacement)
    maximum_x = max(first[0], second[0]) + max(displacement)

    def nonlinear_span(minimum, maximum, knots):
        return maximum - minimum if any(start[1] != end[1] and minimum < end[0] and maximum > start[0]
                                        for start, end in zip(knots, knots[1:])) else 0

    return max(nonlinear_span(minimum_z, maximum_z, controls), nonlinear_span(minimum_x, maximum_x, layout["z_by_x"]))


def subdivide_composed(vertices, layout, tolerance=0.05, maximum_edge=16.0):
    if (len(vertices) not in (3, 4) or not math.isfinite(tolerance) or tolerance <= 0
            or not math.isfinite(maximum_edge) or maximum_edge <= 0):
        raise ValueError("Invalid composed-layout tessellation parameters")
    mapped_cache = {}

    def mapped(position):
        key = tuple(position)
        if key not in mapped_cache:
            mapped_cache[key] = point_and_jacobian(position, layout)[0]
        return mapped_cache[key]

    def error(points, weights):
        position = [sum(weight * point[axis] for point, weight in zip(points, weights)) for axis in range(3)]
        actual = mapped(position)
        linear = [sum(weight * mapped(point)[axis] for point, weight in zip(points, weights)) for axis in range(3)]
        return math.dist(actual, linear)

    pieces = []

    def visit(triangle, depth):
        positions = [vertex["position"] for vertex in triangle]
        directions = [[positions[index][axis] - positions[0][axis] for axis in range(3)] for index in (1, 2)]
        cross = [directions[0][(axis + 1) % 3] * directions[1][(axis + 2) % 3]
                 - directions[0][(axis + 2) % 3] * directions[1][(axis + 1) % 3] for axis in range(3)]
        scale = max(sum(value * value for value in direction) for direction in directions)
        if math.sqrt(sum(value * value for value in cross)) <= scale * 1e-12:
            pieces.append([triangle[0], triangle[0], triangle[2]])
            return
        if depth > 64 or len(pieces) > 50000:
            raise ValueError(f"Composed-layout tessellation exceeds its refinement limit: depth={depth}, pieces={len(pieces)}, "
                             f"triangle={[vertex['position'] for vertex in triangle]}")
        if not affected(positions, layout):
            pieces.append(triangle)
            return
        scores = []
        for index in range(3):
            first, second = positions[index], positions[(index + 1) % 3]
            edge_error = max(error([first, second], [1 - fraction, fraction]) for fraction in (0.25, 0.5, 0.75))
            length = alias_span(first, second, layout)
            scores.append(max(edge_error / (tolerance / 2), length / maximum_edge))
        violating = [index for index in range(3) if scores[index] > 1]
        if violating:
            worst = max(violating, key=lambda index: (math.dist(positions[index], positions[(index + 1) % 3]),
                                                       tuple(sorted((tuple(positions[index]), tuple(positions[(index + 1) % 3]))))))
            first, second, opposite = [triangle[(worst + offset) % 3] for offset in range(3)]
            middle = blend([first, second], [0.5, 0.5])
            visit([first, middle, opposite], depth + 1)
            visit([middle, second, opposite], depth + 1)
            return
        probes = [[1 / 3] * 3, [0.6, 0.2, 0.2], [0.2, 0.6, 0.2], [0.2, 0.2, 0.6]]
        if max(error(positions, weights) for weights in probes) > tolerance:
            center = blend(triangle, [1 / 3] * 3)
            for index in range(3):
                visit([triangle[index], triangle[(index + 1) % 3], center], depth + 1)
            return
        pieces.append(triangle)

    for index in range(1, len(vertices) - 1):
        visit([vertices[0], vertices[index], vertices[index + 1]], 0)
    return pieces
