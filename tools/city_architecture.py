"""Original architectural meshes for Belém's native city course."""

import math


def _wall_polygon(scene, axis, fixed, side, outline, color):
    positions = [(fixed, height, lateral) if axis == 0 else (lateral, height, fixed)
                 for lateral, height in outline]
    first, second, third = positions[:3]
    if axis == 0:
        normal = ((second[1] - first[1]) * (third[2] - first[2])
                  - (second[2] - first[2]) * (third[1] - first[1]))
    else:
        normal = ((second[0] - first[0]) * (third[1] - first[1])
                  - (second[1] - first[1]) * (third[0] - first[0]))
    scene.polygon(positions if normal * side > 0 else positions[::-1], color)


def _band(scene, axis, fixed, side, start, end, thickness, color):
    lateral_delta, height_delta = end[0] - start[0], end[1] - start[1]
    scale = thickness / (2 * math.hypot(lateral_delta, height_delta))
    lateral_offset, height_offset = -height_delta * scale, lateral_delta * scale
    _wall_polygon(scene, axis, fixed, side,
                  ((start[0] + lateral_offset, start[1] + height_offset),
                   (end[0] + lateral_offset, end[1] + height_offset),
                   (end[0] - lateral_offset, end[1] - height_offset),
                   (start[0] - lateral_offset, start[1] - height_offset)), color)


def _arch_bays(scene, axis, side, fixed, start, end, count):
    bay_width = (end - start) / count
    surface = fixed + side * 0.07
    trim_surface = fixed + side * 0.11
    brace_surface = fixed + side * 0.13
    radius = 2.55
    arch_base = 5.75
    for index in range(count):
        center = start + (index + 0.5) * bay_width
        _wall_polygon(scene, axis, surface, side,
                      ((center - radius, 1.15), (center - radius, arch_base),
                       (center + radius, arch_base), (center + radius, 1.15)), (35, 67, 76))
        _wall_polygon(scene, axis, trim_surface, side,
                      ((center - radius - 0.36, 0.85), (center - radius, 0.85),
                       (center - radius, arch_base), (center - radius - 0.36, arch_base)),
                      (209, 218, 204))
        _wall_polygon(scene, axis, trim_surface, side,
                      ((center + radius, 0.85), (center + radius + 0.36, 0.85),
                       (center + radius + 0.36, arch_base), (center + radius, arch_base)),
                      (209, 218, 204))
        for segment in range(8):
            angle_a = math.pi * segment / 8
            angle_b = math.pi * (segment + 1) / 8
            inner_a = (center + radius * math.cos(angle_a),
                       arch_base + radius * math.sin(angle_a))
            inner_b = (center + radius * math.cos(angle_b),
                       arch_base + radius * math.sin(angle_b))
            outer_a = (center + (radius + 0.38) * math.cos(angle_a),
                       arch_base + (radius + 0.38) * math.sin(angle_a))
            outer_b = (center + (radius + 0.38) * math.cos(angle_b),
                       arch_base + (radius + 0.38) * math.sin(angle_b))
            _wall_polygon(scene, axis, surface, side,
                          ((center, arch_base), inner_a, inner_b), (35, 67, 76))
            _wall_polygon(scene, axis, trim_surface, side,
                          (inner_a, outer_a, outer_b, inner_b),
                          (207, 220, 207) if segment % 2 else (168, 193, 191))
        _band(scene, axis, brace_surface, side,
              (center - radius + 0.4, 1.4), (center + radius - 0.4, 5.4),
              0.13, (105, 154, 165))
        _band(scene, axis, brace_surface, side,
              (center + radius - 0.4, 1.4), (center - radius + 0.4, 5.4),
              0.13, (105, 154, 165))
        _wall_polygon(scene, axis, trim_surface, side,
                      ((center - bay_width / 2 + 0.12, 0.6),
                       (center - bay_width / 2 + 0.12, 10.6),
                       (center - bay_width / 2 + 0.42, 10.6),
                       (center - bay_width / 2 + 0.42, 0.6)), (171, 196, 194))


