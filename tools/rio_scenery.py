"""Original arcade-scale Rio coastal scenery for the native beginner ribbon."""

import math

from city_scenery import _Scenery


def _flat(scene, left, right, near, far, height, color):
    scene.polygon(((left, height, near), (left, height, far),
                   (right, height, far), (right, height, near)), color)


def _coast(scene, shore_x, surface_minimum_z, maximum_z, promenade_right):
    near = surface_minimum_z - 20
    far = maximum_z + 65
    first = len(scene.polygons)
    _flat(scene, shore_x - 1500, shore_x, surface_minimum_z - 1200, maximum_z + 1200,
          -0.04, (22, 111, 160))
    for row in range(math.ceil((far - near) / 8)):
        position_z = near + row * 8
        for column in range(3):
            position_x = shore_x - 155 + column * 48 + (row * 17 + column * 9) % 14
            _flat(scene, position_x, position_x + 14, position_z, position_z + 0.5,
                  -0.03, (73, 176, 199) if row % 3 else (144, 210, 216))
    scene.finish("atlantic_water", "Atlantic coastal water", first)

    first = len(scene.polygons)
    _flat(scene, shore_x, 1200, maximum_z + 200, maximum_z + 1200,
          -0.04, (29, 122, 169))
    scene.finish("atlantic_northern_water", "Atlantic water beyond the northern bend", first)

    first = len(scene.polygons)
    _flat(scene, shore_x, promenade_right - 14, near, maximum_z + 95, 0.025, (230, 215, 171))
    _flat(scene, shore_x, shore_x + 9, near, maximum_z + 95, 0.03, (195, 190, 160))
    _flat(scene, shore_x + 9, promenade_right - 19, near, maximum_z + 95, 0.035, (244, 224, 172))
    for row in range(math.ceil((maximum_z + 95 - near) / 13)):
        position_z = near + row * 13
        _flat(scene, shore_x + 1, shore_x + 5 + row % 3, position_z,
              position_z + 1.2, 0.045, (238, 239, 218))
    scene.finish("copacabana_sand", "Pale Copacabana sand and surf line", first)


def _promenade(scene, left, right, minimum_z, maximum_z):
    first = len(scene.polygons)
    _flat(scene, left, right, minimum_z, maximum_z, 0.08, (240, 235, 219))
    _flat(scene, left, left + 0.7, minimum_z, maximum_z, 0.09, (54, 59, 59))
    _flat(scene, right - 0.65, right, minimum_z, maximum_z, 0.09, (44, 49, 50))
    count = math.ceil((maximum_z - minimum_z) / 3)
    for index in range(count):
        near = minimum_z + index * (maximum_z - minimum_z) / count
        far = minimum_z + (index + 1) * (maximum_z - minimum_z) / count
        near_center = (left + right) / 2 + 2.6 * math.sin(near * math.tau / 32)
        far_center = (left + right) / 2 + 2.6 * math.sin(far * math.tau / 32)
        scene.polygon(((near_center - 1.65, 0.11, near), (far_center - 1.65, 0.11, far),
                       (far_center + 1.65, 0.11, far), (near_center + 1.65, 0.11, near)),
                      (26, 34, 39))
        scene.polygon(((near_center + 2.3, 0.115, near), (far_center + 2.3, 0.115, far),
                       (far_center + 2.9, 0.115, far), (near_center + 2.9, 0.115, near)),
                      (62, 68, 67))
    scene.finish("wave_promenade", "Black-and-white Copacabana wave promenade", first)


def _palm(scene, center_x, center_z, number):
    first = len(scene.polygons)
    scene.box(center_x - 0.34, center_x + 0.34, 0, 8.5,
              center_z - 0.34, center_z + 0.34, (125, 99, 66))
    for direction in range(8):
        angle = direction * math.tau / 8
        outward_x, outward_z = math.cos(angle), math.sin(angle)
        side_x, side_z = -outward_z, outward_x
        scene.polygon(((center_x, 8.3, center_z),
                       (center_x + outward_x * 5 + side_x * 1.4, 7.5, center_z + outward_z * 5 + side_z * 1.4),
                       (center_x + outward_x * 8, 5.6, center_z + outward_z * 8),
                       (center_x + outward_x * 5 - side_x * 1.4, 7.5, center_z + outward_z * 5 - side_z * 1.4)),
                      (42 + direction % 3 * 8, 113 + direction % 2 * 17, 72))
    scene.finish("palm", f"Coastal palm {number}", first)


