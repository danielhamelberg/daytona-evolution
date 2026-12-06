"""Capture isolated original/custom Daytona 2 runs with read-only car telemetry."""

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

from visual_pack import DEFAULTS, ROOT, SETTINGS, build_pack, launch_environment
from course_model_environment import model_environment


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def capture_frames(frame_count, requested=None):
    if requested is None:
        return [frame for frame in (1800, 3600, 4800, 5100, 5800, 6000, 7200, 8400, 9600, 10200,
                                    12000, 14400, 16800, 18000, 18600, 19200, 19800, 20400) if frame < frame_count]
    if not requested or any(isinstance(frame, bool) or not isinstance(frame, int) or not 1 <= frame < frame_count for frame in requested):
        raise ValueError("Screenshot frames must be positive integers below the run length")
    return sorted(set(requested))


def continuous_frames(frame_count, start, end, stride=2):
    if (any(type(value) is not int for value in (frame_count, start, end, stride))
            or not 1 <= start < end < frame_count or stride < 1 or (end - start) % stride):
        raise ValueError("Continuous capture requires positive, evenly spaced frames within the run")
    return list(range(start, end + 1, stride))


def scene_frame(frame_count, requested, enabled):
    if requested is not None and not enabled:
        raise ValueError("--scene-frame requires --scene-trace")
    frame = 6000 if requested is None else requested
    if enabled and (type(frame) is not int or not 1 <= frame < frame_count):
        raise ValueError("Scene trace frame must be a positive integer below the run length")
    return frame


def clean_capture_environment(environment):
    result = dict(environment)
    for key in ("KEISHO_UI_SCRIPT", "DAYTONA_CITY_KEYS", "DAYTONA_COURSE_DRIVE", "DAYTONA_COURSE_TRACE",
                "DAYTONA_COURSE_SCENE_TRACE", "DAYTONA_COURSE_SCENE_FRAME", "DAYTONA_COURSE_AI_TRACE",
                "DAYTONA_COURSE_ACTOR_TRACE", "DAYTONA_COURSE_MODEL_BANK"):
        result.pop(key, None)
    return result


