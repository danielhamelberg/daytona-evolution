import csv
import hashlib
import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

SOURCE = Path(__file__).resolve().parents[1] / "runtime/course-research/daytona2"


@pytest.fixture(scope="module")
def original_scene():
    bank = SOURCE / "banked_crom.bin"
    vrom = SOURCE / "vrom.bin"
    if not bank.is_file() or not vrom.is_file():
        pytest.skip("Private original scene ROMs are unavailable")
    return bank.read_bytes(), vrom.read_bytes()


def test_hidden_model_preserves_every_byte_outside_its_verified_header():
    from city_scene_cleanup import hide_models
    from package_course_models import PLACEHOLDER
    source = bytes(range(256)) * 4
    result = hide_models(source, [{"start": 128, "end": 256}])
    assert result[:128] == source[:128]
    assert result[128:204] == PLACEHOLDER
    assert result[204:] == source[204:]


@pytest.mark.parametrize("models", [[{"start": -4, "end": 96}], [{"start": 0, "end": 24}],
                                    [{"start": 0, "end": 256}, {"start": 64, "end": 256}],
                                    [{"start": 1, "end": 100}]])
def test_hidden_models_reject_invalid_or_overlapping_headers(models):
    from city_scene_cleanup import hide_models
    with pytest.raises(ValueError):
        hide_models(bytes(256), models)


def test_giant_tire_cleanup_preserves_car_wheel_streams(original_scene):
    from city_scene_cleanup import remove_dome
    from course_scene import decode_model
    from package_course_models import PLACEHOLDER

    bank, vrom = original_scene
    result, report = remove_dome(bank, vrom)
    tire = report["giant_tire"]
    assert tire["model"] == 0xE0B717
    assert tire["root_index"] == 361
    assert tire["reference_offset"] == 0x504BB4
    assert tire["vrom_start"] == 0x382DC5C
    assert result[tire["vrom_start"]:tire["vrom_start"] + len(PLACEHOLDER)] == PLACEHOLDER
    assert result[tire["vrom_start"] + len(PLACEHOLDER):tire["vrom_end"]] == vrom[tire["vrom_start"] + len(PLACEHOLDER):tire["vrom_end"]]
    assert {model["start"] for model in report["models"] if model["minimum_height"] < 100} == {
        0x382DC5C, 0xE17BAA * 4, *(model["start"] for model in report["giant_flags"]["models"])}
    for model in (0xA32717, 0xA32811, 0xA3290B, 0xA32A05, 0xC9C1A3, 0xC9C44A):
        _, end = decode_model(vrom, model, (0, 0, 0))
        assert result[model * 4:end] == vrom[model * 4:end]
    assert tire["evidence"]["scene_trace_sha256"] == "3e0677a5f76574c7ef14bb85f12662b80a5f529810181682d8a0d46634717ab1"
    assert tire["evidence"]["frame_sha256"] == "3c27c155cad8d97badb41208ce6e665f382f586a2b61725ba3ad25788cdce931"


def test_giant_tire_provenance_matches_saved_frame_5200(original_scene):
    from city_scene_cleanup import remove_dome

    capture_path = Path(__file__).resolve().parents[1] / "runtime/course-research/belem-tire-scene-5200-v1/capture.json"
    if not capture_path.is_file():
        pytest.skip("Private frame-5200 diagnostic capture is unavailable")
    _, report = remove_dome(*original_scene)
    evidence = report["giant_tire"]["evidence"]
    root = Path(__file__).resolve().parents[1]
    if not (root / evidence["scene_trace"]).is_file() or not (root / evidence["frame_capture"]).is_file():
        pytest.skip("Private frame-5200 trace or screenshot is unavailable")
    capture = json.loads(capture_path.read_text())
    assert evidence["frame"] == capture["scene_frame"] == 5200
    assert evidence["capture_package_sha256"] == capture["custom_rom_sha256"]
    assert evidence["capture_binary_sha256"] == capture["binary_sha256"]
    assert hashlib.sha256((root / evidence["scene_trace"]).read_bytes()).hexdigest() == evidence["scene_trace_sha256"]
    assert hashlib.sha256((root / evidence["frame_capture"]).read_bytes()).hexdigest() == evidence["frame_sha256"]
    with (root / evidence["scene_trace"]).open() as source:
        submissions = [row for row in csv.DictReader(source) if int(row["model"]) == 0xE0B717]
    assert len(submissions) == 1
    assert submissions[0]["priority"] == "0"
    assert float(submissions[0]["matrix_13"]) == pytest.approx(46.4993896)


@pytest.mark.parametrize("region,offset,error", [
    ("bank", 0x4E91A4, "tire root"),
    ("bank", 0x504BB4, "tire model reference"),
    ("vrom", 0x382DC5C, "tire model header"),
])
def test_giant_tire_cleanup_rejects_changed_native_binding(original_scene, region, offset, error):
    from city_scene_cleanup import verified_giant_tire

    bank, vrom = original_scene
    if region == "bank":
        changed = bytearray(bank)
        changed[offset] = 0
        bank = bytes(changed)
    else:
        changed = bytearray(vrom)
        changed[offset] = 0
        vrom = bytes(changed)
    with pytest.raises(ValueError, match=error):
        verified_giant_tire(bank, vrom)


