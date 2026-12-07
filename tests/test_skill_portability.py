import json
from pathlib import Path
import re
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
NAMES = ("daytona-development", "daytona-city-track", "daytona-race-validation")


def snapshot(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in root.rglob("*") if path.is_file()}


def test_install_complete_bundle_in_unicode_path_and_repeat_without_writes(tmp_path):
    from install_skills import install

    destination = tmp_path / "Belém Project" / ".agents" / "skills"
    result = install(ROOT / "skills", destination)
    assert result["installed"] == list(NAMES)
    before = snapshot(destination)
    mtimes = {path: path.stat().st_mtime_ns for path in destination.rglob("*") if path.is_file()}
    assert install(ROOT / "skills", destination)["unchanged"] == list(NAMES)
    assert snapshot(destination) == before
    assert all(path.stat().st_mtime_ns == modified for path, modified in mtimes.items())
    for name in NAMES:
        assert (destination / name / "SKILL.md").read_bytes() == (ROOT / "skills" / name / "SKILL.md").read_bytes()
    assert (destination / "daytona-development/scripts/status.py").is_file()
    assert not list(destination.rglob("*.pyc"))


def test_dry_run_does_not_create_destination(tmp_path):
    from install_skills import install

    destination = tmp_path / "missing" / "skills"
    assert install(ROOT / "skills", destination, dry_run=True)["would_install"] == list(NAMES)
    assert not destination.parent.exists()


def test_customized_skill_stops_entire_install_before_any_copy(tmp_path):
    from install_skills import install

    destination = tmp_path / "skills"
    custom = destination / NAMES[-1] / "SKILL.md"
    custom.parent.mkdir(parents=True)
    custom.write_text("custom instructions", encoding="utf-8")
    before = snapshot(destination)
    with pytest.raises(ValueError, match="existing|custom"):
        install(ROOT / "skills", destination)
    assert snapshot(destination) == before
    assert not (destination / NAMES[0]).exists()


def test_unrelated_installed_skills_are_untouched(tmp_path):
    from install_skills import install

    destination = tmp_path / "skills"
    unrelated = destination / "unrelated" / "SKILL.md"
    unrelated.parent.mkdir(parents=True)
    unrelated.write_bytes(b"not ours")
    install(ROOT / "skills", destination)
    assert unrelated.read_bytes() == b"not ours"


def test_destination_cannot_overlap_source(tmp_path):
    from install_skills import install

    with pytest.raises(ValueError, match="overlap"):
        install(ROOT / "skills", ROOT / "skills" / "nested")


def test_missing_source_skill_causes_no_partial_install(tmp_path):
    from install_skills import install

    source = tmp_path / "source"
    (source / NAMES[0]).mkdir(parents=True)
    (source / NAMES[0] / "SKILL.md").write_bytes(b"fixture")
    destination = tmp_path / "destination"
    with pytest.raises((ValueError, FileNotFoundError)):
        install(source, destination)
    assert not destination.exists()


def test_existing_destination_file_is_not_replaced(tmp_path):
    from install_skills import install

    destination = tmp_path / "skills"
    destination.write_bytes(b"keep")
    with pytest.raises(ValueError, match="directory"):
        install(ROOT / "skills", destination)
    assert destination.read_bytes() == b"keep"


@pytest.mark.parametrize("location", ["root", "ancestor", "skill"])
def test_symlink_destinations_are_rejected(tmp_path, location):
    from install_skills import install

    outside = tmp_path / "outside"
    outside.mkdir()
    link = tmp_path / "linked"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("Host does not permit creating symlinks")
    if location == "root":
        destination = link
    elif location == "ancestor":
        destination = link / "nested" / "skills"
    else:
        destination = tmp_path / "skills"
        destination.mkdir()
        (destination / NAMES[0]).symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="link"):
        install(ROOT / "skills", destination)
    assert not list(outside.iterdir())


def test_installed_reference_links_resolve_without_original_checkout(tmp_path):
    from install_skills import install

    destination = tmp_path / "skills"
    install(ROOT / "skills", destination)
    for document in destination.rglob("*.md"):
        for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", document.read_text(encoding="utf-8")):
            if "://" in link or link.startswith("#"):
                continue
            target = (document.parent / link.split("#")[0]).resolve()
            assert target.is_relative_to(destination.resolve()), (document, link)
            assert target.exists(), (document, link)


def test_installer_cli_works_outside_checkout_without_shell_activation(tmp_path):
    destination = tmp_path / "Belém Skills"
    result = subprocess.run([sys.executable, str(ROOT / "tools/install_skills.py"),
                             "--destination", str(destination)], cwd=tmp_path, capture_output=True)
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    assert json.loads(result.stdout)["installed"] == list(NAMES)
    result = subprocess.run([sys.executable, str(destination / "daytona-development/scripts/test_status.py")],
                            cwd=tmp_path, capture_output=True)
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")


def test_source_pointers_in_skills_exist():
    for document in (ROOT / "skills").rglob("*.md"):
        for relative in re.findall(r"`((?:tools|tests|assets|docs|examples|patches)/[^`]+)`",
                                   document.read_text(encoding="utf-8")):
            if "*" not in relative:
                assert (ROOT / relative).exists(), (document, relative)