def verify_outputs(run, *, scene=False, ai=False, actors=False, frames=()):
    names = ["cars.csv"] + (["scene.csv"] if scene else []) + (["ai.csv"] if ai else []) + (["actors.csv"] if actors else [])
    for name in names + [f"frame_{frame:06}.png" for frame in frames]:
        path = run / name
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Emulator did not produce requested output: {name}")
    return {"outputs_verified": True, "trace_sha256": digest(run / "cars.csv"),
            "output_sha256": {name: digest(run / name) for name in names}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--original", type=Path, default=Path.home() / "Downloads/SEGA Model 3 Race/ROMs/daytona2.zip")
    parser.add_argument("--frames", type=int, default=9001)
    parser.add_argument("--screenshot-frames", type=int, nargs="+", help="Override diagnostic screenshot times without changing test inputs")
    parser.add_argument("--continuous", type=int, nargs=3, metavar=("START", "END", "STRIDE"),
                        help="Capture a single uninterrupted uniform gameplay sequence for private video evidence")
    parser.add_argument("--custom-only", action="store_true")
    parser.add_argument("--drive", action="store_true", help="Experimental input-only route follower, not native AI or lap proof")
    parser.add_argument("--scene-trace", action="store_true", help="Read-only model/matrix trace (default frame 6000)")
    parser.add_argument("--scene-frame", type=int, help="Scene-trace frame; requires --scene-trace")
    parser.add_argument("--ai-trace", action="store_true", help="Read-only native AI controller/route/contact telemetry")
    parser.add_argument("--actor-trace", action="store_true", help="Read-only native scenery-object state telemetry")
    parser.add_argument("--preset", choices=("original", "evolution", "arcade"), default="original")
    args = parser.parse_args()
    if args.frames < 1:
        parser.error("frames must be positive")
    try:
        trace_frame = scene_frame(args.frames, args.scene_frame, args.scene_trace)
    except ValueError as error:
        parser.error(str(error))
    output = args.output.resolve()
    package = args.package.resolve()
    original = args.original.resolve()
    model_bank = model_environment({}, package).get("DAYTONA_COURSE_MODEL_BANK")
    binary = ROOT / "build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho"
    seed = ROOT / "runtime/keisho/saves/daytona2.nv"
    config = ROOT / "evidence/v2-road-config/keisho.ini"
    try:
        frames = capture_frames(args.frames, args.screenshot_frames)
        continuous = continuous_frames(args.frames, *args.continuous) if args.continuous else []
        frames = sorted(set(frames + continuous))
    except ValueError as error:
        parser.error(str(error))
    manifest = {"status": "Diagnostic capture; not proof of course playability", "runs": [],
                "input_only_driver": args.drive,
                "input_mode": "input-only-route-follower" if args.drive else "native-input-only",
                "inherited_scripted_input_disabled": True, "city_keys_enabled": False,
                "scene_trace": args.scene_trace,
                "scene_frame": trace_frame if args.scene_trace else None,
                "ai_trace": args.ai_trace,
                "actor_trace": args.actor_trace,
                "visual_preset": args.preset,
                "continuous_frames": continuous,
                "visual_lab_settings_sha256": digest(SETTINGS) if SETTINGS.exists() else None,
                "binary_sha256": digest(binary), "original_rom_sha256": digest(original),
                "custom_rom_sha256": digest(package / "daytona2.zip"),
                "custom_database_sha256": digest(package / "games.xml"),
                "model_bank_sha256": digest(Path(model_bank)) if model_bank else None,
                "config_sha256": digest(config), "seed_nvram_sha256": digest(seed)}
    output.mkdir(parents=True, exist_ok=False)
    for mode in (("custom",) if args.custom_only else ("baseline", "custom")):
        run = output / mode
        (run / "config").mkdir(parents=True)
        (run / "saves").mkdir()
        shutil.copyfile(config, run / "config/keisho.ini")
        shutil.copyfile(seed, run / "saves/daytona2.nv")
        settings = dict(DEFAULTS, preset=args.preset, render_scale=2)
        build_pack(settings, runtime=run, persist_settings=False)
        if mode == "custom":
            shutil.copyfile(package / "games.xml", run / "games.xml")
        rom = original if mode == "baseline" else package / "daytona2.zip"
        command = [str(binary), "--config", str(run / "config"), "--nvram", str(run / "saves"),
                   "--game", "daytona2", "--graphics-backend", "vulkan", "--render-scale", "2",
                   "--run-frames", str(args.frames), "--coin-at", "1800", "--no-throttle"]
        if frames:
            command += ["--screenshot", str(run / "frame.png"), "--screenshot-frames", ",".join(map(str, frames))]
        command.append(str(rom))
        environment = clean_capture_environment(launch_environment(settings, runtime=run))
        environment = model_environment(environment, package if mode == "custom" else None)
        environment["DAYTONA_COURSE_TRACE"] = str(run / "cars.csv")
        if args.ai_trace:
            environment["DAYTONA_COURSE_AI_TRACE"] = str(run / "ai.csv")
        if args.actor_trace:
            environment["DAYTONA_COURSE_ACTOR_TRACE"] = str(run / "actors.csv")
        if args.scene_trace:
            environment["DAYTONA_COURSE_SCENE_TRACE"] = str(run / "scene.csv")
            environment["DAYTONA_COURSE_SCENE_FRAME"] = str(trace_frame)
        if args.drive:
            environment["DAYTONA_COURSE_DRIVE"] = "1"
        started = time.monotonic()
        with (run / "emulator.log").open("w") as log:
            result = subprocess.run(command, cwd=run, env=environment, stdout=log, stderr=subprocess.STDOUT)
        record = {"mode": mode, "argv": command, "trace": str(run / "cars.csv"), "outputs_verified": False,
                  "exit_code": result.returncode, "seconds": time.monotonic() - started,
                  "screenshots": {path.name: digest(path) for path in run.glob("frame_*.png")}}
        if result.returncode == 0:
            try:
                record.update(verify_outputs(run, scene=args.scene_trace, ai=args.ai_trace, actors=args.actor_trace, frames=frames))
            except RuntimeError as error:
                record["failure"] = str(error)
        manifest["runs"].append(record)
        manifest["original_rom_unchanged"] = digest(original) == manifest["original_rom_sha256"]
        manifest["seed_nvram_unchanged"] = digest(seed) == manifest["seed_nvram_sha256"]
        manifest["visual_lab_settings_unchanged"] = (digest(SETTINGS) if SETTINGS.exists() else None) == manifest["visual_lab_settings_sha256"]
        (output / "capture.json").write_text(json.dumps(manifest, indent=2) + "\n")
        print(f"{mode}: exit {result.returncode}, {time.monotonic() - started:.1f}s, trace {run / 'cars.csv'}", flush=True)
        if result.returncode:
            return result.returncode
        if not record["outputs_verified"]:
            raise RuntimeError(record["failure"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
