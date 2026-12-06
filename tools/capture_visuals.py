#!/usr/bin/env python3
"""Capture matched emulator frames without touching the player's NVRAM or settings."""

import argparse
import hashlib
import json
import shutil
import subprocess
import time
from pathlib import Path

from visual_pack import ROOT, RUNTIME, DEFAULTS, launch_environment


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("motion", "attract", "gameplay"), default="motion")
    parser.add_argument("--rom", type=Path, default=Path.home() / "Downloads/SEGA Model 3 Race/ROMs/daytona2.zip")
    args = parser.parse_args()
    frames = list(range(1800, 2161, 6 if args.mode == "motion" else 20))
    if args.mode == "gameplay":
        frames = [2400, 3600, 4800, 6000]
    prefix = {"motion": "motion", "attract": "final", "gameplay": "gameplay"}[args.mode]
    binary = ROOT / "build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho"
    seed = ROOT / "runtime/keisho/saves/daytona2.nv"
    configuration = ROOT / "evidence/v2-road-config/keisho.ini"
    evidence = ROOT / "evidence"
    report = {"mode": args.mode, "binary_sha256": digest(binary), "nvram_sha256": digest(seed),
              "config_sha256": digest(configuration), "frames": frames, "runs": [],
              "note": "Wall times include startup and PNG capture; not steady-state FPS benchmarks."}
    for preset in ("original", "evolution", "arcade"):
        run = ROOT / "runtime" / f"capture-{args.mode}-{preset}"
        if run.exists():
            raise FileExistsError(f"Move the previous capture directory aside first: {run}")
        (run / "config").mkdir(parents=True)
        (run / "saves").mkdir()
        shutil.copyfile(configuration, run / "config/keisho.ini")
        shutil.copyfile(seed, run / "saves/daytona2.nv")
        settings = dict(DEFAULTS, preset=preset)
        environment = launch_environment(settings)
        assets = {}
        if preset != "original":
            load = run / "saves/textures/daytona2/load"
            shutil.copytree(RUNTIME / "saves/textures/daytona2/load", load)
            shutil.copytree(RUNTIME / "hud", run / "hud")
            environment["DAYTONA_HD_2D_DIR"] = str(run / "hud")
            assets = {path.name: digest(path) for folder in (load, run / "hud") for path in folder.glob("*.png")}
            if len(assets) != 26:
                raise ValueError("Apply the default Evolution pack (8 textures + 18 HUD assets) before capturing")
        command = [str(binary), "--config", str(run / "config"), "--nvram", str(run / "saves"),
                   "--game", "daytona2", "--graphics-backend", "vulkan", "--render-scale", "4",
                   "--run-frames", str(frames[-1] + 1), "--no-throttle", "--screenshot",
                   str(evidence / f"{prefix}-{preset}.png"), "--screenshot-frames", ",".join(map(str, frames))]
        if args.mode == "gameplay":
            command += ["--coin-at", "1800"]
        command.append(str(args.rom.resolve()))
        started = time.monotonic()
        with (evidence / f"{prefix}-{preset}.log").open("w") as log:
            subprocess.run(command, cwd=run, env=environment, stdout=log, stderr=subprocess.STDOUT, check=True)
        outputs = {str(frame): digest(evidence / f"{prefix}-{preset}_{frame:06}.png") for frame in frames}
        report["runs"].append({"preset": preset, "argv": command, "assets": assets,
                               "elapsed_seconds": time.monotonic() - started, "outputs": outputs})
        (evidence / f"{prefix}-capture.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"Captured {preset}: {len(frames)} frames", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