def _tower(scene, center_x, center_z, number):
    first = len(scene.polygons)
    radius = 3.05
    corners = [(center_x + radius * math.cos(math.pi / 8 + index * math.tau / 8),
                center_z + radius * math.sin(math.pi / 8 + index * math.tau / 8))
               for index in range(8)]
    for index, corner in enumerate(corners):
        following = corners[(index + 1) % 8]
        wall_color = (64, 139, 162) if index % 2 else (89, 160, 177)
        scene.polygon(((corner[0], 0, corner[1]), (corner[0], 17, corner[1]),
                       (following[0], 17, following[1]), (following[0], 0, following[1])), wall_color)
        scene.polygon(((corner[0], 17, corner[1]), (center_x, 26, center_z),
                       (following[0], 17, following[1])),
                      (43, 102, 139) if index % 2 else (64, 125, 153))
        band_scale = (radius + 0.025) / radius
        band_corner = (center_x + (corner[0] - center_x) * band_scale,
                       center_z + (corner[1] - center_z) * band_scale)
        band_following = (center_x + (following[0] - center_x) * band_scale,
                          center_z + (following[1] - center_z) * band_scale)
        for bottom, top in ((4.1, 4.55), (13.7, 14.15), (16.4, 17)):
            scene.polygon(((band_corner[0], bottom, band_corner[1]),
                           (band_corner[0], top, band_corner[1]),
                           (band_following[0], top, band_following[1]),
                           (band_following[0], bottom, band_following[1])),
                          (185, 210, 204))
        window_start = 0.37
        window_end = 0.63
        first_x = corner[0] + (following[0] - corner[0]) * window_start
        first_z = corner[1] + (following[1] - corner[1]) * window_start
        last_x = corner[0] + (following[0] - corner[0]) * window_end
        last_z = corner[1] + (following[1] - corner[1]) * window_end
        outward_x = (first_x + last_x) / 2 - center_x
        outward_z = (first_z + last_z) / 2 - center_z
        distance = math.hypot(outward_x, outward_z)
        offset_x, offset_z = outward_x * 0.08 / distance, outward_z * 0.08 / distance
        scene.polygon(((first_x + offset_x, 8, first_z + offset_z),
                       (first_x + offset_x, 12.8, first_z + offset_z),
                       (last_x + offset_x, 12.8, last_z + offset_z),
                       (last_x + offset_x, 8, last_z + offset_z)), (34, 69, 82))
        bar_offset_x = outward_x * 0.1 / distance
        bar_offset_z = outward_z * 0.1 / distance
        scene.polygon(((first_x + bar_offset_x, 10.3, first_z + bar_offset_z),
                       (first_x + bar_offset_x, 10.48, first_z + bar_offset_z),
                       (last_x + bar_offset_x, 10.48, last_z + bar_offset_z),
                       (last_x + bar_offset_x, 10.3, last_z + bar_offset_z)), (190, 213, 203))
    scene.finish("market_tower", f"Ver-o-Peso blue spire {number}", first)


def market(scene):
    first = len(scene.polygons)
    scene.box(-20.5, 20.5, 0, 11, -27.5, 27.5, (102, 155, 164))
    scene.box(-21, 21, 0, 0.7, -28, 28, (182, 199, 183))
    scene.box(-21, 21, 10.3, 11, -28, 28, (202, 215, 199))
    scene.roof(-21, 21, 11, 6, -28, 28, (161, 82, 61))
    for index in range(20):
        position_z = -26.5 + index * 53 / 19
        color = (133, 68, 54) if index % 2 else (188, 104, 70)
        ridge_edge = 0.3
        ridge_height = 11 + 6 * (1 - ridge_edge / 21) + 0.025
        scene.polygon(((-21, 11.025, position_z + 0.13),
                       (-ridge_edge, ridge_height, position_z + 0.13),
                       (-ridge_edge, ridge_height, position_z - 0.13),
                       (-21, 11.025, position_z - 0.13)), color)
        scene.polygon(((ridge_edge, ridge_height, position_z + 0.13),
                       (21, 11.025, position_z + 0.13),
                       (21, 11.025, position_z - 0.13),
                       (ridge_edge, ridge_height, position_z - 0.13)), color)
    scene.box(-0.2, 0.2, 16.8, 17, -28, 28, (99, 64, 58))
    for side in (-1, 1):
        _arch_bays(scene, 0, side, side * 20.5, -26.5, 26.5, 7)
        _arch_bays(scene, 2, side, side * 27.5, -19.2, 19.2, 5)
    scene.finish("ver_o_peso_market", "Ver-o-Peso iron market", first)
    for number, (center_x, center_z) in enumerate(
            ((-17.5, -24.5), (17.5, -24.5), (-17.5, 24.5), (17.5, 24.5)), 1):
        _tower(scene, center_x, center_z, number)


