"""Build private native city packages without copying stock scenery into their model bank."""

import argparse
import hashlib
import json
import struct
from pathlib import Path

from city_models import city_ground, city_sky, collision_faces, encode_faces, road_markings
from city_scene_cleanup import remove_dome
from course_compile import compile_course
from course_inspect import load_crom
from course_scene import BANK_SHA256, VROM_SHA256, decode_model, encode_model, inspect_scene, radius_encode
from package_course import ROOT, package
from package_course_models import PLACEHOLDER, encode_bank, place_nodes
from verify_course_model_streams import inspect_stream


def digest(data):
    return hashlib.sha256(data).hexdigest()


def city_coast(course, city):
    if city not in ("belem", "rio"):
        raise ValueError(f"Unsupported city: {city}")
    maximum_z = max(point[2] for quad in course["ribbon"] for point in quad)
    if city == "belem":
        return [sum(point[0] for point in course["ribbon"][0][:2]) / 2 - 40, maximum_z + 170]
    return [min(point[0] for surface in course["surfaces"] for point in surface["vertices"]) - 55, maximum_z + 200]


def build(source, original_data, design_path, destination, scenery=True):
    if destination.exists():
        raise ValueError("City output already exists")
    design = json.loads(design_path.read_text())
    city = design.get("city", "belem")
    if city not in ("belem", "rio"):
        raise ValueError(f"Unsupported city: {city}")
    original = load_crom(source, "daytona2")
    host_path = ROOT / "assets/courses/native-city-host.json"
    host = json.loads(host_path.read_text())
    if (host["source_crom_sha256"] != digest(original) or host["original_model"] != 0xE17BAA
            or host["reference_offset"] != 0x50846C or host["native_world_anchor"] != [65, 300, 0]):
        raise ValueError("Unverified native city host binding")
    crom, course, physics = compile_course(original, design)
    bank, vrom = [(original_data / f"{name}.bin").read_bytes() for name in ("banked_crom", "vrom")]
    if digest(bank) != BANK_SHA256 or digest(vrom) != VROM_SHA256:
        raise ValueError("Unverified original scene regions")
    placed, expected, placement = place_nodes(original, bank, vrom, design)
    coast = city_coast(course, city)
    faces = collision_faces(course) + road_markings(course) + city_ground(course, extent=1200, height=-0.1, coast=coast) + city_sky()
    city_report = {"status": "Road-only diagnostic, no city identity"}
    if scenery:
        if city == "belem":
            from city_scenery import belem_scenery as scenery_builder
        else:
            from rio_scenery import rio_scenery as scenery_builder
        city_faces, city_report = scenery_builder(course)
        if city_report.get("coast", coast) != coast:
            raise ValueError("City scenery and ground disagree on the shoreline")
        faces.extend(city_faces)
    sky_reference = 0x50846C
    if struct.unpack_from("<I", bank, sky_reference)[0] & 0xFFFFFF != 0xE17BAA:
        raise ValueError("Verified global city host changed")
    expected["city_world"] = [{"original_model": 0xE17BAA, "origin": [65, 300, 0], "reference_offsets": [sky_reference]}]
    nodes, _ = inspect_scene(placed)
    bounds = [point for face in faces for point in face["positions"]]
    minimum = [min(point[axis] for point in bounds) for axis in range(3)]
    maximum = [max(point[axis] for point in bounds) for axis in range(3)]
    for node in nodes.values():
        radius = sum(max(abs(minimum[axis] - node["world"][axis]), abs(maximum[axis] - node["world"][axis])) ** 2
                     for axis in range(3)) ** 0.5 + 1
        struct.pack_into("<2H", placed, node["offset"] + 36, radius_encode(radius), radius_encode(radius))
    host_radius = max(sum((point[axis] - expected["city_world"][0]["origin"][axis]) ** 2 for axis in range(3)) ** 0.5
                      for point in bounds) + 1
    struct.pack_into("<2H", placed, sky_reference + 8, radius_encode(host_radius), radius_encode(host_radius))
    models, payloads, counts = [], [], []
    for group, entries in expected.items():
        for index, entry in enumerate(entries):
            if group == "city_world":
                polygons = faces
                payload, rendered = encode_faces(polygons, entry["origin"])
                count = len(polygons)
            elif group == "minimap":
                polygons, _ = decode_model(vrom, entry["original_model"], entry["origin"])
                payload, count = encode_model(polygons, entry["origin"], design["warp"])
                rendered = None
            else:
                payload, count, rendered = PLACEHOLDER, 1, 0
            model = dict(entry, polygons=count, bytes=len(payload), sha256=digest(payload))
            inspection = inspect_stream(payload, model)
            if rendered is not None and rendered != inspection["renderer_vertices"]:
                raise ValueError("City encoded vertex count differs from decoded stream")
            models.append(model)
            payloads.append(payload)
            counts.append(inspection["renderer_vertices"])
    vrom, cleanup = remove_dome(bank, vrom)
    bank, vrom, sidecar = encode_bank(crom, placed, vrom, models, payloads, counts)
    regions = {"crom": crom, "banked_crom": bank, "vrom": vrom}
    revisions = package(source, regions, destination, ROOT / "vendor/Keisho/data/games.xml")
    (destination / "models.bin").write_bytes(sidecar)
    report = {"status": "Experimental city package; no gameplay or identity gate claimed", "design": design, "city": city,
              "design_sha256": digest(design_path.read_bytes()), "source_archive": str(source.resolve()),
              "source_archive_sha256": digest(source.read_bytes()), "physics": physics, "scenery": placement,
              "city_scenery": city_report, "city_bounds": [minimum, maximum], "changed_chips": revisions,
              "city_world_host": {"original_model": "0xE17BAA", "reference_offset": sky_reference,
                                  "native_world_anchor": [65, 300, 0], "culling_radius": host_radius,
                                  "evidence_sha256": digest(host_path.read_bytes()), "observations": host["observations"],
                                  "evidence": "Relative model-view matrices in city v1, v2 and v4 frame-6000 traces agree within 0.00002 units; continuous visibility still requires capture"},
              "dome_cleanup": cleanup,
              "compiler_sources": {name: digest((ROOT / "tools" / name).read_bytes()) for name in
                                   (("package_city_course.py", "city_models.py", "city_scenery.py", "city_architecture.py", "city_clock_square.py", "city_scene_cleanup.py", "course_layout.py", "course_compile.py")
                                    + (("rio_scenery.py",) if city == "rio" else ()))},
              "region_sha256": {name: digest(data) for name, data in regions.items()},
              "model_bank": {"format": "D2MBANK1", "file": "models.bin", "sha256": digest(sidecar),
                             "archive_sha256": digest((destination / "daytona2.zip").read_bytes()),
                             "database_sha256": digest((destination / "games.xml").read_bytes()),
                             "models": len(models), "renderer_vertices": sum(counts), "bytes": len(sidecar)},
              "replaced": ["All static scene streams", "World props", "Animated waterfall streams"],
              "limitations": ["Native topology and off-road surfaces reused and deformed, not a surveyed street replica",
                              "Full-lap, start, visual culling and normal control tests still required"],
              "distribution": "Private ROM-derived package; do not redistribute"}
    (destination / "course-build.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(f"Created {destination}: {len(faces)} city/collision faces, {sum(counts)} renderer vertices", flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    for name in ("original-data", "design", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--road-only", action="store_true")
    args = parser.parse_args()
    build(args.source, args.original_data, args.design, args.output, not args.road_only)


if __name__ == "__main__":
    main()
