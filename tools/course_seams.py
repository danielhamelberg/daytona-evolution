"""Keep native collision T-junction vertices on the same transformed coarse edge."""

import math
import struct
from collections import defaultdict


def map_lane(position_xz, original_quad, changed_quad):
    from course_surface import mix, quad_weights

    weights = quad_weights(original_quad, [position_xz[0], 0, position_xz[1]], tolerance=0.00001)
    if weights is None:
        raise ValueError("Native lane lies outside its corresponding road segment")
    along = max(0.0001, min(0.9999, weights[2] + weights[3]))
    across = max(0.0001, min(0.9999, weights[1] + weights[2]))
    target_weights = [(1 - along) * (1 - across), (1 - along) * across, along * across, along * (1 - across)]
    mapped = mix(changed_quad, target_weights)
    return list(struct.unpack(">3f", struct.pack(">3f", *mapped)))


def conform_vertices(original_quads, transform, tolerance=0.002):
    if not math.isfinite(tolerance) or not 0 < tolerance <= 0.01:
        raise ValueError("Invalid native seam tolerance")
    vertices = {tuple(point) for quad in original_quads for point in quad}
    edges = set()
    for quad in original_quads:
        for first, second in zip(quad, quad[1:] + quad[:1]):
            if math.dist(first, second) > tolerance * 2:
                edges.add(tuple(sorted((tuple(first), tuple(second)))))
    cells = defaultdict(list)
    for edge in sorted(edges):
        first, second = edge
        lower = [math.floor((min(first[axis], second[axis]) - tolerance) / 16) for axis in (0, 2)]
        upper = [math.floor((max(first[axis], second[axis]) + tolerance) / 16) for axis in (0, 2)]
        for column in range(lower[0], upper[0] + 1):
            for row in range(lower[1], upper[1] + 1):
                cells[column, row].append(edge)
    constraints = {}
    for point in sorted(vertices):
        candidates = []
        for first, second in cells[math.floor(point[0] / 16), math.floor(point[2] / 16)]:
            if point in (first, second):
                continue
            direction = [end - start for start, end in zip(first, second)]
            length_squared = sum(value * value for value in direction)
            ratio = sum((value - start) * delta for value, start, delta in zip(point, first, direction)) / length_squared
            margin = tolerance * 2 / math.sqrt(length_squared)
            if not margin < ratio < 1 - margin:
                continue
            closest = [start + ratio * delta for start, delta in zip(first, direction)]
            if math.dist(point, closest) <= tolerance:
                candidates.append((length_squared, first, second, ratio))
        if candidates:
            constraints[point] = sorted(candidates, reverse=True)
    mapped, visiting = {}, set()

    def resolve(point):
        if point in mapped:
            return mapped[point]
        if point in visiting:
            raise ValueError("Cyclic native collision seam constraints")
        visiting.add(point)
        if point in constraints:
            _, first, second, ratio = constraints[point][0]
            value = [start + ratio * (end - start) for start, end in zip(resolve(first), resolve(second))]
        else:
            value = transform(point)
        mapped[point] = list(struct.unpack(">3f", struct.pack(">3f", *value)))
        visiting.remove(point)
        return mapped[point]

    for point in sorted(vertices):
        resolve(point)
    maximum_residual = 0.0
    for point, candidates in constraints.items():
        for _, first, second, ratio in candidates:
            expected = [start + ratio * (end - start) for start, end in zip(mapped[first], mapped[second])]
            residual = math.dist(mapped[point], expected)
            maximum_residual = max(maximum_residual, residual)
            if residual > tolerance * 4:
                raise ValueError("Incompatible transformed native collision seams")
    return mapped, {"native_vertices": len(vertices), "constrained_vertices": len(constraints),
                    "source_tolerance": tolerance, "maximum_constraint_residual": maximum_residual,
                    "maximum_correction": max((math.dist(mapped[point], transform(point)) for point in constraints), default=0.0)}
