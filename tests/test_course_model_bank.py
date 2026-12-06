import hashlib
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from course_model_environment import model_environment
from package_course_models import MARKER, encode_bank
from retime_course_models import timing_changes


@pytest.fixture(scope="module")
def loader(tmp_path_factory):
    directory = tmp_path_factory.mktemp("model-loader")
    binary = directory / "loader"
    subprocess.run(["c++", "-std=c++20", "-Wall", "-Wextra", "-Werror",
                    "-I", str(ROOT / "vendor/Keisho/src"),
                    "-isystem", str(ROOT / "vendor/Keisho/3rdparty/miniz"),
                    "-I", str(ROOT / "build/native-tests/miniz-gen"),
                    str(ROOT / "tests/course_model_bank_harness.cpp"),
                    str(ROOT / "vendor/Keisho/src/hw/model3/course_model_bank.cpp"),
                    str(ROOT / "build/native-tests/libsm2_miniz.a"), "-o", str(binary)], check=True)
    crom = bytes(0x800000)
    bank = bytearray(0x4000000)
    struct.pack_into("<I", bank, 0, 0x1123456)
    payload = struct.pack("<19I", 0, 4, 0, 0, 0, 0, 0x800000, *([0] * 12))
    models = [{"original_model": 0x123456, "polygons": 1, "reference_offsets": [0]}]
    bank, vrom, sidecar = encode_bank(crom, bank, b"\xff" * 0x4000000, models, [payload], [3])
    (directory / "crom").write_bytes(crom)
    (directory / "bank").write_bytes(bank)
    return directory, sidecar, vrom


def run_loader(loader, sidecar=None, vrom=None):
    directory, original_sidecar, original_vrom = loader
    (directory / "models").write_bytes(original_sidecar if sidecar is None else sidecar)
    (directory / "vrom").write_bytes(original_vrom if vrom is None else vrom)
    return subprocess.run([str(directory / "loader"), str(directory / "models"), str(directory / "crom"),
                           str(directory / "bank"), str(directory / "vrom")], capture_output=True, text=True)


def rebind(sidecar, vrom):
    body_crc = zlib.crc32(sidecar[40:])
    struct.pack_into("<I", sidecar, 20, body_crc)
    struct.pack_into("<I", vrom, MARKER + 8, body_crc)
    struct.pack_into("<I", sidecar, 32, zlib.crc32(vrom))


def test_native_loader_accepts_bound_stream_and_lookup(loader):
    result = run_loader(loader)
    assert result.returncode == 0, result.stderr
    assert "first model words: 19" in result.stdout


@pytest.mark.parametrize("offset", [0, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56, 60, 64])
def test_native_loader_rejects_corruption(loader, offset):
    sidecar = bytearray(loader[1])
    sidecar[offset] ^= 1
    result = run_loader(loader, sidecar)
    assert result.returncode == 1


@pytest.mark.parametrize("mutation,expected", [
    ("sharing", "shared vertices"), ("header", "Invalid course model header"),
    ("unterminated", "Unterminated"), ("count", "terminator/count"),
    ("vertices", "vertex budget"), ("offset", "Invalid course model entry"),
    ("address", "Invalid course model entry"), ("payload_crc", "payload checksum"),
    ("truncated", "Truncated course model vertices")])
