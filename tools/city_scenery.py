"""Original, source-inspired Belém scenery for the isolated native course lab."""

import math


class _Scenery:
    def __init__(self, ribbon):
        self.polygons = []
        self.features = []
        self.road_bounds = [self._bounds(quad) for quad in ribbon]
        self.transform = lambda point: list(point)

    @staticmethod
    def _bounds(positions):
        return {"min": [min(point[axis] for point in positions) for axis in range(3)],
                "max": [max(point[axis] for point in positions) for axis in range(3)]}

    def polygon(self, positions, color):
        points = [self.transform(point) for point in positions]
        first = [points[1][axis] - points[0][axis] for axis in range(3)]
        second = [points[2][axis] - points[0][axis] for axis in range(3)]
        normal = [first[1] * second[2] - first[2] * second[1],
                  first[2] * second[0] - first[0] * second[2],
                  first[0] * second[1] - first[1] * second[0]]
        length = math.sqrt(sum(value * value for value in normal))
        light = sum(value * direction for value, direction in zip(normal, (-0.4, 0.85, -0.35))) / length if length else 0
        shade = 0.72 + 0.28 * max(0, light)
        self.polygons.append({"positions": points, "color": [round(value * shade) for value in color]})

    def box(self, left, right, bottom, top, near, far, color):
        self.polygon(((left, bottom, near), (left, top, near), (right, top, near), (right, bottom, near)), color)
        self.polygon(((right, bottom, far), (right, top, far), (left, top, far), (left, bottom, far)), color)
        self.polygon(((left, bottom, far), (left, top, far), (left, top, near), (left, bottom, near)), color)
        self.polygon(((right, bottom, near), (right, top, near), (right, top, far), (right, bottom, far)), color)
        self.polygon(((left, top, near), (left, top, far), (right, top, far), (right, top, near)), color)

    def face_x(self, position_x, near, far, bottom, top, color):
        self.polygon(((position_x, bottom, near), (position_x, top, near),
                      (position_x, top, far), (position_x, bottom, far)), color)

    def roof(self, left, right, eave, rise, near, far, color):
        middle = (left + right) / 2
        self.polygon(((left, eave, far), (middle, eave + rise, far),
                      (middle, eave + rise, near), (left, eave, near)), color)
        self.polygon(((middle, eave + rise, far), (right, eave, far),
                      (right, eave, near), (middle, eave + rise, near)), color)
        self.polygon(((middle, eave + rise, near), (right, eave, near), (left, eave, near)), color)
        self.polygon(((middle, eave + rise, far), (left, eave, far), (right, eave, far)), color)

    def beam_xy(self, start, finish, position_z, thickness, depth, color):
        distance = math.dist(start, finish)
        normal = (-(finish[1] - start[1]) * thickness / (2 * distance),
                  (finish[0] - start[0]) * thickness / (2 * distance))
        front = [(start[0] + normal[0], start[1] + normal[1], position_z - depth / 2),
                 (finish[0] + normal[0], finish[1] + normal[1], position_z - depth / 2),
                 (finish[0] - normal[0], finish[1] - normal[1], position_z - depth / 2),
                 (start[0] - normal[0], start[1] - normal[1], position_z - depth / 2)]
        back = [(point[0], point[1], position_z + depth / 2) for point in front]
        self.polygon(front, color)
        self.polygon(tuple(reversed(back)), color)
        for index in range(4):
            following = (index + 1) % 4
            self.polygon((front[index], back[index], back[following], front[following]), color)

    def finish(self, kind, name, first):
        positions = [position for polygon in self.polygons[first:] for position in polygon["positions"]]
        bounds = self._bounds(positions)
        clearance = math.inf
        for road in self.road_bounds:
            gap_x = max(road["min"][0] - bounds["max"][0],
                        bounds["min"][0] - road["max"][0], 0)
            gap_z = max(road["min"][2] - bounds["max"][2],
                        bounds["min"][2] - road["max"][2], 0)
            clearance = min(clearance, math.hypot(gap_x, gap_z))
        if clearance < 8:
            raise ValueError(f"Scenery road clearance is below 8 m for {name}: {clearance:.2f} m")
        self.features.append({"kind": kind, "name": name, "bounds": bounds,
                              "polygon_count": len(self.polygons) - first,
                              "road_clearance_metres": clearance})


