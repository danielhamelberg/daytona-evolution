"""Check the actual Git index against the public-source allowlist and safety rules."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess


FORBIDDEN_ROOTS = {"runtime", "roms", "vendor", "build", "models", "evidence", ".venv", ".publication"}
FORBIDDEN_SUFFIXES = {".bin", ".rom", ".ram", ".crom", ".zip", ".7z", ".png", ".jpg", ".mp4", ".pth", ".safetensors", ".log"}
PRIVATE_CONTENT = re.compile(
    r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-(?:proj-)?[A-Za-z0-9_-]{30,}"
    r"|-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----|/(?:Users|home)/[^/\s\"']+/)")


def git(root, *arguments):
    return subprocess.run(["git", "-C", str(root), *arguments], capture_output=True, check=True).stdout


def audit_index(root):
    root = Path(root)
    entries = []
    for record in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        metadata, raw_path = record.split(b"\t", 1)
        mode, digest, stage = metadata.decode().split()
        name = raw_path.decode("utf-8")
        if mode not in ("100644", "100755") or stage != "0":
            raise ValueError(f"Publication requires regular, resolved files: {name}")
        entries.append((name, digest))
    manifest = json.loads(git(root, "show", ":publication.json"))
    files = manifest.get("files")
    if (manifest.get("format") != "daytona-publication-v1" or not isinstance(files, list)
            or any(not isinstance(name, str) for name in files) or files != sorted(set(files))
            or set(files) != {name for name, _ in entries}):
        raise ValueError("Git index does not match the reviewed publication allowlist")
    hashes = {}
    for name, digest in entries:
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or path.parts[0] in FORBIDDEN_ROOTS
                or path.suffix.lower() in FORBIDDEN_SUFFIXES or name.startswith("assets/daytona2/")
                or any(part in (".env", ".DS_Store", ".git") or part.startswith(".env.") for part in path.parts)):
            raise ValueError(f"Prohibited publication path: {name}")
        payload = git(root, "cat-file", "blob", digest)
        if len(payload) > 1024 * 1024 or b"\0" in payload:
            raise ValueError(f"Binary or oversized staged payload: {name}")
        try:
            content = payload.decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError(f"Non-text staged payload: {name}") from error
        if PRIVATE_CONTENT.search(content):
            raise ValueError(f"Potential secret or personal path in staged file: {name}")
        hashes[name] = hashlib.sha256(payload).hexdigest()
    return {"passed": True, "files": len(hashes), "sha256": hashes,
            "scope": "Staged source snapshot; automated checks supplement, not replace, provenance review"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        report = audit_index(args.root)
    except (ValueError, KeyError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Publication check failed: {error}\n")
    print(json.dumps({key: value for key, value in report.items() if key != "sha256"}))


if __name__ == "__main__":
    main()
