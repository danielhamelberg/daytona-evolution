"""Read the Daytona handoff and selected evidence without launching or editing anything."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath


DEFAULT_LAB = Path.cwd()


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def inspect(lab):
    lab = Path(lab).expanduser().resolve()
    handoff = json.loads((lab / "assets/courses/development-handoff.json").read_text(encoding="utf-8-sig"))
    if handoff.get("format") != "daytona-development-handoff-v1":
        raise ValueError("Unsupported handoff format")
    states = {task["id"]: task["status"] for task in handoff["tasks"]}
    ready = [task for task in handoff["tasks"] if task["status"] == "ready"
             and all(states.get(dependency) == "done" for dependency in task.get("depends_on", []))]
    result = {"scope": "Read-only snapshot; existence and stored results are not fresh gameplay verification",
              "updated": handoff["updated"], "priority": handoff["priority"],
              "next_task": ready[0] if ready else None,
              "artifacts": {}, "warnings": []}
    for task in handoff["tasks"]:
        if task["status"] == "ready" and task not in ready:
            result["warnings"].append(f"Ready task has unfinished or unknown dependencies: {task['id']}")
    for label, relative in handoff["artifacts"].items():
        if (not isinstance(relative, str) or not relative or "\\" in relative
                or PureWindowsPath(relative).drive or PureWindowsPath(relative).root
                or PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts):
            raise ValueError("Artifact path must be project-relative with forward slashes; it escapes portable scope")
        path = (lab / relative).resolve()
        if not path.is_relative_to(lab.resolve()):
            raise ValueError("Artifact path escapes project root")
        result["artifacts"][label] = {"path": relative, "exists": path.exists()}
        if not path.exists():
            result["warnings"].append(f"Missing artifact: {label}")
    route_path = lab / handoff["artifacts"]["belem_route"]
    if route_path.is_file():
        route = json.loads(route_path.read_text(encoding="utf-8-sig"))
        bindings = {}
        for field, artifact in (("source_sha256", "belem_osm"), ("plan_sha256", "city_plan")):
            source = lab / handoff["artifacts"][artifact]
            bindings[field] = source.is_file() and digest(source) == route.get(field)
        result["belem_draft"] = {"status": route.get("status"), "length_metres": route.get("length_metres"),
                                 "source_bindings_match": bindings}
        if not all(bindings.values()):
            result["warnings"].append("Belém draft source bindings are stale or unavailable")
    keyboard_path = lab / handoff["artifacts"]["keyboard_evidence"]
    if keyboard_path.is_file():
        keyboard = json.loads(keyboard_path.read_text(encoding="utf-8-sig"))
        result["stored_keyboard_result"] = {key: keyboard.get(key) for key in
                                             ("passed", "left_with_gas_samples", "right_with_gas_samples", "scope")}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab", type=Path, default=DEFAULT_LAB)
    arguments = parser.parse_args()
    try:
        result = inspect(arguments.lab)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"Cannot inspect handoff: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 1 if result["warnings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