def _water(scene, west_x, minimum_z, maximum_z):
    first = len(scene.polygons)
    left, right = west_x - 1500, west_x - 40
    near, far = minimum_z - 1200, maximum_z + 1200
    scene.polygon(((left, -1.4, near), (left, -1.4, far),
                   (right, -1.4, far), (right, -1.4, near)), (96, 123, 123))
    for row in range(110):
        for column in range(8):
            ripple_z = minimum_z - 80 + row * 8 + (column * 13) % 5
            ripple_x = right - 20 - column * 36 - (row * 47) % 17
            scene.polygon(((ripple_x, -1.35, ripple_z), (ripple_x + 3, -1.35, ripple_z + 0.5),
                           (ripple_x + 9, -1.35, ripple_z + 0.5), (ripple_x + 12, -1.35, ripple_z)),
                          (166, 173, 155) if row % 3 else (143, 154, 143))
    scene.finish("guajara_water", "Guajará waterfront", first)
    first = len(scene.polygons)
    scene.polygon(((right, -1.4, maximum_z + 170), (right, -1.4, far),
                   (west_x + 1500, -1.4, far), (west_x + 1500, -1.4, maximum_z + 170)), (96, 123, 123))
    scene.finish("guajara_water", "Guajará northern quay", first)


def _quay(scene, coast_x, minimum_z, maximum_z):
    first = len(scene.polygons)
    scene.box(coast_x - 1, coast_x + 1, -1.4, 0.4, minimum_z - 80, maximum_z + 170, (204, 199, 176))
    for index in range(math.ceil((maximum_z - minimum_z + 250) / 8)):
        position_z = minimum_z - 80 + index * 8
        scene.box(coast_x + 1, coast_x + 4, 0, 0.08, position_z, position_z + 7.8,
                  (190, 186, 168) if index % 2 else (170, 172, 159))
        if index % 5 == 0:
            scene.box(coast_x + 2.5, coast_x + 2.75, 0, 9.5, position_z, position_z + 0.25, (47, 66, 63))
            scene.box(coast_x + 1.5, coast_x + 3.8, 9.1, 9.5, position_z - 0.4, position_z + 0.6, (224, 218, 183))
    scene.finish("quay", "Stone Guajará quay and promenade lamps", first)


def _ferry(scene, center_x, center_z, number):
    first = len(scene.polygons)
    hull = [(center_x - 8, -1, center_z - 23), (center_x + 8, -1, center_z - 23),
            (center_x + 8, -1, center_z + 17), (center_x, -1, center_z + 28),
            (center_x - 8, -1, center_z + 17)]
    for corner, position in enumerate(hull):
        following = hull[(corner + 1) % len(hull)]
        scene.polygon((position, following, (following[0], 2.5, following[2]), (position[0], 2.5, position[2])),
                      (33, 91, 135))
    for level in range(3):
        floor = 2.5 + level * 3.2
        scene.box(center_x - 7, center_x + 7, floor, floor + 2.7,
                  center_z - 21, center_z + 16 - level * 3, (236, 234, 213))
        scene.box(center_x - 8, center_x + 8, floor + 2.7, floor + 3,
                  center_z - 22, center_z + 18 - level * 3, (67, 151, 185))
        for side in (-1, 1):
            for window in range(12 - level):
                position_z = center_z - 19 + window * 2.7
                scene.face_x(center_x + side * 7.05, position_z, position_z + 1.8,
                             floor + 0.6, floor + 2.0, (37, 75, 92))
            for post in range(14 - level):
                position_z = center_z - 21 + post * 2.8
                scene.box(center_x + side * 7.75 - 0.07, center_x + side * 7.75 + 0.07,
                          floor + 3, floor + 3.8, position_z, position_z + 0.14, (224, 225, 203))
            scene.box(center_x + side * 7.75 - 0.08, center_x + side * 7.75 + 0.08,
                      floor + 3.65, floor + 3.8, center_z - 21, center_z + 16 - level * 3, (224, 225, 203))
    scene.box(center_x - 3.5, center_x + 3.5, 12, 14.5, center_z + 1, center_z + 8, (232, 232, 210))
    scene.box(center_x - 2.9, center_x + 2.9, 12.6, 14, center_z + 8.02, center_z + 8.08, (33, 77, 95))
    scene.box(center_x - 0.12, center_x + 0.12, 14, 19, center_z + 4, center_z + 4.24, (71, 84, 83))
    scene.polygon(((center_x, 17, center_z + 4), (center_x, 19, center_z + 4),
                   (center_x + 3.2, 18.7, center_z + 4), (center_x + 3.2, 17.1, center_z + 4)), (46, 135, 95))
    scene.finish("amazon_ferry", f"Original Amazon passenger ferry {number}", first)


