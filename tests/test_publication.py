import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def stage(root, files):
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    manifest = {"format": "daytona-publication-v1", "files": sorted([*files, "publication.json"])}
    for name, content in {**files, "publication.json": json.dumps(manifest).encode()}.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    subprocess.run(["git", "-C", str(root), "add", "--all"], check=True)


def test_publication_checks_index_not_only_working_tree(tmp_path):
    from check_publication import audit_index

    stage(tmp_path, {"README.md": b"Original source only\n"})
    assert audit_index(tmp_path)["passed"]
    (tmp_path / "README.md").write_bytes(b"not staged")
    assert audit_index(tmp_path)["passed"]


@pytest.mark.parametrize("name,content", [
    ("runtime/capture.txt", b"private"),
    ("source.bin", b"data"),
    ("tools/payload.py", b"\x00\x01"),
    ("notes.md", ("ghp_" + "A" * 36).encode()),
    ("notes.md", ("/Users/" + "private-person/Documents").encode()),
    ("notes.md", ("-----BEGIN " + "RSA PRIVATE KEY-----").encode()),
])
def test_publication_rejects_prohibited_staged_payload(tmp_path, name, content):
    from check_publication import audit_index

    stage(tmp_path, {name: content})
    with pytest.raises(ValueError):
        audit_index(tmp_path)


def test_publication_rejects_files_outside_allowlist(tmp_path):
    from check_publication import audit_index

    stage(tmp_path, {"README.md": b"safe"})
    (tmp_path / "surprise.txt").write_text("unreviewed")
    subprocess.run(["git", "-C", str(tmp_path), "add", "surprise.txt"], check=True)
    with pytest.raises(ValueError, match="allowlist"):
        audit_index(tmp_path)


def test_publication_rejects_symlink_even_when_allowlisted(tmp_path):
    from check_publication import audit_index

    stage(tmp_path, {"link.md": b"placeholder"})
    (tmp_path / "link.md").unlink()
    (tmp_path / "link.md").symlink_to("../private.txt")
    subprocess.run(["git", "-C", str(tmp_path), "add", "link.md"], check=True)
    with pytest.raises(ValueError, match="regular"):
        audit_index(tmp_path)
