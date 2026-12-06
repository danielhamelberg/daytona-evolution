"""Compile conservative native collision grids; do not install them into a game."""

import math
import struct


GRID_ARENA_START, GRID_ARENA_END = 0x440000, 0x480000


def relocate_grid(data, directory, index_bytes, record_bytes):
    if len(data) != 0x800000 or directory != 0x100040 or len(index_bytes) != 8192 or len(record_bytes) % 8:
        raise ValueError("Grid relocation supports only the native BOTE beginner layout")
    if len(index_bytes) + len(record_bytes) > GRID_ARENA_END - GRID_ARENA_START:
        raise ValueError("Relocated collision grid exceeds its reserved CROM arena")
    if data[GRID_ARENA_START:GRID_ARENA_END] != b"\xff" * (GRID_ARENA_END - GRID_ARENA_START):
        raise ValueError("Collision-grid relocation arena is not blank")
    output = bytearray(data)
    records_start = GRID_ARENA_START + len(index_bytes)
    output[GRID_ARENA_START:records_start] = index_bytes
    output[records_start:records_start + len(record_bytes)] = record_bytes
    struct.pack_into(">3I", output, directory + 5 * 4,
                     0xFF800000 + GRID_ARENA_START, 0xFF800000 + records_start, 0xFF800000 + records_start)
    return output, {"index_offset": GRID_ARENA_START, "records_offset": records_start,
                    "allocated_bytes": len(index_bytes) + len(record_bytes), "arena_end": GRID_ARENA_END}


def build_grid(surfaces, grid):
    side = grid["mask"] + 1
    shift = grid["cell_shift"]
    bias = grid["bias"]
    cell_width = 1 << shift
    if side != 1 << grid["row_shift"] or shift != 4 or side not in (2, 64, 128, 256):
        raise ValueError("Unsupported native grid dimensions")
    if not math.isfinite(bias) or bias != side * cell_width / 2:
        raise ValueError("Unsupported native grid bias")
    cells = [[] for _ in range(side * side)]
    for surface_id, surface in enumerate(surfaces):
        if surface_id >= 65536:
            raise ValueError("Native surface index overflows uint16")
        vertices = surface["vertices"]
        if len(vertices) != 4 or any(len(point) != 3 or not all(map(math.isfinite, point)) for point in vertices):
            raise ValueError("Invalid collision quad")
        minimum = [min(point[axis] for point in vertices) for axis in (0, 2)]
        maximum = [max(point[axis] for point in vertices) for axis in (0, 2)]
        if any(low < -bias or high >= bias for low, high in zip(minimum, maximum)):
            raise ValueError("Surface extends beyond the native grid; enlarge it explicitly")
        lower = [max(0, math.floor((value + bias - 0.0001) / cell_width)) for value in minimum]
        upper = [min(side - 1, math.floor((value + bias + 0.0001) / cell_width)) for value in maximum]
        for row in range(lower[1], upper[1] + 1):
            for column in range(lower[0], upper[0] + 1):
                cells[column + row * side].append(surface_id)
    records = bytearray(struct.pack(">5f3I", 0, bias, 2 * bias, side, cell_width,
                                    grid["row_shift"], grid["mask"], shift))
    offsets = []
    for cell_id, candidates in enumerate(cells):
        if not candidates:
            offsets.append(0)
            continue
        if len(candidates) > 254:
            raise ValueError(f"Cell {cell_id} overflows native candidate scratch space")
        offset = len(records) // 8
        if offset > 65535:
            raise ValueError("Native spatial record offset overflows uint16")
        offsets.append(offset)
        records.extend(struct.pack(">2I", len(candidates), cell_id))
        for surface_id in candidates:
            records.extend(struct.pack(">2H4B", surface_id, 0xFFFF, 255, 255, 255, 255))
    return struct.pack(f">{len(offsets)}H", *offsets), bytes(records)


def decode_grid(index_bytes, record_bytes):
    header = struct.unpack_from(">5f3I", record_bytes)
    cells = struct.unpack(f">{len(index_bytes) // 2}H", index_bytes)
    records = {}
    for offset in set(cells):
        count, cell_id = struct.unpack_from(">2I", record_bytes, offset * 8)
        candidates = []
        for index in range(count):
            surface, edge_links, *neighbors = struct.unpack_from(">2H4B", record_bytes, offset * 8 + 8 + index * 8)
            candidates.append({"surface": surface, "edge_links": edge_links, "neighbors": neighbors})
        records[str(offset)] = {"cell_id": cell_id if count else None, "candidates": candidates}
    return {"bias": header[1], "row_shift": header[5], "mask": header[6], "cell_shift": header[7],
            "cell_offsets": list(cells), "records": records}