def _warehouse(scene, center_x, center_z, number):
    first = len(scene.polygons)
    left, right = center_x - 14, center_x + 14
    near, far = center_z - 20, center_z + 20
    scene.box(left, right, 0, 10.5, near, far, (177, 115, 77))
    scene.box(left - 0.5, right + 0.5, 0.8, 1.6, near - 0.5, far + 0.5, (210, 170, 114))
    scene.roof(left - 1, right + 1, 10.5, 4.5, near - 1, far + 1, (73, 82, 83))
    for index in range(7):
        bay_z = near + 3 + index * 5.7
        scene.face_x(right + 0.07, bay_z, bay_z + 3.4, 1.7, 7.8, (48, 69, 76))
        scene.face_x(right + 0.09, bay_z + 0.35, bay_z + 3.05, 2.1, 4.7, (74, 113, 121))
        scene.box(right, right + 0.35, 1.5, 9.5, bay_z - 0.55, bay_z - 0.12, (218, 180, 122))
        scene.box(right, right + 0.35, 8.6, 9.0, bay_z - 0.5, bay_z + 3.9, (218, 180, 122))
        scene.box(left - 1.15, right + 1.15, 10.3, 10.55, bay_z - 0.2, bay_z + 0.04, (132, 91, 73))
    scene.finish("port_warehouse", f"Estação das Docas armazém {number}", first)


def _crane(scene, center_x, center_z, number):
    first = len(scene.polygons)
    scene.box(center_x - 3, center_x + 3, 0, 2.2, center_z - 3, center_z + 3, (196, 140, 42))
    scene.box(center_x - 1.2, center_x + 1.2, 2, 31, center_z - 1.2, center_z + 1.2, (225, 175, 47))
    scene.beam_xy((center_x + 1, 29), (center_x - 29, 37), center_z, 2.4, 2.4, (239, 191, 55))
    scene.beam_xy((center_x + 1, 29), (center_x + 16, 25), center_z, 2, 2.2, (219, 164, 44))
    scene.beam_xy((center_x - 25, 36), (center_x - 6, 10), center_z, 0.65, 0.65, (80, 84, 76))
    scene.box(center_x - 26, center_x - 25.5, 14, 35, center_z - 0.25, center_z + 0.25, (68, 70, 67))
    scene.box(center_x - 27.1, center_x - 24.9, 12, 14, center_z - 1.1, center_z + 1.1, (221, 175, 47))
    scene.box(center_x + 13, center_x + 17, 18, 24, center_z - 2, center_z + 2, (121, 93, 52))
    scene.finish("port_crane", f"Port crane {number}", first)


def _tower(scene, center_x, center_z, number):
    first = len(scene.polygons)
    radius = 4.3
    corners = [(center_x + radius * math.cos(math.pi / 8 + index * math.tau / 8),
                center_z + radius * math.sin(math.pi / 8 + index * math.tau / 8)) for index in range(8)]
    for index, corner in enumerate(corners):
        following = corners[(index + 1) % 8]
        scene.polygon(((following[0], 0, following[1]), (corner[0], 0, corner[1]),
                       (corner[0], 17, corner[1]), (following[0], 17, following[1])),
                      (46, 126, 158) if index % 2 else (59, 150, 177))
        scene.polygon(((following[0], 17, following[1]), (corner[0], 17, corner[1]),
                       (center_x, 26, center_z)), (34, 96, 142) if index % 2 else (53, 121, 165))
        if index % 2 == 0:
            middle_x = (corner[0] + following[0]) / 2
            middle_z = (corner[1] + following[1]) / 2
            scene.polygon(((middle_x - 0.45, 8, middle_z), (middle_x + 0.45, 8, middle_z),
                           (middle_x + 0.45, 13, middle_z), (middle_x - 0.45, 13, middle_z)), (27, 73, 91))
    for bottom, top in ((4.7, 5.2), (15.8, 16.4)):
        for index, corner in enumerate(corners):
            following = corners[(index + 1) % 8]
            scene.polygon(((corner[0] * 1.015 - center_x * 0.015, bottom,
                            corner[1] * 1.015 - center_z * 0.015),
                           (following[0] * 1.015 - center_x * 0.015, bottom,
                            following[1] * 1.015 - center_z * 0.015),
                           (following[0] * 1.015 - center_x * 0.015, top,
                            following[1] * 1.015 - center_z * 0.015),
                           (corner[0] * 1.015 - center_x * 0.015, top,
                            corner[1] * 1.015 - center_z * 0.015)), (188, 208, 187))
    scene.finish("market_tower", f"Ver-o-Peso blue tower {number}", first)


