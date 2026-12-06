"""Read-only inspection of verified Daytona 2 course data, not a track installer."""

import argparse
import hashlib
import json
import math
import struct
import zipfile
import zlib
from pathlib import Path


ROM_BASE = 0xFF800000
ROM_SIZE = 0x800000
SETS = {
    "daytona2": {
        "directory": 0x100000,
        "sha256": "aaab030bdb1b8fe7d7115e4e20ae046c7d641034f9b29cb5875e32ab68f40994",
        "chips": (0x5250F3A8, 0x1DEB4686, 0xE1B2CA61, 0x89BA8E78),
    },
    "dayto2pe": {
        "directory": 0,
        "sha256": "2b7f02fc28e654e2d4a95613a40e038828e43142ed6e99886e626de4e13f5944",
        "chips": (0xBF0007ED, 0x6E7B98ED, 0xD5FFB4D6, 0x230BF8AC),
    },
}
COURSES = {1: "beginner", 2: "advanced", 3: "expert"}


def load_crom(path, game):
    specification = SETS[game]
    if path.suffix.lower() == ".zip":
        output = bytearray(ROM_SIZE)
        with zipfile.ZipFile(path) as archive:
            members = {member.CRC: member for member in archive.infolist()}
            for lane, checksum in enumerate(specification["chips"]):
                member = members.get(checksum)
                if member is None or member.file_size != ROM_SIZE // 4:
                    raise ValueError(f"Missing or incorrectly sized CROM chip {checksum:08x}")
                chip = archive.read(member)
                if zlib.crc32(chip) != checksum:
                    raise ValueError(f"CROM chip checksum mismatch: {checksum:08x}")
                output[lane * 2::8] = chip[1::2]
                output[lane * 2 + 1::8] = chip[::2]
        data = bytes(output)
    else:
        if path.stat().st_size != ROM_SIZE:
            raise ValueError("Fixed CROM must be exactly 8 MiB")
        data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != specification["sha256"]:
        raise ValueError(f"CROM does not match the verified {game} revision")
    return data


def unpack(data, layout, offset):
    size = struct.calcsize(layout)
    if offset < 0 or offset + size > len(data):
        raise ValueError(f"Out-of-range course data at {offset:#x}, size {size}")
    values = struct.unpack_from(layout, data, offset)
    if any(isinstance(value, float) and not math.isfinite(value) for value in values):
        raise ValueError(f"Non-finite course coordinate at {offset:#x}")
    return values


def bounds(points):
    return {
        "min": [min(point[axis] for point in points) for axis in range(3)],
        "max": [max(point[axis] for point in points) for axis in range(3)],
    }


def validate_ribbon(quads):
    if len(quads) < 3:
        raise ValueError("A road ribbon needs at least three segments")
    for index, quad in enumerate(quads):
        following = quads[(index + 1) % len(quads)]
        if quad[2] != following[1] or quad[3] != following[0]:
            raise ValueError(f"Road ribbon seam after segment {index}")
        if math.dist(quad[0], quad[1]) < 0.001 or math.dist(quad[0], quad[3]) < 0.001:
            raise ValueError(f"Degenerate road ribbon at segment {index}")


def grid_cell(grid, position_x, position_z):
    coordinates = [int(value + grid["bias"]) & 0xFFFFFFFF for value in (position_x, position_z)]
    columns = [(value >> grid["cell_shift"]) & grid["mask"] for value in coordinates]
    return columns[0] + (columns[1] << grid["row_shift"])


def audit_grid(course):
    missing = []
    for index, quad in enumerate(course["ribbon"]):
        position_x = sum(point[0] for point in quad) / 4
        position_z = sum(point[2] for point in quad) / 4
        grid = course["grid"]
        cell = grid_cell(grid, position_x, position_z)
        record = grid["records"][str(grid["cell_offsets"][cell])]
        covered = False
        for candidate in record["candidates"]:
            vertices = course["surfaces"][candidate["surface"]]["vertices"]
            sides = []
            for corner in range(4):
                start, end = vertices[corner], vertices[(corner + 1) % 4]
                sides.append((end[0] - start[0]) * (position_z - start[2])
                             - (end[2] - start[2]) * (position_x - start[0]))
            if max(sides) <= 0.00001 and min(sides) < -0.00001:
                covered = True
                break
        if not covered:
            missing.append(index)
    return {
        "check": "ribbon centroid XZ containment in a grid-listed surface",
        "limitations": "Static point samples only; no height, full-footprint, driving or lap verification",
        "samples": course["segment_count"], "missing_segments": missing,
        "passed": not missing,
    }