def test_native_loader_validates_payload_after_checksums(loader, mutation, expected):
    sidecar, vrom = bytearray(loader[1]), bytearray(loader[2])
    if mutation == "sharing":
        struct.pack_into("<I", sidecar, 64, 1)
    elif mutation == "header":
        struct.pack_into("<I", sidecar, 64 + 24, 0)
    elif mutation == "unterminated":
        struct.pack_into("<I", sidecar, 68, 0)
    elif mutation == "count":
        struct.pack_into("<I", sidecar, 56, 2)
    elif mutation == "vertices":
        struct.pack_into("<I", sidecar, 60, 6)
    elif mutation == "offset":
        struct.pack_into("<I", sidecar, 44, 28)
    elif mutation == "address":
        struct.pack_into("<I", sidecar, 40, MARKER // 4)
    elif mutation == "truncated":
        del sidecar[-4:]
        struct.pack_into("<I", sidecar, 16, len(sidecar) - 40)
        struct.pack_into("<I", sidecar, 48, len(sidecar) - 64)
    struct.pack_into("<I", sidecar, 52, zlib.crc32(sidecar[64:]))
    if mutation == "payload_crc":
        sidecar[52] ^= 1
    rebind(sidecar, vrom)
    result = run_loader(loader, sidecar, vrom)
    assert result.returncode == 1
    assert expected in result.stderr


@pytest.mark.parametrize("offset", [0, MARKER, MARKER + 12, MARKER + 16])
def test_native_loader_rejects_wrong_rom(loader, offset):
    vrom = bytearray(loader[2])
    vrom[offset] ^= 1
    assert run_loader(loader, vrom=vrom).returncode == 1


def test_native_loader_rejects_truncated_file(loader):
    assert run_loader(loader, loader[1][:20]).returncode == 1


def package_fixture(path):
    bindings = {"format": "D2MBANK1", "file": "models.bin"}
    for filename, key in (("models.bin", "sha256"), ("daytona2.zip", "archive_sha256"), ("games.xml", "database_sha256")):
        data = filename.encode()
        (path / filename).write_bytes(data)
        bindings[key] = hashlib.sha256(data).hexdigest()
    (path / "course-build.json").write_text(json.dumps({"model_bank": bindings}))


def test_launch_binding_and_inherited_environment(tmp_path):
    package_fixture(tmp_path)
    original = {"DAYTONA_COURSE_MODEL_BANK": "wrong", "KEEP": "yes"}
    assert model_environment(original) == {"KEEP": "yes"}
    assert model_environment(original, tmp_path) == {"KEEP": "yes", "DAYTONA_COURSE_MODEL_BANK": str(tmp_path / "models.bin")}
    assert original["DAYTONA_COURSE_MODEL_BANK"] == "wrong"
    (tmp_path / "course-build.json").write_text("{}")
    assert model_environment(original, tmp_path) == {"KEEP": "yes"}


@pytest.mark.parametrize("filename", ["models.bin", "daytona2.zip", "games.xml"])
def test_launch_binding_rejects_changed_files(tmp_path, filename):
    package_fixture(tmp_path)
    (tmp_path / filename).write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        model_environment({}, tmp_path)


def test_launch_binding_rejects_external_path(tmp_path):
    (tmp_path / "course-build.json").write_text(json.dumps({"model_bank": {"format": "D2MBANK1", "file": "../models.bin"}}))
    with pytest.raises(ValueError, match="declaration"):
        model_environment({}, tmp_path)


def test_timing_revision_rejects_geometry_or_unrelated_code_changes():
    original = bytes(0x800000)
    compiled = bytearray(original)
    compiled[0x5FFF1E] = 1
    design = {"warp": {"type": "example"}, "rolling_start": {"extra_frames": 388}}
    modified = dict(design, rolling_start={"extra_frames": 1000})
    assert timing_changes(design, modified, original, compiled) == [0x5FFF1E]
    with pytest.raises(ValueError, match="Only rolling-start"):
        timing_changes(design, dict(modified, warp={}), original, compiled)
    compiled[0x4201F0] = 1
    with pytest.raises(ValueError, match="unexpected bytes"):
        timing_changes(design, modified, original, compiled)


def test_timing_revision_requires_exact_original_archive(tmp_path, monkeypatch):
    import retime_course_models
    monkeypatch.setattr(retime_course_models, "model_environment", lambda environment, package: environment)
    package = tmp_path / "package"
    package.mkdir()
    (package / "course-build.json").write_text(json.dumps({"model_bank": {}, "source_archive_sha256": "wrong"}))
    archive = tmp_path / "source.zip"
    archive.write_bytes(b"not the bound original archive")
    with pytest.raises(ValueError, match="same original ROM"):
        retime_course_models.retime(package, archive, tmp_path / "design.json", tmp_path / "output")
    assert not (tmp_path / "output").exists()