def test_dome_cleanup_hash_gate_rejects_unverified_regions_before_decoding():
    from city_scene_cleanup import remove_dome

    with pytest.raises(ValueError, match="verified original scene regions"):
        remove_dome(b"", b"")


def test_dome_cleanup_hash_gate_rejects_modified_original(original_scene):
    from city_scene_cleanup import remove_dome

    bank, vrom = original_scene
    changed = bytearray(bank)
    changed[0x4E91A4] = 0
    with pytest.raises(ValueError, match="verified original scene regions"):
        remove_dome(changed, vrom)


def test_giant_flag_cleanup_changes_only_verified_cloth_headers(original_scene):
    from city_scene_cleanup import remove_dome
    from package_course_models import PLACEHOLDER

    bank, vrom = original_scene
    output, report = remove_dome(bank, vrom)
    flags = report["giant_flags"]
    assert len(flags["models"]) == 60
    assert flags["frame_ids"] == [*range(0x318, 0x354)]
    assert [model["model"] for model in flags["models"]] == [0xB16FF0 + index * 0x23A for index in range(60)]
    assert {model["model"] for model in flags["models"]} & {0xA32717, 0xA32811, 0xA3290B, 0xA32A05} == set()
    for model in flags["models"]:
        start, end = model["start"], model["end"]
        assert output[start:start + len(PLACEHOLDER)] == PLACEHOLDER
        assert output[start + len(PLACEHOLDER):end] == vrom[start + len(PLACEHOLDER):end]
    for model in (0xB1F588, 0xB1F707, 0xB1F886):
        start = model * 4
        assert output[start:start + len(PLACEHOLDER)] == vrom[start:start + len(PLACEHOLDER)]


@pytest.mark.parametrize("region,offset,error", [
    ("bank", 0x4141D8 + 28, "flag root graph"),
    ("vrom", 0xB16FF0 * 4, "flag model headers"),
])
def test_giant_flags_reject_changed_native_binding(original_scene, region, offset, error):
    from city_scene_cleanup import verified_giant_flags

    bank, vrom = original_scene
    changed = bytearray(bank if region == "bank" else vrom)
    changed[offset] ^= 1
    if region == "bank":
        bank = changed
    else:
        vrom = changed
    with pytest.raises(ValueError, match=error):
        verified_giant_flags(bank, vrom)


def test_giant_flags_provenance_matches_native_frame_table_and_trace(original_scene):
    from city_scene_cleanup import verified_giant_flags

    root = Path(__file__).resolve().parents[1]
    capture = root / "runtime/course-research/belem-arcade-city-race-v10"
    crom_path = root / "runtime/course-research/daytona2/crom.bin"
    ram_path = capture / "custom/cars.csv.4800.ram"
    if not all(path.is_file() for path in (capture / "capture.json", capture / "custom/scene.csv",
                                                capture / "custom/frame_005050.png", crom_path, ram_path)):
        pytest.skip("Private frame-5050 flag evidence is unavailable")
    flags = verified_giant_flags(*original_scene)
    evidence = flags["evidence"]
    manifest = json.loads((capture / "capture.json").read_text())
    assert manifest["scene_frame"] == evidence["frame"] == 5050
    assert manifest["custom_rom_sha256"] == evidence["capture_package_sha256"]
    assert manifest["binary_sha256"] == evidence["capture_binary_sha256"]
    assert hashlib.sha256((capture / "custom/scene.csv").read_bytes()).hexdigest() == evidence["scene_trace_sha256"]
    assert hashlib.sha256((capture / "custom/frame_005050.png").read_bytes()).hexdigest() == evidence["frame_sha256"]
    crom = crom_path.read_bytes()
    frame_table = crom[0x6C095E:0x6C095E + 63 * 2]
    assert hashlib.sha256(frame_table).hexdigest() == evidence["crom_frame_table_sha256"]
    assert list(struct.unpack(">63H", frame_table)) == [*range(0x318, 0x357)]
    ram = ram_path.read_bytes()
    assert hashlib.sha256(ram).hexdigest() == evidence["ram_snapshot_sha256"]
    pointers = [struct.unpack_from(">I", ram, 0x7203F0 + frame_id * 4)[0] for frame_id in range(0x318, 0x357)]
    assert [pointer * 4 + 0x2094E0 for pointer in pointers] == [0x4141D8 + index * 40 for index in range(63)]
    with (capture / "custom/scene.csv").open() as source:
        submissions = [row for row in csv.DictReader(source) if int(row["model"]) in (0xB178D8, 0xB1AC0E, 0xB1D896)]
    assert {int(row["model"]) for row in submissions} == {0xB178D8, 0xB1AC0E, 0xB1D896}
    assert len(submissions) == 3
    assert all(row["priority"] == "0" for row in submissions)
    assert {int(row["model"]) for row in submissions} <= {model["model"] for model in flags["models"]}
