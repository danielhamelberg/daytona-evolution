"""Original city faces encoded as bounded native Real3D model streams."""

import math
import struct

import numpy as np


def encode_faces(faces, origin):
    if not faces or len(origin) != 3 or not all(map(math.isfinite, origin)):
        raise ValueError("Expected faces and a finite native origin")
    output, vertices = bytearray(), 0
    for index, face in enumerate(faces):
        points, color = face["positions"], face["color"]
        if len(points) not in (3, 4) or len(color) != 3 or any(type(value) is not int or not 0 <= value <= 255 for value in color):
            raise ValueError("Invalid city face or RGB color")
        header = [64 if len(points) == 4 else 0, 0x13 | (4 if index == len(faces) - 1 else 0), 0, 0,
                  color[0] << 24 | color[1] << 16 | color[2] << 8, 0, 0x810000]
        output.extend(struct.pack("<7I", *header))
        for point in points:
            if len(point) != 3 or not all(map(math.isfinite, point)):
                raise ValueError("Non-finite city vertex")
            values = [round((value - anchor) * 2048) for value, anchor in zip(point, origin)]
            if any(not -8388608 <= value <= 8388607 for value in values):
                raise ValueError("City vertex exceeds native coordinate range")
            output.extend(struct.pack("<4I", *[((value & 0xFFFFFF) << 8) for value in values], 0))
        vertices += (len(points) - 2) * 6
    return bytes(output), vertices


def assign_faces(faces, origins):
    if not origins:
        raise ValueError("No native model hosts")
    anchors = np.asarray(origins, dtype=float)
    if anchors.ndim != 2 or anchors.shape[1] != 3 or not np.isfinite(anchors).all():
        raise ValueError("Invalid native model hosts")
    groups = [[] for _ in origins]
    for face in faces:
        center = np.asarray(face["positions"], dtype=float).mean(axis=0)
        if center.shape != (3,) or not np.isfinite(center).all():
            raise ValueError("Invalid city face center")
        index = int(np.argmin(np.sum((anchors - center) ** 2, axis=1)))
        groups[index].append(face)
    return groups


def collision_faces(course):
    palette = {0x8100: [71, 79, 84], 0x8800: [125, 131, 130], 0x8900: [114, 132, 84],
               0x8A00: [139, 148, 128], 0x9200: [181, 184, 169]}
    return [{"positions": [list(point) for point in surface["vertices"]],
             "color": palette.get(surface["flags"] & 0xFF00, [139, 148, 128])}
            for surface in course["surfaces"]]


def road_markings(course):
    faces = []
    for index, quad in enumerate(course["ribbon"]):
        def point(width, distance):
            start = [(1 - width) * quad[0][axis] + width * quad[1][axis] for axis in range(3)]
            end = [(1 - width) * quad[3][axis] + width * quad[2][axis] for axis in range(3)]
            result = [(1 - distance) * first + distance * second for first, second in zip(start, end)]
            result[1] += 0.025
            return result

        for left, right, near, far, color in [(0.025, 0.04, 0, 1, [234, 224, 185]),
                                             (0.96, 0.975, 0, 1, [234, 224, 185]),
                                             (0.493, 0.507, 0.2, 0.72, [234, 224, 185])]:
            faces.append({"positions": [point(left, near), point(right, near), point(right, far), point(left, far)],
                          "color": color})
        if index == 0:
            for tile in range(20):
                for row in range(2):
                    faces.append({"positions": [point(tile / 20, row / 8), point((tile + 1) / 20, row / 8),
                                                 point((tile + 1) / 20, (row + 1) / 8), point(tile / 20, (row + 1) / 8)],
                                  "color": [238, 232, 214] if (tile + row) % 2 else [25, 30, 35]})
    return faces


def city_ground(course, extent=110, height=-2, coast=None):
    vertices = [point for quad in course["ribbon"] for point in quad]
    minimum = [min(point[axis] for point in vertices) - extent for axis in (0, 2)]
    maximum = [max(point[axis] for point in vertices) + extent for axis in (0, 2)]
    if coast is not None:
        minimum[0] = max(minimum[0], coast[0])
        maximum[1] = min(maximum[1], coast[1])
    counts = [math.ceil((end - start) / 64) for start, end in zip(minimum, maximum)]
    faces = []
    for column in range(counts[0]):
        left, right = [minimum[0] + (maximum[0] - minimum[0]) * fraction / counts[0] for fraction in (column, column + 1)]
        for row in range(counts[1]):
            near, far = [minimum[1] + (maximum[1] - minimum[1]) * fraction / counts[1] for fraction in (row, row + 1)]
            faces.append({"positions": [[left, height, near], [right, height, near], [right, height, far], [left, height, far]],
                          "color": [139, 148, 128]})
    return faces


def city_sky():
    faces = []
    ring = [(650 * math.cos(index * math.tau / 32), 650 * math.sin(index * math.tau / 32)) for index in range(32)]
    for first, second in zip(ring, ring[1:] + ring[:1]):
        for level in range(64):
            low, high = -10 + level * 10, level * 10
            blend = min(1, max(0, (low + 10) / 400)) ** 0.6
            color = [round(start + (end - start) * blend) for start, end in zip((192, 214, 218), (67, 151, 210))]
            faces.append({"positions": [[first[0], low, first[1]], [second[0], low, second[1]],
                                          [second[0], high, second[1]], [first[0], high, first[1]]], "color": color})
    for first, second in zip(ring, ring[1:] + ring[:1]):
        faces.append({"positions": [[first[0], 630, first[1]], [second[0], 630, second[1]], [0, 630, 0]],
                      "color": [67, 151, 210]})
    return faces
