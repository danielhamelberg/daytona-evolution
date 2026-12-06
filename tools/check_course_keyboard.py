"""Exercise the normal macOS keyboard path in an isolated emulator, without the route-following driver."""

import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

from course_model_environment import model_environment
from play_course import course_environment
from visual_pack import DEFAULTS, ROOT, SETTINGS, build_pack


SCHEDULE = [(5520, "focus", "raise"), (5640, "left", "down"), (5670, "left", "up"),
            (5700, "gas", "down"), (5820, "left", "down"), (5868, "left", "up"),
            (5928, "right", "down"), (5976, "right", "up"), (6036, "gas", "up"),
            (6096, "brake", "down"), (6216, "brake", "up")]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def host_preflight(helper, output):
    result = subprocess.run([str(helper), "--preflight"], capture_output=True, text=True)
    try:
        state = json.loads(result.stdout)
    except ValueError:
        state = {}
    ready = result.returncode == 0 and state.get("accessibility_trusted") is True and state.get("screen_locked") is False
    if not ready:
        report = {"passed": False, "scope": "Host preflight only; no emulator launched or keys posted",
                  "host": state, "exit_code": result.returncode, "failure": result.stderr.strip() or
                  "Unlock the Mac and ensure Accessibility permission before running the keyboard check",
                  "helper_sha256": digest(helper)}
        (output / "keyboard-proof.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    return ready


def assess(rows):
    race = [row for row in rows if row["scene"] == "17" and row["course"] == "1" and row["slot"] == "-1"]
    gas = [row for row in race if row["input_accel"] == "255"]
    brake = [row for row in race if row["input_brake"] == "255"]
    left = [row for row in gas if row["input_steer"] == "0"]
    right = [row for row in gas if row["input_steer"] == "255"]
    released = [row for row in race if int(row["frame"]) >= 6300 and row["input_accel"] == "0"
                and row["input_brake"] == "0" and 120 <= int(row["input_steer"]) <= 135]
    results = {"gas_samples": len(gas), "brake_samples": len(brake), "left_with_gas_samples": len(left),
               "right_with_gas_samples": len(right), "released_samples": len(released)}
    results["passed"] = all(value >= 3 for value in results.values())
    results["first_race_frame"] = int(race[0]["frame"]) if race else None
    results["maximum_speed_during_gas"] = max((float(row["speed"]) for row in gas), default=None)
    return results


def native_key_name(key, city_keys):
    return "city-" + key if city_keys and key != "focus" else key


def run(package, output):
    package, output = package.resolve(), output.resolve()
    if output.exists():
        raise ValueError("Keyboard test output already exists")
    binary = ROOT / "build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho"
    helper = ROOT / "build/native_course_key"
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror", "-framework", "ApplicationServices",
                    str(ROOT / "tools/native_course_key.cpp"), "-o", str(helper)], check=True)
    output.mkdir(parents=True)
    if not host_preflight(helper, output):
        return 2
    seed = ROOT / "runtime/keisho/saves/daytona2.nv"
    original = Path.home() / "Downloads/SEGA Model 3 Race/ROMs/daytona2.zip"
    preserved = {str(path): digest(path) for path in (original, seed, SETTINGS)}
    (output / "config").mkdir()
    (output / "saves").mkdir()
    shutil.copyfile(ROOT / "evidence/v2-road-config/keisho.ini", output / "config/keisho.ini")
    shutil.copyfile(seed, output / "saves/daytona2.nv")
    shutil.copyfile(package / "games.xml", output / "games.xml")
    settings = dict(DEFAULTS, preset="evolution", render_scale=2)
    build_pack(settings, runtime=output, persist_settings=False)
    environment = model_environment(course_environment(settings, output), package)
    city_keys = "city_scenery" in json.loads((package / "course-build.json").read_text())
    if city_keys:
        environment["DAYTONA_CITY_KEYS"] = "1"
    environment.pop("KEISHO_UI_SCRIPT", None)
    environment["DAYTONA_COURSE_TRACE"] = str(output / "cars.csv")
    if "DAYTONA_COURSE_DRIVE" in environment:
        raise ValueError("Automatic course driver must be disabled for keyboard tests")
    command = [str(binary), "--config", str(output / "config"), "--nvram", str(output / "saves"), "--game", "daytona2",
               "--graphics-backend", "vulkan", "--render-scale", "2", "--run-frames", "6601", "--coin-at", "1800",
               "--no-throttle", "--screenshot", str(output / "frame.png"), "--screenshot-frames", "5700,5880,6000,6240,6480",
               str(package / "daytona2.zip")]
    actions, held, rows = [], set(), []
    latest, header, pending, position, next_action = 0, None, b"", 0, 0
    failure = None
    started = time.monotonic()
    with (output / "emulator.log").open("w") as log:
        process = subprocess.Popen(command, cwd=output, env=environment, stdout=log, stderr=subprocess.STDOUT)
        sleep_guard = None
        sleep_guard_command = ["/usr/bin/caffeinate", "-d", "-i", "-t", "240", "-w", str(process.pid)]

        def post(key, action):
            if action == "down":
                held.add(key)
            else:
                held.discard(key)
            mask = 0 if city_keys else int("gas" in held) | (int("brake" in held) << 1)
            native_key = native_key_name(key, city_keys)
            subprocess.run([str(helper), str(process.pid), str(binary), native_key, action, str(mask)], check=True)
            actions.append({"key": key, "action": action, "latest_observed_frame": latest,
                            "seconds": time.monotonic() - started, "modifier_mask": mask})

        try:
            sleep_guard = subprocess.Popen(sleep_guard_command, stdout=log, stderr=subprocess.STDOUT)
            while process.poll() is None:
                if time.monotonic() - started > 240:
                    raise TimeoutError("Keyboard test exceeded its bounded run")
                trace = output / "cars.csv"
                if trace.exists():
                    with trace.open("rb") as stream:
                        stream.seek(position)
                        pending += stream.read()
                        position = stream.tell()
                    complete, _, pending = pending.rpartition(b"\n") if b"\n" in pending else (b"", b"", pending)
                    for line in complete.splitlines():
                        fields = next(csv.reader([line.decode()]))
                        if header is None:
                            header = fields
                        elif len(fields) == len(header):
                            row = dict(zip(header, fields))
                            if row["slot"] == "-1":
                                rows.append(row)
                                latest = int(row["frame"])
                if next_action < len(SCHEDULE) and latest >= SCHEDULE[next_action][0]:
                    target, key, action = SCHEDULE[next_action]
                    if latest > target + 48:
                        raise RuntimeError("Keyboard schedule lagged beyond its observation allowance")
                    post(key, action)
                    next_action += 1
                time.sleep(0.02)
            process.wait()
        except Exception as error:
            failure = str(error)
        finally:
            if process.poll() is None:
                for key in list(held):
                    try:
                        post(key, "up")
                    except (OSError, subprocess.SubprocessError):
                        pass
                if failure:
                    process.terminate()
                process.wait(timeout=20)
            if sleep_guard is not None:
                if sleep_guard.poll() is None:
                    sleep_guard.terminate()
                sleep_guard.wait(timeout=5)
    trace = output / "cars.csv"
    if trace.is_file():
        with trace.open() as stream:
            results = assess(list(csv.DictReader(stream)))
    else:
        results = assess([])
        failure = failure or "Emulator did not produce the requested input trace"
    results.update(scope="Targeted OS keyboard events through normal emulator input; not a human playtest or complete lap",
                   passed=results["passed"] and not failure and process.returncode == 0 and next_action == len(SCHEDULE),
                   automatic_driver_enabled=False, menu_only_scripted_coin_start=True, failure=failure,
                   keyboard_mapping="A/D/W/S" if city_keys else "Arrows/Ctrl/Alt",
                   exit_code=process.returncode, argv=command, actions=actions,
                   idle_sleep_guard_argv=sleep_guard_command if sleep_guard is not None else None,
                   trace_sha256=digest(trace) if trace.is_file() else None, binary_sha256=digest(binary), helper_sha256=digest(helper),
                   rom_sha256=digest(package / "daytona2.zip"), model_bank_sha256=digest(package / "models.bin"),
                   screenshots={path.name: digest(path) for path in output.glob("frame_*.png")},
                   original_files_preserved={path: digest(Path(path)) == checksum for path, checksum in preserved.items()})
    results["passed"] = results["passed"] and all(results["original_files_preserved"].values())
    (output / "keyboard-proof.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
    print(json.dumps(results, indent=2))
    return 0 if results["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return run(args.package, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
