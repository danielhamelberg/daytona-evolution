"""Audit read-only scenery telemetry and conservative sampled flying-actor road clearance."""

import argparse
import csv
import hashlib
import json
import math
import struct
from collections import Counter
from pathlib import Path

from course_inspect import decode_course, load_crom
from course_props import NODE_BLOCK, ROOT_COUNT, ROOT_TABLE
from course_scene import decode_model, inspect_scene
from verify_course_animated_props import read_regions
from verify_course_local_props import digest


FRAME_TABLES = {0xC03EA: 28, 0xC0424: 16, 0xC0446: 16}


def native_rows(ram):
    if len(ram) != 0x800000 or ram[0x105FC4] != 1:
        raise ValueError("Expected a beginner-course RAM snapshot")

    def word(address):
        return struct.unpack_from(">I", ram, address)[0]

    def valid(address, size):
        return 0x100000 <= address <= len(ram) - size and address % 4 == 0

    pool, camera, manager, player = [word(address) for address in (0x1058C4, 0x1058E4, 0x105940, 0x105898)]
    if not valid(pool, 119 * 128):
        raise ValueError("Invalid native scenery pool")
    common = {"scene": ram[0x105005], "course": 1,
              "camera_segment": struct.unpack_from(">H", ram, camera + 0x14)[0] if valid(camera, 0x400) else -1,
              "mode": ram[0x735108], "mode_detail": ram[0x735114],
              "controller_pause": struct.unpack_from(">i", ram, manager + 0x58)[0] if valid(manager, 0x400) else -1,
              "finish_flag": struct.unpack_from(">i", ram, 0x1062C4)[0],
              "player_flags": word(player) if valid(player, 0x1000) else 0,
              "player_camera_state": ram[player + 0xF4D] if valid(player, 0x1000) else 255}
    rows = {}
    for index in range(119):
        address = pool + index * 128
        if word(address + 8) == 128:
            rows[index] = dict(common, index=index, address=address,
                               initializer=word(0xBA8DC + index * 32 + 20),
                               object_hex=ram[address:address + 128].hex())
    return rows


def inspect_snapshot(rows, ram):
    expected = native_rows(ram)
    if len(rows) != len(expected) or len({int(row["index"]) for row in rows}) != len(rows):
        raise ValueError("Incomplete or duplicate scenery snapshot rows")
    for row in rows:
        fields = expected.get(int(row["index"]))
        if fields is None:
            raise ValueError("Unexpected scenery object index")
        for name, value in fields.items():
            actual = row[name] if isinstance(value, str) else int(row[name])
            if actual != value:
                raise ValueError(f"Native scenery snapshot mismatch: {name}")
    return len(rows)


def mesh_bounds(regions):
    crom, bank, vrom = [regions[name] for name in ("crom", "banked_crom", "vrom")]
    roots = struct.unpack_from(f"<{ROOT_COUNT}I", bank, ROOT_TABLE)
    bounds = {}
    for pointer, count in FRAME_TABLES.items():
        if struct.unpack_from(">H", crom, 0x600000 + pointer - 2)[0] != count:
            raise ValueError("Unexpected flying-actor frame count")
        frames = struct.unpack_from(f">{count}H", crom, 0x600000 + pointer)
        if any(node & 0xC000 != 0x4000 or node & 0x3FFF >= ROOT_COUNT for node in frames):
            raise ValueError("Unexpected flying-actor frame node")
        _, models = inspect_scene(bank, [roots[node & 0x3FFF] for node in frames], NODE_BLOCK)
        vertices = []
        for address, instance in models.items():
            polygons, _ = decode_model(vrom, address, instance["world"])
            vertices.extend(vertex["position"] for polygon in polygons for vertex in polygon["vertices"])
        if not vertices or any(not all(map(math.isfinite, point)) for point in vertices):
            raise ValueError("Invalid flying-actor geometry")
        bounds[pointer] = {"models": len(models), "vertices": len(vertices),
                           "radius_xz": max(math.hypot(point[0], point[2]) for point in vertices),
                           "minimum_y": min(point[1] for point in vertices),
                           "maximum_y": max(point[1] for point in vertices)}
    return bounds