def _kiosk(scene, center_x, center_z, number):
    first = len(scene.polygons)
    scene.box(center_x - 3.2, center_x + 3.2, 0, 2.6,
              center_z - 2.8, center_z + 2.8, (224, 218, 196))
    for side in (-1, 1):
        scene.face_x(center_x + side * 3.23, center_z - 2, center_z + 2,
                     0.7, 2.2, (31, 82, 106))
    scene.roof(center_x - 4.2, center_x + 4.2, 2.6, 1.4,
               center_z - 3.7, center_z + 3.7, (41, 126, 158))
    scene.finish("beach_kiosk", f"Beach kiosk {number}", first)


def _lifeguard(scene, center_x, center_z, number):
    first = len(scene.polygons)
    scene.box(center_x - 1.5, center_x + 1.5, 0, 4.5,
              center_z - 1.5, center_z + 1.5, (238, 234, 214))
    scene.box(center_x - 2.8, center_x + 2.8, 4.5, 5,
              center_z - 2.8, center_z + 2.8, (232, 89, 73))
    scene.box(center_x - 0.15, center_x + 0.15, 5, 9.5,
              center_z - 0.15, center_z + 0.15, (235, 233, 221))
    scene.polygon(((center_x + 0.2, 9.4, center_z), (center_x + 3.8, 8.8, center_z),
                   (center_x + 0.2, 8.2, center_z)), (223, 75, 58))
    scene.finish("lifeguard_station", f"Beach lifeguard station {number}", first)


