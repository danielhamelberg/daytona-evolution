"""Install the three Daytona skills for Codex and Qwen Code without replacing existing skills."""

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
NAMES = ("daytona-development", "daytona-city-track", "daytona-race-validation")


def require_directory(path):
    for candidate in (path, *path.parents):
        if candidate.is_symlink() or candidate.is_junction():
            raise ValueError(f"Refusing linked directory: {candidate}")
        if candidate.exists() and not candidate.is_dir():
            raise ValueError(f"Expected a directory: {candidate}")


def skill_files(root):
    require_directory(root)
    if not (root / "SKILL.md").is_file():
        raise ValueError(f"Missing SKILL.md: {root}")
    files = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if "__pycache__" in relative.parts or path.suffix in (".pyc", ".pyo"):
            continue
        if path.is_symlink() or path.is_junction():
            raise ValueError(f"Refusing linked skill resource: {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"Expected a regular skill resource: {path}")
        files[relative] = path.read_bytes()
    return files


def install(source, destination, dry_run=False):
    source = Path(source).expanduser().absolute()
    destination = Path(destination).expanduser().absolute()
    require_directory(destination)
    if (destination.resolve().is_relative_to(source.resolve())
            or source.resolve().is_relative_to(destination.resolve())):
        raise ValueError("Source and destination must not overlap")
    bundles = {name: skill_files(source / name) for name in NAMES}
    pending = []
    unchanged = []
    for name, files in bundles.items():
        target = destination / name
        require_directory(target)
        if target.exists():
            if skill_files(target) != files:
                raise ValueError(f"Refusing to replace existing/custom skill: {target}; review and back it up first")
            unchanged.append(name)
        else:
            pending.append(name)
    if not dry_run:
        destination.mkdir(parents=True, exist_ok=True)
        for name in pending:
            target = destination / name
            target.mkdir()
            for relative, payload in bundles[name].items():
                output = target / relative
                output.parent.mkdir(parents=True, exist_ok=True)
                with output.open("xb") as stream:
                    stream.write(payload)
    return {"destination": str(destination), "installed": [] if dry_run else pending,
            "would_install": pending if dry_run else [], "unchanged": unchanged,
            "scope": "Skill files only; no model, permissions, dependencies or game data changed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=ROOT / ".agents/skills")
    parser.add_argument("--dry-run", action="store_true")
    arguments = parser.parse_args()
    try:
        result = install(ROOT / "skills", arguments.destination, arguments.dry_run)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Cannot install skills: {ascii(str(error))}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