def envelope(row, bounds):
    obj = bytes.fromhex(row["object_hex"])
    if len(obj) != 128 or struct.unpack_from(">I", obj, 8)[0] != 128:
        raise ValueError("Invalid native scenery object size")
    initializer, task = int(row["initializer"]), struct.unpack_from(">I", obj, 12)[0]
    if initializer not in (0x56068, 0x56EC4):
        return None
    allowed = (0x56110, 0x56420) if initializer == 0x56068 else (0x56F78, 0x57280)
    if task not in allowed:
        raise ValueError("Unverified flying-actor task during the race")
    if initializer == 0x56EC4 and not obj[0x60]:
        return None
    pointer = struct.unpack_from(">I", obj, 20)[0]
    if pointer not in ((0xC03EA,) if initializer == 0x56068 else (0xC0424, 0xC0446)):
        raise ValueError("Unverified flying-actor frame table")
    geometry = bounds[pointer]
    position = struct.unpack_from(">3f", obj, 28)
    radius, lower, upper = geometry["radius_xz"], geometry["minimum_y"], geometry["maximum_y"]
    if initializer == 0x56068:
        orbit_radius = struct.unpack_from(">f", obj, 0x38)[0]
        if not math.isfinite(orbit_radius) or orbit_radius < 0:
            raise ValueError("Invalid flying-actor orbit radius")
        radius += orbit_radius
    else:
        lower -= 1.5
        upper += 1.5
    values = (*position, radius, lower, upper)
    if not all(map(math.isfinite, values)) or radius < 0 or lower > upper:
        raise ValueError("Invalid flying-actor envelope")
    return {"family": "orbit" if initializer == 0x56068 else "follower", "position": position,
            "radius_xz": radius, "minimum_y": position[1] + lower, "maximum_y": position[1] + upper}


def road_clearance(shape, boxes):
    position, radius = shape["position"], shape["radius_xz"]
    overlaps = [(shape["minimum_y"] - maximum[1], segment) for segment, (minimum, maximum) in enumerate(boxes)
                if all(position[axis] + radius >= minimum[axis] and position[axis] - radius <= maximum[axis]
                       for axis in (0, 2))]
    return min(overlaps) if overlaps else None


def inspect_frame_coverage(actor_frames, player_rows):
    course_frames = {int(row["frame"]) for row in player_rows if row["slot"] == "-1" and row["course"] == "1"}
    race_frames = {int(row["frame"]) for row in player_rows
                   if row["slot"] == "-1" and row["course"] == "1" and row["scene"] in ("16", "17")}
    if not race_frames or set(actor_frames) != course_frames:
        raise ValueError("Actor trace does not cover the native beginner-course samples")
    return len(race_frames)


def audit(reference, capture, package, source):
    old, new = [json.loads((directory / "capture.json").read_text()) for directory in (reference, capture)]
    for key in ("custom_rom_sha256", "custom_database_sha256", "original_rom_sha256", "config_sha256",
                "seed_nvram_sha256", "visual_preset", "visual_lab_settings_sha256", "input_only_driver", "ai_trace", "scene_trace"):
        if old[key] != new[key]:
            raise ValueError(f"Observer comparison settings differ: {key}")
    if (new["custom_rom_sha256"] != digest(package / "daytona2.zip")
            or new["custom_database_sha256"] != digest(package / "games.xml") or not new["actor_trace"]):
        raise ValueError("Actor observer capture/package mismatch")
    for manifest in (old, new):
        if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged")):
            raise ValueError("Observer capture did not preserve original files")
    old_run, new_run = [next(run for run in manifest["runs"] if run["mode"] == "custom") for manifest in (old, new)]
    if old_run["exit_code"] or new_run["exit_code"] or not new_run["screenshots"] or old_run["screenshots"] != new_run["screenshots"]:
        raise ValueError("Observer changed screenshots or did not complete")
    for name, checksum in new_run["screenshots"].items():
        if any(digest(directory / "custom" / name) != checksum for directory in (reference, capture)):
            raise ValueError("Observer screenshot files differ from recorded hashes")
    identical = {}
    for name in ("cars.csv", "ai.csv", "scene.csv", "cars.csv.4800.ram", "cars.csv.6000.ram"):
        identical[name] = digest(capture / "custom" / name)
        if identical[name] != digest(reference / "custom" / name):
            raise ValueError(f"Observer changed native state: {name}")
    report = audit_geometry(capture, package, source)
    report.update(scope="Read-only observer integrity; conservative sampled flying-actor road envelopes",
                  identical_native_files_sha256=identical, identical_screenshots=len(new_run["screenshots"]),
                  reference_binary_sha256=old["binary_sha256"])
    return report