def _market(scene, center_x, center_z):
    first = len(scene.polygons)
    left, right = center_x - 21, center_x + 21
    near, far = center_z - 28, center_z + 28
    scene.box(left, right, 0, 11, near, far, (61, 143, 166))
    scene.roof(left - 1, right + 1, 11, 6, near - 1, far + 1, (153, 74, 56))
    scene.box(left - 0.5, right + 0.5, 9.8, 10.4, near - 0.5, far + 0.5, (211, 191, 139))
    for index in range(9):
        bay_z = near + 4 + index * 6
        scene.face_x(right + 0.08, bay_z, bay_z + 3.8, 1.5, 8.4, (25, 75, 92))
        scene.face_x(right + 0.1, bay_z + 0.35, bay_z + 3.45, 2.1, 5.0, (90, 160, 174))
        scene.box(right, right + 0.45, 0, 10.2, bay_z - 0.6, bay_z - 0.2, (172, 202, 187))
        scene.box(right, right + 0.35, 8.0, 8.5, bay_z - 0.3, bay_z + 4.1, (172, 202, 187))
    for index in range(12):
        rib_z = near + index * (far - near) / 11
        scene.box(left - 1.1, right + 1.1, 10.8, 11.05, rib_z - 0.1, rib_z + 0.1, (111, 55, 51))
    scene.finish("ver_o_peso_market", "Ver-o-Peso iron market", first)
    for number, (tower_x, tower_z) in enumerate(((left, near), (right, near), (left, far), (right, far)), 1):
        _tower(scene, tower_x, tower_z, number)


def _market_life(scene, west_x, center_z, canopy_center):
    first = len(scene.polygons)
    for index in range(9):
        canopy_x = canopy_center[0] - 32 + index * 8
        canopy_z = canopy_center[1]
        scene.box(canopy_x - 2.6, canopy_x + 2.6, 0, 1.1, canopy_z - 2.6, canopy_z + 2.6, (47, 97, 112))
        corners = [(canopy_x - 3.2, 3.1, canopy_z - 3.2), (canopy_x + 3.2, 3.1, canopy_z - 3.2),
                   (canopy_x + 3.2, 3.1, canopy_z + 3.2), (canopy_x - 3.2, 3.1, canopy_z + 3.2)]
        for corner, position in enumerate(corners):
            scene.polygon((position, corners[(corner + 1) % 4], (canopy_x, 5.2, canopy_z)),
                          (238, 230, 205) if corner % 2 else (209, 208, 185))
            scene.box(position[0] - 0.06, position[0] + 0.06, 0, 3.1,
                      position[2] - 0.06, position[2] + 0.06, (125, 121, 104))
    scene.finish("market_canopies", "White Ver-o-Peso market canopies", first)
    first = len(scene.polygons)
    for index in range(5):
        boat_x, boat_z = west_x - 82 - (index % 2) * 18, center_z - 60 + index * 27
        hull = [(boat_x - 3, -0.8, boat_z - 8), (boat_x + 3, -0.8, boat_z - 8),
                (boat_x + 3, -0.8, boat_z + 5), (boat_x, -0.8, boat_z + 10), (boat_x - 3, -0.8, boat_z + 5)]
        colors = ((178, 57, 48), (35, 109, 146), (226, 174, 67))
        for corner in range(len(hull)):
            following = hull[(corner + 1) % len(hull)]
            scene.polygon((hull[corner], following, (following[0], 0.6, following[2]),
                           (hull[corner][0], 0.6, hull[corner][2])), colors[index % 3])
        scene.box(boat_x - 2.1, boat_x + 2.1, 0.4, 3.3, boat_z - 5, boat_z, (233, 220, 184))
        scene.box(boat_x - 2.7, boat_x + 2.7, 3.3, 3.55, boat_z - 5.5, boat_z + 1, (52, 94, 122))
    scene.finish("river_boats", "Guajará wooden river boats", first)