def _building(scene, center_x, center_z, number, hotel, route_segment=None):
    first = len(scene.polygons)
    width = 19 if hotel else 17 + number % 3 * 2
    depth = 28 + number % 3 * 2
    height = (57 if hotel else 35 + number % 4 * 6)
    left, right = center_x - width / 2, center_x + width / 2
    near, far = center_z - depth / 2, center_z + depth / 2
    palette = ((238, 233, 217), (222, 225, 214), (210, 224, 225), (235, 216, 201))
    color = (242, 239, 224) if hotel else palette[number % len(palette)]
    scene.box(left, right, 0, height, near, far, color)
    scene.box(left - 0.55, right + 0.55, height - 2.8, height - 1.9,
              near - 0.55, far + 0.55, (212, 207, 190))
    scene.box(left - 0.8, right + 0.8, height, height + 1.3,
              near - 0.8, far + 0.8, (235, 232, 216))
    for floor in range(2, int(height // 5.2)):
        bottom = floor * 5.2 - 3
        for bay in range(5):
            window_near = near + 2.3 + bay * (depth - 4.6) / 5
            window_far = window_near + (depth - 6) / 7
            scene.polygon(((left - 0.06, bottom, window_near), (left - 0.06, bottom, window_far),
                           (left - 0.06, bottom + 2.5, window_far), (left - 0.06, bottom + 2.5, window_near)),
                          (43, 82, 103))
            scene.face_x(right + 0.06, window_near, window_far,
                         bottom, bottom + 2.5, (43, 82, 103))
            scene.box(left - 0.8, left + 0.05, bottom - 0.3, bottom - 0.12,
                      window_near - 0.2, window_far + 0.2, (207, 208, 200))
            scene.box(right - 0.05, right + 0.8, bottom - 0.3, bottom - 0.12,
                      window_near - 0.2, window_far + 0.2, (207, 208, 200))
        for bay in range(3):
            window_left = left + 2 + bay * (width - 4) / 3
            window_right = window_left + (width - 5) / 4
            scene.polygon(((window_left, bottom, near - 0.06),
                           (window_left, bottom + 2.5, near - 0.06),
                           (window_right, bottom + 2.5, near - 0.06),
                           (window_right, bottom, near - 0.06)), (43, 82, 103))
            scene.polygon(((window_left, bottom, far + 0.06),
                           (window_right, bottom, far + 0.06),
                           (window_right, bottom + 2.5, far + 0.06),
                           (window_left, bottom + 2.5, far + 0.06)), (43, 82, 103))
        scene.box(left - 1.1, left + 0.05, bottom - 0.6, bottom - 0.35,
                  near + 1, far - 1, (229, 226, 210))
        scene.box(right - 0.05, right + 1.1, bottom - 0.6, bottom - 0.35,
                  near + 1, far - 1, (229, 226, 210))
    if hotel:
        scene.box(left - 1.3, left + 0.1, 0, 7, near - 0.4, far + 0.4, (247, 243, 224))
        for column in range(7):
            position_z = near + 2 + column * (depth - 4) / 6
            scene.box(left - 2.2, left - 1.2, 0, 7.5,
                      position_z - 0.45, position_z + 0.45, (232, 228, 213))
        scene.box(left - 2.5, left + 0.1, 7.5, 8.3,
                  near - 0.5, far + 0.5, (230, 223, 203))
    scene.finish("modern_hotel" if hotel else "return_apartment" if route_segment is not None else "apartment_block",
                 f"Inland apartment frontage {number}" if route_segment is not None else
                 f"Coastal {'hotel' if hotel else 'apartment'} frontage {number}", first)
    if route_segment is not None:
        scene.features[-1]["route_segment"] = route_segment


def _morro(scene, center_x, center_z, radius, height, number, route_segment=None):
    first = len(scene.polygons)
    scales = ((1.18, 1.2, 1.16, 1.05, 0.88, 0.70, 0.48, 0.27, 0.11)
              if number == 1 else
              (1, 1.03, 1.03, 1.0, 0.95, 0.88, 0.74, 0.55, 0.34, 0.11))
    if route_segment is not None:
        scales = (1.16, 1.17, 1.12, 0.96, 0.75, 0.47, 0.16)
    fractions = ((0, 0.14, 0.32, 0.5, 0.66, 0.76, 0.84, 0.91, 1)
                 if number == 1 and route_segment is None else
                 (0, 0.14, 0.32, 0.5, 0.66, 0.76, 0.84, 0.91, 0.96, 1)
                 if route_segment is None else
                 (0, 0.18, 0.38, 0.58, 0.77, 0.91, 1))
    levels = tuple((height * fraction, scale) for fraction, scale in zip(fractions, scales))
    facets = 16 if route_segment is not None else 32

    def vertex(scale, vertical, bearing):
        ridge = 1 + 0.07 * math.sin(bearing * 3 + number) + 0.035 * math.sin(bearing * 5 + number * 2)
        lean = vertical / height
        return (center_x + radius * (scale * ridge * math.cos(bearing) + 0.11 * lean), vertical,
                center_z + radius * (scale * ridge * math.sin(bearing) - 0.055 * lean))

    for level in range(len(levels) - 1):
        bottom_y, bottom_scale = levels[level]
        top_y, top_scale = levels[level + 1]
        for side in range(facets):
            angle = side * math.tau / facets
            following = (side + 1) * math.tau / facets
            low = vertex(bottom_scale, bottom_y, angle)
            low_next = vertex(bottom_scale, bottom_y, following)
            high = vertex(top_scale, top_y, angle)
            high_next = vertex(top_scale, top_y, following)
            color = ((55 + side % 3 * 8, 101 + side % 4 * 9, 61 + side % 3 * 7)
                     if route_segment is not None or (number == 1 and level < 3) else
                     (71, 108, 76) if level < 2 and side % 3 else
                     (109 + side % 3 * 12, 115 + side % 2 * 8, 111 + side % 4 * 7))
            scene.polygon((low_next, low, high, high_next), color)
    top_y, top_scale = levels[-1]
    crown = [vertex(top_scale, top_y, side * math.tau / facets) for side in range(facets)]
    for side in range(facets):
        scene.polygon((crown[(side + 1) % facets], crown[side],
                       (center_x + radius * 0.11, top_y + 0.7, center_z - radius * 0.055)),
                      (79, 125, 78) if route_segment is not None else (143, 148, 141))
    scene.finish("return_morro" if route_segment is not None else "granite_morro",
                 f"Vegetated inland hill {number}" if route_segment is not None else
                 "Urca granite dome" if number == 1 else "Sugarloaf-inspired granite peak", first)
    if route_segment is not None:
        scene.features[-1]["route_segment"] = route_segment


def _return_tree(scene, center_x, center_z, number, route_segment):
    first = len(scene.polygons)
    scene.box(center_x - 0.46, center_x + 0.46, 0, 7.5,
              center_z - 0.46, center_z + 0.46, (91, 78, 56))
    layers = ((5.5, 2.7), (7.5, 4.8), (9.5, 4.5), (11.4, 2.2))
    for level in range(len(layers) - 1):
        bottom_y, bottom_radius = layers[level]
        top_y, top_radius = layers[level + 1]
        for side in range(12):
            angle = side * math.tau / 12
            following = (side + 1) * math.tau / 12
            scene.polygon(((center_x + bottom_radius * math.cos(following), bottom_y,
                            center_z + bottom_radius * math.sin(following)),
                           (center_x + bottom_radius * math.cos(angle), bottom_y,
                            center_z + bottom_radius * math.sin(angle)),
                           (center_x + top_radius * math.cos(angle), top_y,
                            center_z + top_radius * math.sin(angle)),
                           (center_x + top_radius * math.cos(following), top_y,
                            center_z + top_radius * math.sin(following))),
                          (38 + side % 3 * 7, 100 + side % 4 * 10, 52 + level * 4))
    scene.finish("return_tree", f"Inland canopy tree {number}", first)
    scene.features[-1]["route_segment"] = route_segment


def _outside_point(ribbon, segment, distance):
    quad = ribbon[segment]
    road_center_x = sum(point[0] for point in quad) / 4
    road_center_z = sum(point[2] for point in quad) / 4
    edge_x = (quad[1][0] + quad[2][0]) / 2
    edge_z = (quad[1][2] + quad[2][2]) / 2
    outward_x = edge_x - road_center_x
    outward_z = edge_z - road_center_z
    magnitude = math.hypot(outward_x, outward_z)
    return edge_x + distance * outward_x / magnitude, edge_z + distance * outward_z / magnitude


def _roadside_wave(scene, ribbon, segment):
    quad = ribbon[segment]
    first = len(scene.polygons)
    ends = []
    for edge_index, inner_index in ((1, 0), (2, 3)):
        edge = quad[edge_index]
        inner = quad[inner_index]
        outward_x = (edge[0] - inner[0]) / math.hypot(edge[0] - inner[0], edge[2] - inner[2])
        outward_z = (edge[2] - inner[2]) / math.hypot(edge[0] - inner[0], edge[2] - inner[2])
        ends.append(tuple((edge[0] + distance * outward_x, edge[1] + 0.18,
                           edge[2] + distance * outward_z) for distance in (26, 29, 32, 36)))
    near, far = ends
    def upward(points):
        first_point, second_point, third_point = points[:3]
        normal_y = ((second_point[2] - first_point[2]) * (third_point[0] - first_point[0])
                    - (second_point[0] - first_point[0]) * (third_point[2] - first_point[2]))
        return points if normal_y > 0 else tuple(reversed(points))

    scene.polygon(upward((near[0], far[0], far[3], near[3])), (238, 236, 218))
    dark = ((near[1][0], near[1][1] + 0.02, near[1][2]),
            (far[2][0], far[2][1] + 0.02, far[2][2]),
            (far[3][0], far[3][1] + 0.02, far[3][2]),
            (near[2][0], near[2][1] + 0.02, near[2][2]))
    scene.polygon(upward(dark), (30, 37, 39))
    scene.finish("roadside_wave_promenade", f"Roadside Copacabana wave {segment}", first)


def rio_scenery(course):
    """Return Rio-only decorative faces and their native-road placement report."""
    ribbon = course.get("ribbon") if isinstance(course, dict) else None
    surfaces = course.get("surfaces") if isinstance(course, dict) else None
    if (not isinstance(ribbon, list) or len(ribbon) != 192 or not isinstance(surfaces, list) or not surfaces
            or any(not isinstance(quad, (list, tuple)) or len(quad) != 4
                   or any(not isinstance(point, (list, tuple)) or len(point) != 3
                          or any(isinstance(value, bool) or not isinstance(value, (int, float))
                                 or not math.isfinite(value) for value in point) for point in quad) for quad in ribbon)
            or any(not isinstance(surface, dict) or not isinstance(surface.get("vertices"), (list, tuple))
                   or not surface["vertices"] or any(not isinstance(point, (list, tuple)) or len(point) != 3
                   or any(isinstance(value, bool) or not isinstance(value, (int, float))
                          or not math.isfinite(value) for value in point) for point in surface["vertices"])
                   for surface in surfaces)):
        raise ValueError("Rio scenery needs a finite native ribbon and collision surfaces")
    scene = _Scenery(ribbon)
    minimum_surface_x = min(point[0] for surface in surfaces for point in surface["vertices"])
    minimum_surface_z = min(point[2] for surface in surfaces for point in surface["vertices"])
    maximum_road_z = max(point[2] for quad in ribbon for point in quad)
    shore_x = minimum_surface_x - 55
    _coast(scene, shore_x, minimum_surface_z, maximum_road_z, minimum_surface_x)
    _promenade(scene, minimum_surface_x - 14, minimum_surface_x,
               minimum_surface_z - 20, maximum_road_z + 50)
    for segment in (*range(168, 192), *range(0, 34)):
        _roadside_wave(scene, ribbon, segment)
    for number, position_z in enumerate(range(math.ceil((minimum_surface_z + 30) / 55) * 55,
                                              math.floor((maximum_road_z - 10) / 55) * 55 + 1, 55), 1):
        _palm(scene, minimum_surface_x - 22, position_z, number)
    for number, position_z in enumerate((minimum_surface_z + 110, minimum_surface_z + 315,
                                         minimum_surface_z + 520), 1):
        _kiosk(scene, shore_x + 24, position_z, number)
    for number, position_z in enumerate((minimum_surface_z + 145, minimum_surface_z + 435), 1):
        _lifeguard(scene, shore_x + 10, position_z, number)
    for number, segment in enumerate((176, 182, 188, 2, 8, 14, 20, 26), 1):
        quad = ribbon[segment]
        road_left_x = (quad[0][0] + quad[3][0]) / 2
        road_z = sum(point[2] for point in quad) / 4
        _building(scene, road_left_x + 55, road_z, number, hotel=number == 4)
    west_start_x = sum(point[0] for point in ribbon[0]) / 4
    _morro(scene, west_start_x + 45, maximum_road_z + 100, 43, 82, 1)
    _morro(scene, west_start_x + 130, maximum_road_z + 155, 47, 134, 2)
    for number, segment in enumerate((68, 80, 92, 104, 116, 128, 140), 1):
        center_x, center_z = _outside_point(ribbon, segment, 44)
        _building(scene, center_x, center_z, number + 10, hotel=False, route_segment=segment)
    for number, segment in enumerate((74, 86, 98, 110, 122, 134, 144), 1):
        for offset in (-1, 1):
            center_x, center_z = _outside_point(ribbon, segment + offset, 32)
            _return_tree(scene, center_x, center_z, number * 2 + offset, segment + offset)
    for number, segment in enumerate((72, 108, 138), 1):
        center_x, center_z = _outside_point(ribbon, segment, 112)
        _morro(scene, center_x, center_z, 26, 22 + number * 3, number + 2, route_segment=segment)
    positions = [position for polygon in scene.polygons for position in polygon["positions"]]
    report = {"format": "rio-original-scenery-v2", "polygon_count": len(scene.polygons),
              "features": scene.features, "bounds": scene._bounds(positions),
              "minimum_road_clearance_metres": min(feature["road_clearance_metres"] for feature in scene.features),
              "coast": [shore_x, maximum_road_z + 200],
              "scope": "Original arcade compression inspired by Rio; not a mapped replica or a playability claim",
              "references": ["https://riotur.rio/que_fazer/copacabana-e-leme/",
                             "https://riotur.rio/que_fazer/rio-praias/"]}
    return scene.polygons, report
