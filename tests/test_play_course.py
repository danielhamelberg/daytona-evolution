import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import play_course
from visual_pack import DEFAULTS


def package(directory, rom=b"rom", model=b"model", database=b"database"):
    directory.mkdir(parents=True)
    (directory / "daytona2.zip").write_bytes(rom)
    (directory / "models.bin").write_bytes(model)
    (directory / "games.xml").write_bytes(database)
    (directory / "course-build.json").write_text(json.dumps({
        "design": {"game": "daytona2", "course": 1, "name": "Synthetic course"}}))
    return directory


def dry_run(monkeypatch, capsys, root, source):
    monkeypatch.setattr(play_course, "ROOT", root)
    monkeypatch.setattr(play_course, "load_settings", lambda: dict(DEFAULTS))
    monkeypatch.setattr(play_course, "model_environment", lambda environment, package: environment)
    monkeypatch.setattr(sys, "argv", ["play_course.py", "--package", str(source), "--dry-run"])
    assert play_course.main() == 0
    return json.loads(capsys.readouterr().out)


def test_runtime_identity_uses_all_package_content_and_not_absolute_path(tmp_path, monkeypatch, capsys):
    first = package(tmp_path / "source-a" / "same-name")
    copy = package(tmp_path / "source-b" / "same-name")
    changed_rom = package(tmp_path / "rom" / "same-name", rom=b"other rom")
    changed_model = package(tmp_path / "model" / "same-name", model=b"other model")
    changed_database = package(tmp_path / "database" / "same-name", database=b"other database")

    paths = [dry_run(monkeypatch, capsys, tmp_path, source)["cwd"]
             for source in (first, copy, changed_rom, changed_model, changed_database)]
    assert paths[0] == paths[1]
    assert len(set(paths)) == 4
    assert Path(paths[0]).name.startswith("same-name-")
    assert Path(paths[0]).name.endswith("-evolution")
    assert not (tmp_path / "runtime/course-play").exists()


def test_runtime_identity_changes_with_course_build_report(tmp_path, monkeypatch, capsys):
    source = package(tmp_path / "source" / "same-name")
    first = dry_run(monkeypatch, capsys, tmp_path, source)["cwd"]
    report = source / "course-build.json"
    content = json.loads(report.read_text())
    content["city_scenery"] = {"keys": [1]}
    report.write_text(json.dumps(content))

    second = dry_run(monkeypatch, capsys, tmp_path, source)["cwd"]
    assert first != second
    assert play_course.package_binding(source)["course_build_sha256"]


def test_binding_guard_reuses_only_matching_runtime_and_preserves_saves(tmp_path):
    first = package(tmp_path / "first")
    runtime = tmp_path / "run"
    binding = play_course.package_binding(first)
    play_course.prepare_runtime(runtime, binding)
    save = runtime / "saves/daytona2.nv"
    save.parent.mkdir()
    save.write_bytes(b"existing progress")

    play_course.prepare_runtime(runtime, binding)
    assert save.read_bytes() == b"existing progress"
    assert json.loads((runtime / "package-binding.json").read_text()) == binding

    changed = package(tmp_path / "changed", database=b"changed")
    with pytest.raises(ValueError, match="different package"):
        play_course.prepare_runtime(runtime, play_course.package_binding(changed))
    assert save.read_bytes() == b"existing progress"
    assert json.loads((runtime / "package-binding.json").read_text()) == binding


def test_binding_guard_rejects_nonempty_unbound_runtime_without_changes(tmp_path):
    source = package(tmp_path / "source")
    runtime = tmp_path / "run"
    runtime.mkdir()
    sentinel = runtime / "games.xml"
    sentinel.write_bytes(b"old installation")

    with pytest.raises(ValueError, match="unbound"):
        play_course.prepare_runtime(runtime, play_course.package_binding(source))
    assert sentinel.read_bytes() == b"old installation"
    assert not (runtime / "package-binding.json").exists()


@pytest.mark.parametrize("writable_path", (
    "saves", "config", "hud", "games.xml", "installed.json",
    "saves/textures", "saves/textures/daytona2/load", "config/keisho.ini",
    "saves/daytona2.nv", "hud/unused.png", "other/link",
))
def test_bound_runtime_rejects_symlink_before_writes(tmp_path, writable_path):
    source = package(tmp_path / "source")
    runtime = tmp_path / "run"
    binding = play_course.package_binding(source)
    play_course.prepare_runtime(runtime, binding)
    external = tmp_path / "external"
    external.write_bytes(b"outside data")
    link = runtime / writable_path
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(external)
    recorded_binding = (runtime / "package-binding.json").read_bytes()

    with pytest.raises(ValueError, match="symlink"):
        play_course.prepare_runtime(runtime, binding)
    assert external.read_bytes() == b"outside data"
    assert link.is_symlink()
    assert (runtime / "package-binding.json").read_bytes() == recorded_binding


def test_bound_runtime_rejects_symlinked_parent(tmp_path):
    source = package(tmp_path / "source")
    real_parent = tmp_path / "real-parent"
    runtime = real_parent / "run"
    binding = play_course.package_binding(source)
    play_course.prepare_runtime(runtime, binding)
    alias = tmp_path / "alias"
    alias.symlink_to(real_parent, target_is_directory=True)

    with pytest.raises(ValueError, match="symlink"):
        play_course.prepare_runtime(alias / "run", binding)
    assert json.loads((runtime / "package-binding.json").read_text()) == binding
