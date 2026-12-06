"""Original clock-square mesh inspired by Belém's Praça do Relógio.

Reference: https://www.monumentosdebelem.ufpa.br/index.php/monumento/relogio
"""

import math


IRON = (79, 91, 94)
TRIM = (162, 166, 157)
CREAM = (236, 226, 190)
HANDS = (39, 49, 51)


def _ring(scene, center_x, center_z, bottom, top, lower_radius, upper_radius, color,
          sides=8):
    for index in range(sides):
        angle = math.tau * index / sides + math.pi / sides
        following = math.tau * (index + 1) / sides + math.pi / sides
        scene.polygon(((center_x + lower_radius * math.cos(angle), bottom,
                        center_z + lower_radius * math.sin(angle)),
                       (center_x + upper_radius * math.cos(angle), top,
                        center_z + upper_radius * math.sin(angle)),
                       (center_x + upper_radius * math.cos(following), top,
                        center_z + upper_radius * math.sin(following)),
                       (center_x + lower_radius * math.cos(following), bottom,
                        center_z + lower_radius * math.sin(following))), color)


def _face(scene, axis, side, distance, outline, color):
    positions = [((side * distance, height, lateral) if axis == 0
                  else (lateral, height, side * distance)) for lateral, height in outline]
    if (axis == 0 and side == 1) or (axis == 2 and side == -1):
        positions.reverse()
    scene.polygon(positions, color)


def _stroke(scene, axis, side, distance, start, end, thickness, color):
    lateral_delta, height_delta = end[0] - start[0], end[1] - start[1]
    scale = thickness / (2 * math.hypot(lateral_delta, height_delta))
    lateral_offset, height_offset = -height_delta * scale, lateral_delta * scale
    _face(scene, axis, side, distance,
          ((start[0] + lateral_offset, start[1] + height_offset),
           (end[0] + lateral_offset, end[1] + height_offset),
           (end[0] - lateral_offset, end[1] - height_offset),
           (start[0] - lateral_offset, start[1] - height_offset)), color)


def _dial(scene, axis, side):
    center_y = 9.83
    segments = 16
    for index in range(segments):
        angle = math.tau * index / segments
        following = math.tau * (index + 1) / segments
        inner_a = (0.66 * math.cos(angle), center_y + 0.66 * math.sin(angle))
        inner_b = (0.66 * math.cos(following), center_y + 0.66 * math.sin(following))
        outer_a = (0.82 * math.cos(angle), center_y + 0.82 * math.sin(angle))
        outer_b = (0.82 * math.cos(following), center_y + 0.82 * math.sin(following))
        _face(scene, axis, side, 1.33, (inner_a, outer_a, outer_b, inner_b), TRIM)
        _face(scene, axis, side, 1.39, ((0, center_y), inner_a, inner_b), CREAM)
        tick_a = (0.55 * math.cos(angle), center_y + 0.55 * math.sin(angle))
        tick_b = (0.63 * math.cos(angle), center_y + 0.63 * math.sin(angle))
        _stroke(scene, axis, side, 1.43, tick_a, tick_b, 0.035, HANDS)
    _stroke(scene, axis, side, 1.49, (0, center_y), (-0.31, center_y + 0.23),
            0.075, HANDS)
    _stroke(scene, axis, side, 1.50, (0, center_y), (0.36, center_y + 0.39),
            0.055, HANDS)


def _lamp(scene, center_x, center_z):
    _ring(scene, center_x, center_z, 0.13, 0.45, 0.28, 0.18, IRON, 6)
    _ring(scene, center_x, center_z, 0.45, 3.75, 0.11, 0.08, IRON, 6)
    _ring(scene, center_x, center_z, 3.75, 4.35, 0.23, 0.23, CREAM, 6)
    _ring(scene, center_x, center_z, 4.35, 4.62, 0.34, 0.08, IRON, 6)
    scene.box(center_x - 0.28, center_x + 0.28, 3.75, 3.85,
              center_z - 0.28, center_z + 0.28, TRIM)


def clock_square(scene):
    """Append a local-origin, 12 m iron clock tower and 22 m stone square."""
    first = len(scene.polygons)
    scene.box(-11, 11, 0, 0.12, -11, 11, (171, 168, 153))
    for row in range(4):
        for column in range(4):
            left = -10.8 + column * 5.4
            near = -10.8 + row * 5.4
            color = (193, 189, 171) if (row + column) % 2 else (181, 178, 162)
            scene.polygon(((left, 0.13, near), (left, 0.13, near + 5.2),
                           (left + 5.2, 0.13, near + 5.2),
                           (left + 5.2, 0.13, near)), color)

    _ring(scene, 0, 0, 0.14, 0.56, 2.35, 2.13, (71, 77, 77))
    _ring(scene, 0, 0, 0.56, 0.86, 2.13, 1.83, (107, 112, 107))
    _ring(scene, 0, 0, 0.86, 2.5, 1.83, 1.19, TRIM)
    _ring(scene, 0, 0, 2.5, 2.72, 1.28, 0.96, IRON)
    _ring(scene, 0, 0, 2.72, 8.52, 0.76, 0.66, IRON)
    _ring(scene, 0, 0, 8.52, 8.8, 0.9, 1.24, TRIM)
    scene.box(-1.25, 1.25, 8.8, 10.9, -1.25, 1.25, IRON)

    for axis in (0, 2):
        for side in (-1, 1):
            for lateral in (-0.42, 0.42):
                _stroke(scene, axis, side, 0.78, (lateral, 3.05),
                        (lateral * 0.82, 8.24), 0.075, TRIM)
            for bottom in (3.1, 4.65, 6.2):
                _stroke(scene, axis, side, 0.81, (-0.38, bottom),
                        (0.38, bottom + 1.5), 0.08, (135, 143, 140))
                _stroke(scene, axis, side, 0.82, (0.38, bottom),
                        (-0.38, bottom + 1.5), 0.08, (135, 143, 140))
            _dial(scene, axis, side)

    _ring(scene, 0, 0, 10.9, 11.19, 1.35, 1.14, TRIM)
    _ring(scene, 0, 0, 11.19, 11.58, 1.14, 0.56, IRON)
    _ring(scene, 0, 0, 11.58, 11.83, 0.34, 0.12, TRIM)
    _ring(scene, 0, 0, 11.83, 12, 0.1, 0, IRON)

    for center_x in (-9.5, 9.5):
        for center_z in (-9.5, 9.5):
            _lamp(scene, center_x, center_z)
    scene.finish("clock_square", "Praça do Relógio iron clock and stone square", first)