def _facade(scene, center_x, center_z, number):
    from city_architecture import facade
    previous = scene.transform
    scene.transform = lambda point: previous([center_x + point[0], point[1], center_z + point[2]])
    facade(scene, number=number)
    scene.features[-1]["name"] = f"Cidade Velha tiled facade {number}"
    scene.transform = previous


def _city_blocks(scene, ribbon):
    number = 20
    for index in range(72, 145, 3):
        quad = ribbon[index]
        center = [sum(point[axis] for point in quad) / 4 for axis in (0, 2)]
        normal = [quad[0][axis] - quad[1][axis] for axis in (0, 2)]
        width = math.hypot(*normal)
        tangent = [(quad[3][axis] + quad[2][axis] - quad[0][axis] - quad[1][axis]) / 2 for axis in (0, 2)]
        angle = math.atan2(tangent[0], tangent[1])
        cosine, sine = math.cos(angle), math.sin(angle)
        for side in (-1, 1):
            for distance in range(32, 55, 2):
                center_x = center[0] + side * normal[0] * distance / width
                center_z = center[1] + side * normal[1] * distance / width
                transform = lambda point: [center_x + point[0] * cosine + point[2] * sine, point[1],
                                           center_z - point[0] * sine + point[2] * cosine]
                bounds = scene._bounds([transform((horizontal, 0, depth)) for horizontal in (-9.1, 9.1) for depth in (-10.6, 10.6)])
                clearance = min(math.hypot(max(road["min"][0] - bounds["max"][0], bounds["min"][0] - road["max"][0], 0),
                                            max(road["min"][2] - bounds["max"][2], bounds["min"][2] - road["max"][2], 0))
                                for road in scene.road_bounds)
                if clearance < 8:
                    continue
                occupied = any(feature["kind"] not in ("guajara_water", "river_boats", "quay")
                               and all(feature["bounds"]["min"][axis] - 2 < bounds["max"][axis]
                                       and bounds["min"][axis] < feature["bounds"]["max"][axis] + 2 for axis in (0, 2))
                               for feature in scene.features)
                if occupied:
                    continue
                scene.transform = transform
                _facade(scene, 0, 0, number)
                scene.features[-1].update(route_section=index, street_side=side)
                scene.transform = lambda point: list(point)
                number += 1
                break


def _street_trees(scene, ribbon, coast_x):
    number = 0
    for index in range(40, 186, 3):
        quad = ribbon[index]
        center = [(quad[0][axis] + quad[1][axis]) / 2 for axis in (0, 2)]
        width = math.hypot(quad[0][0] - quad[1][0], quad[0][2] - quad[1][2])
        for side in (-1, 1):
            if index < 76 and side == -1:
                continue
            center_x = center[0] + side * (quad[0][0] - quad[1][0]) * 29 / width
            center_z = center[1] + side * (quad[0][2] - quad[1][2]) * 29 / width
            if center_x < coast_x + 18:
                continue
            clearance = min(math.hypot(max(road["min"][0] - center_x - 6, center_x - 6 - road["max"][0], 0),
                                        max(road["min"][2] - center_z - 6, center_z - 6 - road["max"][2], 0))
                            for road in scene.road_bounds)
            occupied = any(feature["kind"] not in ("guajara_water", "river_boats", "quay")
                           and feature["bounds"]["min"][0] - 7 < center_x < feature["bounds"]["max"][0] + 7
                           and feature["bounds"]["min"][2] - 7 < center_z < feature["bounds"]["max"][2] + 7
                           for feature in scene.features)
            if clearance < 8 or occupied:
                continue
            first = len(scene.polygons)
            scene.box(center_x - 0.6, center_x + 0.6, 0, 9, center_z - 0.6, center_z + 0.6, (96, 89, 64))
            rings = [[(center_x + radius * math.cos(angle * math.tau / 10), height,
                       center_z + radius * math.sin(angle * math.tau / 10)) for angle in range(10)]
                     for height, radius in ((6.5, 2.5), (9, 6), (12, 5.5), (15, 2))]
            for level, (lower, upper) in enumerate(zip(rings, rings[1:])):
                for corner in range(10):
                    following = (corner + 1) % 10
                    scene.polygon((lower[corner], lower[following], upper[following], upper[corner]),
                                  (74 + level * 10, 118 + (number % 3) * 7, 57 + level * 8))
            for corner in range(10):
                following = (corner + 1) % 10
                scene.polygon((rings[-1][corner], rings[-1][following], (center_x, 15.8, center_z)), (104, 145, 69))
                scene.polygon((rings[0][following], rings[0][corner], (center_x, 6, center_z)), (52, 86, 46))
            number += 1
            scene.finish("mango_tree", f"Mangueira streetscape {number}", first)