def _window(scene, axis, side, fixed, center, bottom, balcony):
    surface = fixed + side * 0.07
    trim_surface = fixed + side * 0.1
    _wall_polygon(scene, axis, surface, side,
                  ((center - 1.05, bottom), (center - 1.05, bottom + 2.9),
                   (center + 1.05, bottom + 2.9), (center + 1.05, bottom)), (42, 70, 82))
    for edge in (-1.25, 1.11):
        _wall_polygon(scene, axis, trim_surface, side,
                      ((center + edge, bottom - 0.17), (center + edge, bottom + 3.1),
                       (center + edge + 0.14, bottom + 3.1),
                       (center + edge + 0.14, bottom - 0.17)), (232, 224, 201))
    for low, high in ((bottom - 0.19, bottom), (bottom + 2.9, bottom + 3.13)):
        _wall_polygon(scene, axis, trim_surface, side,
                      ((center - 1.25, low), (center - 1.25, high),
                       (center + 1.25, high), (center + 1.25, low)), (232, 224, 201))
    _wall_polygon(scene, axis, trim_surface, side,
                  ((center - 0.04, bottom + 0.1), (center - 0.04, bottom + 2.8),
                   (center + 0.04, bottom + 2.8), (center + 0.04, bottom + 0.1)),
                  (169, 197, 200))
    for low, high in ((center - 1.01, center - 0.68),
                      (center + 0.68, center + 1.01)):
        _wall_polygon(scene, axis, fixed + side * 0.12, side,
                      ((low, bottom + 0.13), (low, bottom + 2.77),
                       (high, bottom + 2.77), (high, bottom + 0.13)),
                      (64, 125, 158))
    if balcony:
        outer = fixed + side * 0.5
        _wall_polygon(scene, axis, outer, side,
                      ((center - 1.45, bottom - 0.3), (center - 1.45, bottom - 0.05),
                       (center + 1.45, bottom - 0.05), (center + 1.45, bottom - 0.3)),
                      (211, 200, 176))
        for lateral in (center - 1.25, center, center + 1.25):
            _wall_polygon(scene, axis, outer, side,
                          ((lateral - 0.06, bottom), (lateral - 0.06, bottom + 1.25),
                           (lateral + 0.06, bottom + 1.25), (lateral + 0.06, bottom)),
                          (57, 91, 101))
        _wall_polygon(scene, axis, outer, side,
                      ((center - 1.4, bottom + 1.18), (center - 1.4, bottom + 1.34),
                       (center + 1.4, bottom + 1.34), (center + 1.4, bottom + 1.18)),
                      (57, 91, 101))


def facade(scene, number=1):
    first = len(scene.polygons)
    palette = ((218, 182, 160), (213, 207, 173), (178, 202, 199),
               (226, 194, 153), (194, 183, 210), (227, 181, 176), (185, 206, 166))
    scene.box(-8.5, 8.5, 0, 16.8, -10, 10, palette[(number - 1) % len(palette)])
    scene.box(-9, 9, 0, 0.6, -10.5, 10.5, (221, 216, 193))
    scene.box(-9, 9, 16.25, 16.85, -10.5, 10.5, (240, 223, 195))
    scene.roof(-9, 9, 16.8, 3, -10.5, 10.5, (155, 77, 60))
    for side in (-1, 1):
        for axis, fixed, centers in ((0, side * 8.5, (-6, 0, 6)),
                                      (2, side * 10, (-5.5, 0, 5.5))):
            for floor, bottom in enumerate((2.9, 7.7, 12.5)):
                for center in centers:
                    _window(scene, axis, side, fixed, center, bottom, floor == 1)
            for row in range(2):
                for column in range(8):
                    width = 19 if axis == 0 else 17
                    lateral = -width / 2 + (column + 0.5) * width / 8
                    half = width / 19
                    _wall_polygon(scene, axis, fixed + side * 0.09, side,
                                  ((lateral - half, 0.75 + row * 0.82),
                                   (lateral - half, 1.45 + row * 0.82),
                                   (lateral + half, 1.45 + row * 0.82),
                                   (lateral + half, 0.75 + row * 0.82)),
                                  (82, 147, 183) if (row + column) % 3 else (212, 223, 209))
    scene.finish("historic_facade", "Cidade Velha azulejo facade", first)
