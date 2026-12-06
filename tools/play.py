#!/usr/bin/env python3
"""Launch Daytona with isolated settings and save folders inside this lab."""
import argparse
import json
import shutil
import subprocess
from pathlib import Path
from textures import GAMES

ROOT = Path(__file__).resolve().parents[1]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rom", type=Path)
    p.add_argument("--game", choices=GAMES, required=True)
    p.add_argument("--emulator", choices=["keisho", "supermodel"], default="keisho")
    p.add_argument("--dump", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--frames", type=int, help="Stop Keisho after this many presented frames")
    p.add_argument("--screenshot", type=Path, help="Save Keisho's final rendered frame")
    p.add_argument("--screenshot-interval", type=int, help="Capture every N frames")
    p.add_argument("--load-state", type=Path, help="Restore a Keisho save state before running")
    args = p.parse_args()
    if args.screenshot_interval is not None:
        if args.screenshot_interval < 1 or args.screenshot is None:
            p.error("screenshot-interval must be positive and requires screenshot")
    rom = args.rom.expanduser().resolve()
    if not args.dry_run and not rom.is_file():
        p.error(f"ROM file does not exist: {rom}")
    run = ROOT / "runtime" / args.emulator
    if args.emulator == "keisho":
        binary = ROOT / "vendor/Keisho.app/Contents/MacOS/Keisho"
        command = [str(binary), "--config", str(run / "config"), "--nvram", str(run / "saves"),
                   "--graphics-backend", "vulkan", "--render-scale", "4", "--game", args.game]
        if args.dump:
            command.append("--dump-textures")
        if args.frames is not None:
            if args.frames < 1:
                p.error("frames must be positive")
            command += ["--run-frames", str(args.frames)]
        if args.screenshot:
            command += ["--screenshot", str(args.screenshot.expanduser().resolve())]
        if args.screenshot_interval is not None:
            command += ["--screenshot-interval", str(args.screenshot_interval)]
        if args.load_state:
            command += ["--load-state", str(args.load_state.expanduser().resolve())]
        command.append(str(rom))
    else:
        if args.frames or args.screenshot or args.load_state:
            p.error("frames, screenshot and load-state are supported only with Keisho")
        binary = next((ROOT / "vendor/supermodel-0.4-macos").glob("*/supermodel"))
        command = [str(binary), str(rom),
                   "-game-xml-file=" + str(binary.parent / "Config/Games.xml"), "-res=1280,960"]
        if args.dump:
            command.append("-dump-textures")
    if args.dry_run:
        print(json.dumps({"cwd": str(run), "argv": command}, indent=2))
        return 0
    run.mkdir(parents=True, exist_ok=True)
    if args.screenshot:
        args.screenshot.expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
    if args.emulator == "keisho":
        (run / "config").mkdir(exist_ok=True)
        (run / "saves").mkdir(exist_ok=True)
    else:
        for folder in ("Config", "Assets"):
            if not (run / folder).exists():
                shutil.copytree(binary.parent / folder, run / folder)
        for folder in ("NVRAM", "Saves", "Analysis"):
            (run / folder).mkdir(exist_ok=True)
    return subprocess.call(command, cwd=run)

if __name__ == "__main__":
    raise SystemExit(main())