def belem_scenery(course):
    """Return original decorative polygons and a road-clearance placement report."""
    ribbon = course.get("ribbon") if isinstance(course, dict) else None
    if (not isinstance(ribbon, list) or len(ribbon) != 192
            or any(not isinstance(quad, (list, tuple)) or len(quad) != 4
                   or any(not isinstance(point, (list, tuple)) or len(point) != 3
                          or any(isinstance(value, bool) or not isinstance(value, (int, float))
                                 or not math.isfinite(value) for value in point) for point in quad)
                   for quad in ribbon)):
        raise ValueError("Belém scenery needs a finite 192-quad native ribbon")
    scene = _Scenery(ribbon)
    west_x = sum(point[0] for point in ribbon[0][:2]) / 2
    start_z = sum(point[2] for point in ribbon[0]) / 4
    market_z = sum(point[2] for point in ribbon[24]) / 4 + 15
    east_x = max(point[0] for quad in ribbon for point in quad)
    minimum_z = min(point[2] for quad in ribbon for point in quad)
    maximum_z = max(point[2] for quad in ribbon for point in quad)
    _water(scene, west_x, minimum_z, maximum_z)
    _quay(scene, west_x - 40, minimum_z, maximum_z)
    for number, offset in enumerate((-98, -52, -6), 1):
        scene.transform = lambda point, offset=offset: [west_x + 58 - point[0], point[1], start_z + offset - point[2]]
        _warehouse(scene, 0, 0, number)
    scene.transform = lambda point: list(point)
    for number, offset in enumerate((-124, -35, 38), 1):
        first = len(scene.polygons)
        scene.box(west_x - 56, west_x - 38, -1.4, 0.3, start_z + offset - 6, start_z + offset + 6, (178, 179, 161))
        scene.finish("quay_pier", f"Docas crane pier {number}", first)
        _crane(scene, west_x - 48, start_z + offset, number)
    market_x = west_x + 180
    market_z = maximum_z + 80
    angle, scale = math.radians(60), 1.6
    scene.transform = lambda point: [market_x + scale * (point[0] * math.cos(angle) + point[2] * math.sin(angle)),
                                     point[1] * scale,
                                     market_z + scale * (-point[0] * math.sin(angle) + point[2] * math.cos(angle))]
    from city_architecture import market
    market(scene)
    scene.transform = lambda point: list(point)
    _market_life(scene, west_x, start_z + 40, [market_x, market_z - 65])
    _ferry(scene, west_x - 85, start_z + 70, 1)
    _ferry(scene, west_x - 120, start_z - 180, 2)
    from city_clock_square import clock_square
    clock_normal = [ribbon[24][0][axis] - ribbon[24][1][axis] for axis in (0, 2)]
    clock_width = math.hypot(*clock_normal)
    clock_x = sum(point[0] for point in ribbon[24]) / 4 + clock_normal[0] * 50 / clock_width
    clock_z = sum(point[2] for point in ribbon[24]) / 4 + clock_normal[1] * 50 / clock_width
    scene.transform = lambda point: [clock_x + point[0] * 1.4, point[1] * 1.4, clock_z + point[2] * 1.4]
    clock_square(scene)
    scene.transform = lambda point: list(point)
    for number, offset in enumerate((-100, -73, -46, -19, 8, 35, 62), 1):
        _facade(scene, east_x + 38, sum(point[2] for point in ribbon[96]) / 4 + offset, number)
    _city_blocks(scene, ribbon)
    _street_trees(scene, ribbon, west_x - 40)
    positions = [position for polygon in scene.polygons for position in polygon["positions"]]
    report = {"format": "belem-original-scenery-v1", "polygon_count": len(scene.polygons),
              "features": scene.features, "bounds": scene._bounds(positions),
              "minimum_road_clearance_metres": min(feature["road_clearance_metres"] for feature in scene.features),
              "scope": "Original decorative geometry outside the native road; no collision or game integration claim"}
    return scene.polygons, report
