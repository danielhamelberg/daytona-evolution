"""Read-only Daytona 2 motion/HUD scale audit of the saved Switchyard race."""

import csv
import hashlib
import json
import math
import statistics
import struct
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RACE = ROOT / "runtime/course-research/switchyard-identity-race-v1"
CROM = ROOT / "runtime/course-research/daytona2/crom.bin"
OUTPUT = ROOT / "runtime/course-research/belem-scale-research-v1/report.json"
CROM_SHA256 = "aaab030bdb1b8fe7d7115e4e20ae046c7d641034f9b29cb5875e32ab68f40994"
FRAME_HZ = 57.524160
HUD_SAMPLES = {5700: 194, 6000: 144, 6600: 172, 6780: 152,
               7200: 201, 8400: 154, 12000: 170}
ROM_CONSTANTS = {"hud_conversion": (0x6C5568, 207.086976),
                 "frame_hz": (0x6C556C, FRAME_HZ),
                 "seconds_per_frame": (0x6C56F0, 1 / FRAME_HZ),
                 "hud_conversion_second_copy": (0x6CE1BC, 207.086976)}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def percentile(values, fraction):
    ordered = sorted(values)
    position = fraction * (len(ordered) - 1)
    lower = int(position)
    return ordered[lower] + (ordered[min(lower + 1, len(ordered) - 1)] - ordered[lower]) * (position - lower)


def main():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    crom_hash = sha256(CROM)
    if crom_hash != CROM_SHA256:
        raise ValueError(f"Unexpected CROM SHA-256: {crom_hash}")
    crom = CROM.read_bytes()
    if len(crom) != 0x800000:
        raise ValueError("CROM must be 8 MiB")
    constants = {}
    for name, (offset, expected) in ROM_CONSTANTS.items():
        raw = crom[offset:offset + 4]
        actual = struct.unpack(">f", raw)[0]
        if raw != struct.pack(">f", expected):
            raise ValueError(f"Unexpected {name} at CROM offset {offset:#x}")
        constants[name] = {"crom_file_offset_hex": f"0x{offset:06x}",
                           "raw_be_hex": raw.hex(), "float32": actual}

    trace = RACE / "custom/cars.csv"
    log = RACE / "custom/emulator.log"
    capture = RACE / "capture.json"
    snapshot = RACE / "custom/cars.csv.6000.ram"
    snapshot_bytes = snapshot.read_bytes()
    if len(snapshot_bytes) != 0x800000:
        raise ValueError("Frame-6000 RAM snapshot must be 8 MiB")
    player_pointer = struct.unpack_from(">I", snapshot_bytes, 0x105898)[0]
    manifest = json.loads(capture.read_text())["runs"][0]["screenshots"]
    rows = {}
    with trace.open(newline="") as source:
        for row in csv.DictReader(source):
            if row["is_player"] == "1":
                rows[int(row["frame"])] = row

    motion_ratios = []
    for frame in range(6000, 7200, 6):
        start, end = rows.get(frame), rows.get(frame + 6)
        if start is None or end is None:
            continue
        first_speed, last_speed = float(start["speed"]), float(end["speed"])
        if min(first_speed, last_speed) <= 0.5:
            continue
        distance = math.hypot(float(end["x"]) - float(start["x"]),
                              float(end["z"]) - float(start["z"]))
        motion_ratios.append(distance / (6 * (first_speed + last_speed) / 2))

    hud_samples = []
    for frame, hud_kmh in HUD_SAMPLES.items():
        image = RACE / f"custom/frame_{frame:06d}.png"
        image_hash = sha256(image)
        if manifest[image.name] != image_hash:
            raise ValueError(f"Screenshot hash mismatch: {image}")
        speed = float(rows[frame]["speed"])
        expected_kmh = speed * FRAME_HZ * 3.6
        hud_samples.append({"frame": frame, "hud_kmh_read_from_image": hud_kmh,
                            "trace_speed_native_units_per_frame": speed,
                            "predicted_kmh_at_one_metre_per_unit": expected_kmh,
                            "hud_minus_prediction_kmh": hud_kmh - expected_kmh,
                            "image_sha256": image_hash})

    report = {
        "scope": "Saved Switchyard identity race and original CROM; no emulator run or ROM mutation",
        "input_sha256": {"crom.bin": crom_hash, "cars.csv": sha256(trace),
                         "emulator.log": sha256(log), "capture.json": sha256(capture),
                         "cars.csv.6000.ram": sha256(snapshot)},
        "saved_ram_probe": {"frame": 6000, "player_pointer_ram_offset_hex": "0x105898",
                            "player_base_address_hex": f"0x{player_pointer:x}"},
        "trace_source": {"path": "vendor/Keisho/src/hw/model3/model3.cpp",
                         "position_offsets_from_car_base_hex": ["0x1c", "0x24"],
                         "speed_offset_from_car_base_hex": "0x34",
                         "sample_interval_frames": 6,
                         "emulator_frame_rate_hz": FRAME_HZ},
        "rom_float32_constants": constants,
        "motion": {"frame_window": [6000, 7200], "intervals": len(motion_ratios),
                   "method": "XZ chord distance divided by six times mean endpoint speed; player rows, endpoint speed >0.5",
                   "ratio_median": statistics.median(motion_ratios),
                   "ratio_p05": percentile(motion_ratios, 0.05),
                   "ratio_p95": percentile(motion_ratios, 0.95)},
        "hud": {"method": "Manual integer km/h readings from hash-matched screenshots; same-frame car speed times 57.524160 times 3.6",
                "samples": hud_samples,
                "max_absolute_residual_kmh": max(abs(row["hud_minus_prediction_kmh"]) for row in hud_samples)},
        "interpretation": {
            "game_speed": "Car +0x34 is approximately native XZ units per frame; HUD uses a factor matching 57.524160 frames/s times 3.6 km/h per m/s.",
            "nominal_game_metres_per_native_unit": 1,
            "independent_physical_metres_per_native_unit": None,
            "limitation": "The 1 m/unit value is the game's nominal HUD convention, not a physical calibration. No independently dimensioned car footprint or surveyed in-game object was decoded. Chord/endpoint ratios vary with turning, sliding and six-frame sampling; HUD is integer-rounded and may have a frame of latency.",
            "next_probe": "Use the saved 6000-frame RAM snapshot (player pointer at RAM 0x105898) and verified CROM to trace the PPC HUD load/multiply path from player +0x34 through the 0x6c5568 constant. Separately trace car-contact reads to decode the collision half-width/half-length in native units; native_course_probe.cpp only queries road collision. A physical metre calibration additionally needs an independent real-world dimension for the same car/object, which the local evidence does not supply."
        }
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("x") as destination:
        json.dump(report, destination, indent=2)
        destination.write("\n")
    print(OUTPUT)
    print(f"Motion ratio median {report['motion']['ratio_median']:.6f}; HUD max residual {report['hud']['max_absolute_residual_kmh']:.3f} km/h")


if __name__ == "__main__":
    main()
