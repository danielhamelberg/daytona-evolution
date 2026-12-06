"""Play a local custom Daytona course with isolated saves and optional existing visual presets."""

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from visual_pack import ROOT, build_pack, launch_environment, load_settings
from course_model_environment import model_environment


def package_binding(package):
    def checksum(path):
        with path.open("rb") as source:
            return hashlib.file_digest(source, "sha256").hexdigest()

    model_bank = package / "models.bin"
    return {"format": "daytona-course-play-binding-v1",
            "rom_sha256": checksum(package / "daytona2.zip"),
            "model_bank_sha256": checksum(model_bank) if model_bank.is_file() else None,
            "database_sha256": checksum(package / "games.xml"),
            "course_build_sha256": checksum(package / "course-build.json")}


def runtime_name(package, preset, binding):
    identity = hashlib.sha256(json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"{package.name}-{identity}-{preset}"


def check_runtime(runtime, binding):
    if any(parent.is_symlink() for parent in runtime.parents):
        raise ValueError("Course runtime parent must not be a symlink")
    if not runtime.exists() and not runtime.is_symlink():
        return False
    if runtime.is_symlink() or not runtime.is_dir():
        raise ValueError("Course runtime is not an ordinary directory")
    if any(path.is_symlink() for path in runtime.rglob("*")):
        raise ValueError("Course runtime must not contain a symlink")
    binding_path = runtime / "package-binding.json"
    if binding_path.is_file():
        try:
            existing = json.loads(binding_path.read_text())
        except (OSError, ValueError) as error:
            raise ValueError("Invalid course runtime binding") from error
        if existing != binding:
            raise ValueError("Course runtime is bound to a different package")
        return True
    if any(runtime.iterdir()):
        raise ValueError("Cannot use nonempty unbound course runtime")
    return False


def prepare_runtime(runtime, binding):
    if check_runtime(runtime, binding):
        return
    runtime.mkdir(parents=True, exist_ok=True)
    with (runtime / "package-binding.json").open("x") as output:
        json.dump(binding, output, indent=2)
        output.write("\n")


def course_environment(settings, runtime):
    environment = launch_environment(settings, runtime=runtime)
    for key in ("DAYTONA_COURSE_DRIVE", "DAYTONA_COURSE_TRACE", "DAYTONA_COURSE_SCENE_TRACE",
                "DAYTONA_COURSE_AI_TRACE", "DAYTONA_COURSE_ACTOR_TRACE", "DAYTONA_COURSE_MODEL_BANK", "DAYTONA_CITY_KEYS", "KEISHO_UI_SCRIPT"):
        environment.pop(key, None)
    return environment


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=ROOT / "runtime/course-research/beacons-native-v2")
    parser.add_argument("--preset", choices=("original", "evolution", "arcade"), default="evolution")
    parser.add_argument("--render-scale", type=int, choices=(2, 4, 6), default=2)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    package = args.package.expanduser().resolve()
    report_path = package / "course-build.json"
    if not report_path.is_file() or not (package / "daytona2.zip").is_file() or not (package / "games.xml").is_file():
        parser.error("Missing local custom-course package; see COURSE-LAB.txt")
    report = json.loads(report_path.read_text())
    if report["design"].get("game") != "daytona2" or report["design"].get("course") != 1:
        parser.error("Only the beginner-course alpha is supported")
    binding = package_binding(package)
    runtime = ROOT / "runtime/course-play" / runtime_name(package, args.preset, binding)
    try:
        check_runtime(runtime, binding)
    except ValueError as error:
        parser.error(str(error))
    settings = dict(load_settings(), preset=args.preset, render_scale=args.render_scale)
    environment = model_environment(course_environment(settings, runtime), package)
    if "city_scenery" in report:
        environment["DAYTONA_CITY_KEYS"] = "1"
    binary = ROOT / "build/keisho-hd/bin/Keisho.app/Contents/MacOS/Keisho"
    command = [str(binary), "--config", str(runtime / "config"), "--nvram", str(runtime / "saves"),
               "--game", "daytona2", "--graphics-backend", "vulkan", "--render-scale", str(args.render_scale),
               str(package / "daytona2.zip")]
    if args.dry_run:
        print(json.dumps({"argv": command, "cwd": str(runtime), "settings": settings,
                          "model_bank": environment.get("DAYTONA_COURSE_MODEL_BANK"),
                          "input_only_driver": False, "writes_visual_lab_settings": False}, indent=2))
        return 0
    if not binary.is_file():
        parser.error("Missing local emulator build")
    prepare_runtime(runtime, binding)
    build_pack(settings, runtime=runtime, persist_settings=False)
    shutil.copyfile(package / "games.xml", runtime / "games.xml")
    print(f"EXPERIMENTAL {report['design'].get('name', 'CUSTOM COURSE')} — select the beginner/Dome course.", flush=True)
    print("Manual controls: 5 coin, 1 start, arrows steer, Left Ctrl gas, Left Alt brake.", flush=True)
    if "city_scenery" in report:
        print("City controls: A/D steer, W accelerator, S brake (no modifier-key shortcuts).", flush=True)
    print("Click the game window first so it has keyboard focus.", flush=True)
    print("Original ROM, original saves and Visual Lab settings are unchanged. Test driver is OFF.", flush=True)
    print("Validation: automated race evidence; no human playtest or guarantee across all cameras/settings. See COURSE-LAB.txt.", flush=True)
    return subprocess.call(command, cwd=runtime, env=environment)


if __name__ == "__main__":
    raise SystemExit(main())
