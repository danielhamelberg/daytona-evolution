#!/usr/bin/env python3
"""Launch the source-built Daytona Visual Lab with reversible visual controls."""

import argparse
import json
import subprocess
from pathlib import Path

from visual_pack import ROOT, RUNTIME, build_pack, launch_environment, load_settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rom", type=Path, nargs="?", default=Path.home() / "Downloads/SEGA Model 3 Race/ROMs/daytona2.zip")
    parser.add_argument("--game", default="daytona2", choices=("daytona2",))
    parser.add_argument("--preset", choices=("original", "evolution", "arcade"))
    parser.add_argument("--frames", type=int)
    parser.add_argument("--screenshot", type=Path)
    parser.add_argument("--screenshot-interval", type=int)
    parser.add_argument("--screenshot-frames")
    parser.add_argument("--load-state", type=Path)
    parser.add_argument("--dump", action="store_true")
    parser.add_argument("--no-throttle", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.frames is not None and args.frames < 1:
        parser.error("frames must be positive")
    if args.screenshot_interval is not None and (args.screenshot_interval < 1 or not args.screenshot):
        parser.error("screenshot-interval needs a screenshot path and positive interval")
    if args.screenshot_frames and not args.screenshot:
        parser.error("screenshot-frames needs a screenshot path")
    settings = load_settings()
    if args.preset:
        settings["preset"] = args.preset
    binary = ROOT / "build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho"
    command = [str(binary), "--config", str(RUNTIME / "config"), "--nvram", str(RUNTIME / "saves"),
               "--game", args.game, "--graphics-backend", "vulkan", "--render-scale", str(settings["render_scale"])]
    for flag, value in (("--run-frames", args.frames), ("--screenshot", args.screenshot),
                        ("--screenshot-interval", args.screenshot_interval),
                        ("--screenshot-frames", args.screenshot_frames), ("--load-state", args.load_state)):
        if value is not None:
            command += [flag, str(value.resolve() if isinstance(value, Path) else value)]
    if args.dump:
        command.append("--dump-textures")
    if args.no_throttle:
        command.append("--no-throttle")
    command.append(str(args.rom.expanduser().resolve()))
    if args.dry_run:
        print(json.dumps({"argv": command, "settings": settings}, indent=2))
        return 0
    if not binary.is_file() or not args.rom.expanduser().is_file():
        parser.error("Missing local build or ROM archive; see README.txt")
    if args.screenshot:
        args.screenshot.resolve().parent.mkdir(parents=True, exist_ok=True)
    build_pack(settings)
    environment = launch_environment(settings)
    if args.dump:
        environment["DAYTONA_DUMP_2D_DIR"] = str(ROOT / "evidence/hud-native")
    return subprocess.call(command, cwd=RUNTIME, env=environment)


if __name__ == "__main__":
    raise SystemExit(main())
