"""Bind continuous native-lap video to a fresh same-package restart; never certify human play."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

from capture_course import digest
from verify_course_laps import verify


def verify_run_paths(capture, run, manifest):
    argv = run.get("argv")
    expected = {"--config": capture / "custom/config", "--nvram": capture / "custom/saves"}
    if not isinstance(argv, list) or not all(isinstance(value, str) for value in argv):
        raise ValueError("Recorded run paths are missing")
    for option, path in expected.items():
        positions = [index for index, value in enumerate(argv) if value == option]
        if (len(positions) != 1 or positions[0] + 1 >= len(argv)
                or not Path(argv[positions[0] + 1]).is_absolute()
                or Path(argv[positions[0] + 1]).resolve() != path.resolve()):
            raise ValueError(f"Recorded run paths do not bind {option} to this capture")
    trace = run.get("trace")
    if not isinstance(trace, str) or not Path(trace).is_absolute() or Path(trace).resolve() != (capture / "custom/cars.csv").resolve():
        raise ValueError("Recorded run paths do not bind the trace to this capture")
    rom = Path(argv[-1])
    if not rom.is_absolute() or rom.name != "daytona2.zip" or not rom.is_file():
        raise ValueError("Recorded custom ROM is not an absolute existing package")
    for filename, key in (("daytona2.zip", "custom_rom_sha256"),
                          ("games.xml", "custom_database_sha256"),
                          ("models.bin", "model_bank_sha256")):
        path = rom.parent / filename
        expected_hash = manifest.get(key)
        if not path.is_file() or not isinstance(expected_hash, str) or digest(path) != expected_hash:
            raise ValueError(f"Recorded package {filename} differs from manifest {key}")


def first_race_frame(trace):
    previous = None
    with trace.open() as stream:
        for row in csv.DictReader(stream):
            if row.get("course") != "1" or row.get("slot") != "-1":
                continue
            if row.get("scene") == "17":
                try:
                    valid = (previous is not None and previous.get("scene") in ("15", "16")
                             and previous.get("is_player") == row.get("is_player") == "1"
                             and previous.get("address") == row.get("address") != "0"
                             and int(row["frame"]) - int(previous["frame"]) == 6
                             and all(int(row[key]) == 0 for key in ("raw_laps", "credited_laps", "player_credited_laps"))
                             and all(int(previous[key]) == 0 for key in ("credited_laps", "player_credited_laps"))
                             and int(row["finish_flag"]) == 0)
                except (KeyError, TypeError, ValueError) as error:
                    raise ValueError("Invalid native player GO transition") from error
                if not valid:
                    raise ValueError("Invalid native player GO transition")
                return int(row["frame"])
            previous = row
    raise ValueError("No native player GO transition")


def assess_delivery(primary, laps, video, restart, restart_laps, *, first_race_frame):
    issues = []
    bindings = ("binary_sha256", "custom_rom_sha256", "custom_database_sha256", "model_bank_sha256",
                "config_sha256", "seed_nvram_sha256")
    for key in bindings:
        if not primary.get(key) or primary[key] != restart.get(key):
            issues.append(f"Restart uses different or unbound {key}")
    for name, manifest, proof in (("primary", primary, laps), ("restart", restart, restart_laps)):
        runs = [run for run in manifest.get("runs", []) if run.get("mode") == "custom"]
        if len(runs) != 1 or runs[0].get("exit_code") != 0 or runs[0].get("outputs_verified") is not True:
            issues.append(f"{name} does not contain one verified successful native run")
        for key in ("original_rom_unchanged", "seed_nvram_unchanged", "visual_lab_settings_unchanged",
                    "inherited_scripted_input_disabled", "input_only_driver"):
            if manifest.get(key) is not True:
                issues.append(f"{name} did not verify {key}")
        if not any(lap.get("passed") for lap in proof.get("complete_laps", [])):
            issues.append(f"{name} has no verified complete native lap")
        if proof.get("binary_sha256") != manifest.get("binary_sha256") or proof.get("rom_sha256") != manifest.get("custom_rom_sha256"):
            issues.append(f"{name} lap proof has different inputs")
    frames = primary.get("continuous_frames", [])
    if (len(frames) < 2 or frames[1] <= frames[0]
            or any(second - first != frames[1] - frames[0] for first, second in zip(frames, frames[1:]))):
        issues.append("Primary capture has no uniform continuous frame interval")
    elif (video.get("first_native_frame") != frames[0] or video.get("last_native_frame") != frames[-1]
          or video.get("stride") != frames[1] - frames[0]
          or video.get("frame_count") != len(frames) or video.get("decoded_frame_count") != len(frames)):
        issues.append("Video interval or decoded frame count differs from the native capture")
    if video.get("input_only_driver") is not True:
        issues.append("Video does not identify its automated driver")
    visible = [lap for lap in laps.get("complete_laps", []) if lap.get("passed")
               and video.get("first_native_frame", float("inf")) <= first_race_frame <= lap["start_frame"]
               and lap["end_frame"] <= video.get("last_native_frame", -1)]
    if not visible:
        issues.append("Continuous video does not cover GO through a complete registered native lap")
    return {"scope": "Automated native lap, continuous video and fresh same-package restart only",
            "automated_lap_and_restart_passed": not issues, "issues": issues,
            "video_lap": {key: visible[0][key] for key in ("start_frame", "end_frame")} if visible else None,
            "first_race_frame": first_race_frame, "human_driving_verified": False, "mission_ready": False,
            "limitations": "City recognition, normal keyboard delivery and independent human driving remain separate gates"}


def verify_delivery(primary_path, restart_path, video_path):
    if primary_path.resolve() == restart_path.resolve():
        raise ValueError("Restart evidence must be a separate fresh capture")
    primary = json.loads((primary_path / "capture.json").read_text())
    restart = json.loads((restart_path / "capture.json").read_text())
    video = json.loads(video_path.with_suffix(".json").read_text())
    if (video.get("capture_manifest_sha256") != digest(primary_path / "capture.json")
            or video.get("video_sha256") != digest(video_path)):
        raise ValueError("Video or capture manifest differs from its recorded binding")
    for path, manifest in ((primary_path, primary), (restart_path, restart)):
        runs = [run for run in manifest["runs"] if run["mode"] == "custom"]
        if len(runs) != 1:
            raise ValueError("Capture does not contain one custom run")
        verify_run_paths(path, runs[0], manifest)
        if digest(path / "custom/cars.csv") != runs[0].get("trace_sha256"):
            raise ValueError("Native trace differs from its original capture binding")
    if video.get("trace_sha256") != digest(primary_path / "custom/cars.csv"):
        raise ValueError("Video and native lap use different traces")
    chain = hashlib.sha256()
    run = next(run for run in primary["runs"] if run["mode"] == "custom")
    for frame in primary["continuous_frames"]:
        path = primary_path / "custom" / f"frame_{frame:06}.png"
        checksum = digest(path)
        if checksum != run["screenshots"].get(path.name):
            raise ValueError("Continuous native frame changed after capture")
        chain.update(f"{frame}:{checksum}\n".encode())
    if chain.hexdigest() != video.get("ordered_frame_hash_chain"):
        raise ValueError("Video frame sequence differs from the native capture")
    primary_go = first_race_frame(primary_path / "custom/cars.csv")
    restart_go = first_race_frame(restart_path / "custom/cars.csv")
    result = assess_delivery(primary, verify(primary_path, "custom"), video,
                             restart, verify(restart_path, "custom"), first_race_frame=primary_go)
    result.update(primary_capture=str(primary_path.resolve()), restart_capture=str(restart_path.resolve()),
                  primary_manifest_sha256=digest(primary_path / "capture.json"),
                  restart_manifest_sha256=digest(restart_path / "capture.json"),
                  restart_first_race_frame=restart_go,
                  video=str(video_path.resolve()), video_sha256=digest(video_path),
                  binary_sha256=primary["binary_sha256"], rom_sha256=primary["custom_rom_sha256"],
                  model_bank_sha256=primary["model_bank_sha256"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("capture", "restart", "video", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    report = verify_delivery(args.capture, args.restart, args.video)
    with args.output.open("x") as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report["automated_lap_and_restart_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