def audit_geometry(capture, package, source):
    manifest = json.loads((capture / "capture.json").read_text())
    if (manifest["custom_rom_sha256"] != digest(package / "daytona2.zip")
            or manifest["custom_database_sha256"] != digest(package / "games.xml") or not manifest["actor_trace"]):
        raise ValueError("Actor geometry capture/package mismatch")
    if not all(manifest[key] for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged")):
        raise ValueError("Actor capture did not preserve original files")
    run = next(run for run in manifest["runs"] if run["mode"] == "custom")
    if run["exit_code"] or not run["screenshots"]:
        raise ValueError("Actor capture did not complete")
    for name, checksum in run["screenshots"].items():
        if digest(capture / "custom" / name) != checksum:
            raise ValueError("Actor screenshot differs from its capture hash")
    build = json.loads((package / "course-build.json").read_text())
    if "model_bank" in build:
        from course_model_environment import model_environment
        model_environment({}, package)
        if manifest.get("model_bank_sha256") != build["model_bank"]["sha256"]:
            raise ValueError("Actor capture/model bank mismatch")
    regions = read_regions(package)
    hashes = {name: hashlib.sha256(data).hexdigest() for name, data in regions.items()}
    if hashes != json.loads((package / "course-build.json").read_text())["region_sha256"]:
        raise ValueError("Actor package region hashes disagree with its build")
    original = load_crom(source / "crom.bin", "daytona2")
    for start, end in ((0x56068, 0x57350), (0xBFCE0, 0xC0468)):
        if original[0x600000 + start:0x600000 + end] != regions["crom"][0x600000 + start:0x600000 + end]:
            raise ValueError("Flying-actor native code or tables changed")
    bounds = mesh_bounds(regions)
    ribbon = decode_course(regions["crom"], "daytona2", 1)["ribbon"]
    boxes = [([min(point[axis] for point in quad) for axis in range(3)],
              [max(point[axis] for point in quad) for axis in range(3)]) for quad in ribbon]
    snapshots = {4800: [], 6000: []}
    counts, frame_indices, worst = Counter(), {}, None
    total, intersections = 0, 0
    with (capture / "custom/actors.csv").open() as stream:
        for row in csv.DictReader(stream):
            frame, index = int(row["frame"]), int(row["index"])
            if frame % 6 or not 0 <= index < 119 or row["course"] != "1":
                raise ValueError("Invalid actor sample frame, index or course")
            seen = frame_indices.setdefault(frame, set())
            if index in seen:
                raise ValueError("Duplicate actor sample")
            seen.add(index)
            total += 1
            if frame in snapshots:
                snapshots[frame].append(row)
            if row["scene"] not in ("16", "17"):
                continue
            shape = envelope(row, bounds)
            if shape is None:
                continue
            counts[shape["family"]] += 1
            clearance = road_clearance(shape, boxes)
            if clearance is not None:
                gap, segment = clearance
                intersections += int(gap <= 0)
                if worst is None or gap < worst["minimum_vertical_clearance"]:
                    worst = {"minimum_vertical_clearance": gap, "frame": frame, "index": index,
                             "segment": segment, "envelope": shape}
    frames = sorted(frame_indices)
    if not frames or any(len(indices) != 119 for indices in frame_indices.values()) or not worst:
        raise ValueError("Incomplete actor trace or no overlapping road samples")
    with (capture / "custom/cars.csv").open() as stream:
        race_frame_count = inspect_frame_coverage(frame_indices, list(csv.DictReader(stream)))
    checked = sum(inspect_snapshot(rows, (capture / f"custom/cars.csv.{frame}.ram").read_bytes())
                  for frame, rows in snapshots.items())
    return {"passed": True, "scope": "Captured actor/ROM integrity and conservative sampled flying-actor road envelopes; no observer-isolation comparison",
            "actor_trace_sha256": digest(capture / "custom/actors.csv"), "actor_rows": total,
            "first_frame": frames[0], "last_frame": frames[-1], "snapshot_rows_checked": checked,
            "race_frame_count": race_frame_count,
            "non_beginner_frame_gaps": [[first, second] for first, second in zip(frames, frames[1:]) if second - first != 6],
            "observer_binary_sha256": manifest["binary_sha256"],
            "region_sha256": hashes, "frame_table_mesh_bounds": bounds, "race_envelopes": dict(counts),
            "road_envelope_intersection_samples": intersections, "minimum_sample": worst,
            "sampled_road_clearance_positive": intersections == 0,
            "limitations": "Six-frame state samples, not GPU visibility or continuous-time collision proof. All animation-frame meshes and yaw angles are bounded; orbit actors include their entire orbit radius and followers include +/-1.5 bob. Camera/segment culling is deliberately ignored. Leader controllers do not draw. Does not bound jumping cars, scenery/beacon intersections, unsampled instants, scripted wrecks or other courses."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="Optional matched run without the actor observer, for isolation proof")
    for name in ("capture", "package", "source", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = (audit(args.reference, args.capture, args.package, args.source) if args.reference
              else audit_geometry(args.capture, args.package, args.source))
    with args.output.open("x") as output:
        json.dump(report, output, indent=2, allow_nan=False)
        output.write("\n")
    print(f"Actor trace integrity: PASS; sampled road-envelope intersections: {report['road_envelope_intersection_samples']}")


if __name__ == "__main__":
    main()