def decode_course(data, game, course_id):
    if course_id not in COURSES:
        raise ValueError("Only the three regular courses have been verified")
    if len(data) != ROM_SIZE:
        raise ValueError("Fixed CROM must be exactly 8 MiB")
    directory = SETS[game]["directory"] + 64 * course_id
    pointers = unpack(data, ">16I", directory)
    offsets = [pointer - ROM_BASE for pointer in pointers[:14]]
    for offset in offsets:
        unpack(data, ">I", offset)
    last_segment, map_entries = unpack(data, ">2I", offsets[0])
    segment_count = last_segment + 1
    if not 3 <= segment_count <= 4096:
        raise ValueError(f"Unsupported segment count {segment_count}")
    quads = []
    for index in range(segment_count):
        values = unpack(data, ">12f", offsets[12] + index * 64)
        if any(unpack(data, ">4I", offsets[12] + index * 64 + 48)):
            raise ValueError("Unexpected nonzero road record tail")
        quads.append([list(values[corner:corner + 3]) for corner in range(0, 12, 3)])
    validate_ribbon(quads)
    surface_bytes = offsets[9] - offsets[8]
    if surface_bytes <= 0 or surface_bytes % 64:
        raise ValueError("Surface table has an unsupported layout")
    surface_count = surface_bytes // 64
    if offsets[10] - offsets[9] != surface_count * 48:
        raise ValueError("Surface and normal table lengths disagree")
    surfaces = []
    for index in range(surface_count):
        values = unpack(data, ">15f2H", offsets[8] + index * 64)
        vertices = [[values[corner * 2], values[8 + corner], values[corner * 2 + 1]]
                    for corner in range(4)]
        normal_values = unpack(data, ">12f", offsets[9] + index * 48)
        surfaces.append({
            "vertices": vertices, "center": list(values[12:15]),
            "flags": values[15], "tag": values[16],
            "normals": [list(normal_values[corner:corner + 3]) for corner in range(0, 12, 3)],
        })
    header = unpack(data, ">5f3I", offsets[7])
    row_shift, mask, cell_shift = header[5:]
    if not 1 <= row_shift <= 8 or mask != (1 << row_shift) - 1 or cell_shift != 4:
        raise ValueError("Unsupported spatial grid dimensions")
    cell_count = (mask + 1) ** 2
    cell_offsets = unpack(data, f">{cell_count}H", offsets[5])
    records = {}
    for record_offset in sorted(set(cell_offsets)):
        address = offsets[7] + record_offset * 8
        count, cell_id = unpack(data, ">2I", address)
        if count > 254:
            raise ValueError("Spatial grid exceeds the game's candidate buffer")
        candidates = []
        for index in range(count):
            surface, edge_links, *neighbors = unpack(data, ">2H4B", address + 8 + index * 8)
            if surface >= surface_count:
                raise ValueError("Spatial grid references an invalid surface")
            if any(neighbor != 255 and neighbor >= count for neighbor in neighbors):
                raise ValueError("Spatial grid references an invalid local neighbor")
            candidates.append({"surface": surface, "edge_links": edge_links, "neighbors": neighbors})
        records[str(record_offset)] = {"cell_id": cell_id if count else None, "candidates": candidates}
    lanes = []
    for pointer in unpack(data, ">8I", offsets[13]):
        values = unpack(data, f">{segment_count * 2}f", pointer - ROM_BASE)
        lanes.append([list(values[index:index + 2]) for index in range(0, len(values), 2)])
    return {
        "status": "original-course inspection; not a custom playable track",
        "game": game, "course_id": course_id, "course_name": COURSES[course_id],
        "crom_sha256": hashlib.sha256(data).hexdigest(),
        "directory_offset": directory, "table_offsets": offsets,
        "segment_count": segment_count, "segment_map_entries": map_entries,
        "ribbon": quads, "bounds": bounds([point for quad in quads for point in quad]),
        "surfaces": surfaces, "lane_candidates_xz": lanes,
        "grid": {"bias": header[1], "row_shift": row_shift, "mask": mask,
                 "cell_shift": cell_shift, "cell_offsets": list(cell_offsets), "records": records},
    }


def road_obj(course):
    lines = ["o original_course_ribbon"]
    for quad in course["ribbon"]:
        lines.extend("v " + " ".join(format(value, ".9g") for value in point) for point in quad)
    for index in range(course["segment_count"]):
        lines.append("f " + " ".join(str(index * 4 + corner + 1) for corner in range(4)))
    return "\n".join(lines) + "\n"


def road_svg(course):
    minimum, maximum = course["bounds"]["min"], course["bounds"]["max"]
    scale = 630 / max(maximum[0] - minimum[0], maximum[2] - minimum[2])

    def project(point):
        return f"{45 + (point[0] - minimum[0]) * scale:.3f},{85 + (maximum[2] - point[2]) * scale:.3f}"

    lines = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="800" viewBox="0 0 800 800">',
        '<rect width="800" height="800" fill="#101722"/>',
        f'<text x="32" y="32" fill="white" font-family="sans-serif" font-size="20">'
        f'{course["game"]} / {course["course_name"]} / {course["segment_count"]} segments</text>',
        '<text x="32" y="58" fill="#ffce79" font-family="sans-serif" font-size="15">'
        'Original ROM road ribbon — inspection, NOT a new playable course</text>',
    ]
    for index, quad in enumerate(course["ribbon"]):
        points = " ".join(project(point) for point in quad)
        lines.append(f'<polygon points="{points}" fill="#267b89" stroke="#64e3c2" stroke-width="0.5">'
                     f'<title>Segment {index}</title></polygon>')
    start = course["ribbon"][0]
    lines.append(f'<polyline points="{project(start[0])} {project(start[1])}" stroke="#ffcf65" stroke-width="4"/>')
    lines.append('</svg>')
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Original ROM ZIP or extracted fixed crom.bin")
    parser.add_argument("--game", choices=SETS, required=True)
    parser.add_argument("--course", type=int, choices=COURSES, default=1)
    parser.add_argument("--output", type=Path, required=True, help="New, local-only inspection directory")
    args = parser.parse_args()
    try:
        course = decode_course(load_crom(args.source, args.game), args.game, args.course)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "course.json").write_text(json.dumps(course, indent=2, allow_nan=False) + "\n")
        (args.output / "grid-audit.json").write_text(json.dumps(audit_grid(course), indent=2) + "\n")
        (args.output / "road.obj").write_text(road_obj(course))
        (args.output / "road.svg").write_text(road_svg(course))
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Inspection failed: {error}\n")
    print(f"{args.game}/{COURSES[args.course]}: {course['segment_count']} closed road segments, "
          f"{len(course['surfaces'])} collision-surface candidates")
    print(f"Read-only inspection saved to {args.output.resolve()}; no game files changed.")


if __name__ == "__main__":
    main()
