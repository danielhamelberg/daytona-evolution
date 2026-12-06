"""Bake road vertices through native collision surfaces rather than a different visual curve."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from course_compile import compile_course, transform_point
from course_inspect import decode_course, grid_cell, load_crom
from course_layout import TYPE as COMPOSED_LAYOUT
from course_scene import decode_model, inspect_scene, tessellate_polygon
from verify_course_grid import run_probe


def point_key(point):
    return tuple(round(value, 7) for value in point)


def mix(vertices, weights):
    return [sum(weight * vertex[axis] for vertex, weight in zip(vertices, weights)) for axis in range(3)]


def quad_weights(vertices, position, tolerance=0.002):
    if vertices[2] == vertices[3]:
        first, second, third = vertices[:3]
        determinant = (second[0] - first[0]) * (third[2] - first[2]) - (second[2] - first[2]) * (third[0] - first[0])
        if abs(determinant) < 1e-10:
            return None
        second_weight = ((position[0] - first[0]) * (third[2] - first[2])
                         - (position[2] - first[2]) * (third[0] - first[0])) / determinant
        third_weight = ((second[0] - first[0]) * (position[2] - first[2])
                        - (second[2] - first[2]) * (position[0] - first[0])) / determinant
        weights = [1 - second_weight - third_weight, second_weight, third_weight, 0]
        return weights if min(weights) >= -tolerance else None
    along = across = 0.5
    for _ in range(15):
        weights = [(1 - along) * (1 - across), (1 - along) * across, along * across, along * (1 - across)]
        current = mix(vertices, weights)
        residual = [current[axis] - position[axis] for axis in (0, 2)]
        if max(map(abs, residual)) < 1e-7:
            if -tolerance <= along <= 1 + tolerance and -tolerance <= across <= 1 + tolerance:
                return weights
            return None
        tangent = [(1 - across) * (vertices[3][axis] - vertices[0][axis])
                   + across * (vertices[2][axis] - vertices[1][axis]) for axis in (0, 2)]
        lateral = [(1 - along) * (vertices[1][axis] - vertices[0][axis])
                   + along * (vertices[2][axis] - vertices[3][axis]) for axis in (0, 2)]
        determinant = tangent[0] * lateral[1] - tangent[1] * lateral[0]
        if abs(determinant) < 1e-10:
            return None
        along -= (residual[0] * lateral[1] - residual[1] * lateral[0]) / determinant
        across -= (tangent[0] * residual[1] - tangent[1] * residual[0]) / determinant
        if not math.isfinite(along) or not math.isfinite(across) or max(abs(along), abs(across)) > 10:
            return None
    return None


def find_surface(course, point):
    grid = course["grid"]
    cell = grid_cell(grid, point[0], point[2])
    record = grid["records"][str(grid["cell_offsets"][cell])]
    best = None
    for candidate in record["candidates"]:
        surface_id = candidate["surface"]
        vertices = course["surfaces"][surface_id]["vertices"]
        weights = quad_weights(vertices, point)
        if weights is None:
            continue
        error = abs(mix(vertices, weights)[1] - point[1])
        if error <= 0.35 and (best is None or error < best[0]):
            best = (error, surface_id, weights)
    return best


def interior_query(point, vertices):
    center = [sum(vertex[axis] for vertex in vertices) / 4 for axis in range(3)]
    return [point[0] + (center[0] - point[0]) * 0.00001, point[1],
            point[2] + (center[2] - point[2]) * 0.00001]


def build_field(data, bank, vrom, design, output):
    compiled, custom, compilation = compile_course(data, design)
    original = decode_course(data, "daytona2", 1)
    _, models = inspect_scene(bank)
    positions = {}
    for address, instance in models.items():
        polygons, _ = decode_model(vrom, address, instance["world"])
        for polygon in polygons:
            for vertices in tessellate_polygon(polygon, design["warp"]):
                for vertex in vertices:
                    point = vertex["position"]
                    if (design["warp"].get("type") == COMPOSED_LAYOUT
                            or design["warp"]["start_z"] - 0.01 <= point[2] <= design["warp"]["end_z"] + 0.01):
                        positions[point_key(point)] = point
    candidates, queries = [], []
    for point in positions.values():
        found = find_surface(original, point)
        if found is not None:
            _, surface_id, weights = found
            candidates.append((point, surface_id, weights))
            queries.append(interior_query(point, original["surfaces"][surface_id]["vertices"]))
    if not candidates:
        raise ValueError("No scenery vertices match native ground surfaces")
    output.mkdir(parents=True, exist_ok=False)
    old_results = run_probe(data, original, queries, output, "field-original")
    mapped_candidates, new_queries = [], []
    rejected_original = 0
    for (point, _, _), native in zip(candidates, old_results):
        surface_id, height = native[:2]
        if surface_id < 0 or abs(height - point[1]) > 0.35:
            rejected_original += 1
            continue
        weights = quad_weights(original["surfaces"][surface_id]["vertices"], point)
        if weights is None:
            rejected_original += 1
            continue
        vertices = custom["surfaces"][surface_id]["vertices"]
        mapped = mix(vertices, weights)
        mapped[1] = point[1]
        mapped_candidates.append((point, mapped, height, surface_id))
        new_queries.append(interior_query(mapped, vertices))
    new_results = run_probe(compiled, custom, new_queries, output, "field-custom")
    records, rejected_custom, changed_surface = [], 0, 0
    for (point, mapped, old_height, old_surface), native in zip(mapped_candidates, new_results):
        surface_id, height = native[:2]
        if surface_id < 0 or abs(height - old_height) > 3:
            rejected_custom += 1
            continue
        mapped[1] = point[1] + height - old_height
        records.append({"original": point, "mapped": mapped, "original_surface": old_surface, "new_surface": surface_id})
        changed_surface += surface_id != old_surface
    report = {"format": "daytona-native-surface-field-v1", "design": design,
              "source_crom_sha256": hashlib.sha256(data).hexdigest(),
              "compiled_crom_sha256": compilation["compiled_crom_sha256"],
              "source_bank_sha256": hashlib.sha256(bank).hexdigest(), "source_vrom_sha256": hashlib.sha256(vrom).hexdigest(),
              "candidate_vertices": len(candidates), "mapped_vertices": len(records),
              "rejected_original": rejected_original, "rejected_custom": rejected_custom,
              "changed_surface_ids": changed_surface, "records": records,
              "limitations": "Vertex samples only; primitive interiors and the full race still require verification"}
    (output / "field.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def load_field(path, design, bank, vrom, original_crom, compiled_crom):
    field = json.loads(path.read_text())
    if (field.get("format") != "daytona-native-surface-field-v1" or field["design"] != design
            or field["source_bank_sha256"] != hashlib.sha256(bank).hexdigest()
            or field["source_vrom_sha256"] != hashlib.sha256(vrom).hexdigest()
            or field["source_crom_sha256"] != hashlib.sha256(original_crom).hexdigest()
            or field["compiled_crom_sha256"] != hashlib.sha256(compiled_crom).hexdigest()):
        raise ValueError("Surface field does not match this design, scenery and collision data")
    mapping = {}
    for record in field["records"]:
        if any(len(record[key]) != 3 or not all(isinstance(value, (int, float)) and math.isfinite(value)
                                               for value in record[key]) for key in ("original", "mapped")):
            raise ValueError("Surface field contains an invalid vertex")
        key = point_key(record["original"])
        if key in mapping:
            raise ValueError("Surface field contains duplicate vertices")
        mapping[key] = record["mapped"]

    def transform(point):
        mapped = mapping.get(point_key(point))
        return list(mapped) if mapped is not None else transform_point(point, design["warp"])

    return transform


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-data", type=Path, required=True)
    parser.add_argument("--design", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = build_field(load_crom(args.original_data / "crom.bin", "daytona2"),
                         (args.original_data / "banked_crom.bin").read_bytes(),
                         (args.original_data / "vrom.bin").read_bytes(),
                         json.loads(args.design.read_text()), args.output)
    print({key: report[key] for key in ("candidate_vertices", "mapped_vertices", "rejected_original", "rejected_custom", "changed_surface_ids")})


if __name__ == "__main__":
    main()
