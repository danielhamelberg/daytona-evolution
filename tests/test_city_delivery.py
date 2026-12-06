import copy
import csv
import hashlib
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def evidence():
    manifest = {key: key + "-hash" for key in ("binary_sha256", "custom_rom_sha256", "custom_database_sha256",
                                               "model_bank_sha256", "config_sha256", "seed_nvram_sha256")}
    manifest.update(input_only_driver=True, inherited_scripted_input_disabled=True,
                    original_rom_unchanged=True, seed_nvram_unchanged=True,
                    visual_lab_settings_unchanged=True, runs=[{"mode": "custom", "exit_code": 0, "outputs_verified": True}],
                    continuous_frames=list(range(4500, 6801, 2)))
    laps = {"passed_laps": 1, "complete_laps": [{"passed": True, "start_frame": 4956, "end_frame": 6636}],
            "binary_sha256": manifest["binary_sha256"], "rom_sha256": manifest["custom_rom_sha256"]}
    video = {"first_native_frame": 4500, "last_native_frame": 6800, "stride": 2,
             "frame_count": 1151, "decoded_frame_count": 1151, "input_only_driver": True}
    return manifest, laps, video, copy.deepcopy(manifest), copy.deepcopy(laps)


def test_delivery_assessment_requires_continuous_go_to_native_lap_and_same_inputs():
    from verify_city_delivery import assess_delivery

    parts = evidence()
    parts[0]["visual_preset"] = "evolution"
    parts[3]["visual_preset"] = "arcade"
    result = assess_delivery(*parts, first_race_frame=4956)
    assert result["automated_lap_and_restart_passed"]
    assert result["video_lap"] == {"start_frame": 4956, "end_frame": 6636}
    assert result["human_driving_verified"] is False
    assert result["mission_ready"] is False


def test_delivery_rejects_video_that_misses_go_or_lap_credit():
    from verify_city_delivery import assess_delivery

    for key, value in (("first_native_frame", 5000), ("last_native_frame", 6600), ("decoded_frame_count", 1150)):
        parts = evidence()
        parts[2][key] = value
        assert not assess_delivery(*parts, first_race_frame=4956)["automated_lap_and_restart_passed"]


def test_delivery_rejects_inherited_restart_after_package_or_executable_changes():
    from verify_city_delivery import assess_delivery

    for key in ("custom_rom_sha256", "model_bank_sha256", "binary_sha256", "seed_nvram_sha256"):
        parts = evidence()
        parts[3][key] = "different"
        assert not assess_delivery(*parts, first_race_frame=4956)["automated_lap_and_restart_passed"]


def test_delivery_rejects_failed_lap_preservation_or_process():
    from verify_city_delivery import assess_delivery

    parts = evidence()
    parts[4]["complete_laps"][0]["passed"] = False
    assert not assess_delivery(*parts, first_race_frame=4956)["automated_lap_and_restart_passed"]
    parts = evidence()
    parts[0]["original_rom_unchanged"] = False
    assert not assess_delivery(*parts, first_race_frame=4956)["automated_lap_and_restart_passed"]
    parts = evidence()
    parts[3]["runs"][0]["exit_code"] = 1
    assert not assess_delivery(*parts, first_race_frame=4956)["automated_lap_and_restart_passed"]


def test_recorded_run_paths_bind_config_nvram_and_trace_to_own_capture(tmp_path):
    from verify_city_delivery import verify_run_paths

    capture = tmp_path / "capture"
    run_path = capture / "custom"
    package = tmp_path / "package"
    package.mkdir()
    manifest = {}
    for filename, key in (("daytona2.zip", "custom_rom_sha256"),
                          ("games.xml", "custom_database_sha256"),
                          ("models.bin", "model_bank_sha256")):
        content = filename.encode()
        (package / filename).write_bytes(content)
        manifest[key] = hashlib.sha256(content).hexdigest()
    run = {"mode": "custom", "argv": ["Keisho", "--config", str(run_path / "config"),
                                     "--nvram", str(run_path / "saves"), str(package / "daytona2.zip")],
           "trace": str(run_path / "cars.csv")}
    verify_run_paths(capture, run, manifest)
    for changed in ("config", "saves", "cars.csv"):
        altered = copy.deepcopy(run)
        if changed == "config":
            altered["argv"][2] = str(tmp_path / "other/config")
        elif changed == "saves":
            altered["argv"][4] = str(tmp_path / "other/saves")
        else:
            altered["trace"] = str(tmp_path / "other/cars.csv")
        with pytest.raises(ValueError, match="run paths"):
            verify_run_paths(capture, altered, manifest)


def test_recorded_run_rejects_unbound_or_changed_package(tmp_path):
    from verify_city_delivery import verify_run_paths

    capture = tmp_path / "capture"
    run_path = capture / "custom"
    package = tmp_path / "package"
    package.mkdir()
    manifest = {}
    for filename, key in (("daytona2.zip", "custom_rom_sha256"),
                          ("games.xml", "custom_database_sha256"),
                          ("models.bin", "model_bank_sha256")):
        content = filename.encode()
        (package / filename).write_bytes(content)
        manifest[key] = hashlib.sha256(content).hexdigest()
    run = {"argv": ["Keisho", "--config", str(run_path / "config"),
                    "--nvram", str(run_path / "saves"), str(package / "daytona2.zip")],
           "trace": str(run_path / "cars.csv")}

    for argument in ("daytona2.zip", str(tmp_path / "missing/daytona2.zip"),
                     str(package / "games.xml")):
        altered = copy.deepcopy(run)
        altered["argv"][-1] = argument
        with pytest.raises(ValueError, match="package|ROM"):
            verify_run_paths(capture, altered, manifest)

    for filename, key in (("daytona2.zip", "custom_rom_sha256"),
                          ("games.xml", "custom_database_sha256"),
                          ("models.bin", "model_bank_sha256")):
        altered_manifest = dict(manifest, **{key: "different"})
        with pytest.raises(ValueError, match="package|ROM"):
            verify_run_paths(capture, run, altered_manifest)
        path = package / filename
        path.write_bytes(b"changed")
        with pytest.raises(ValueError, match="package|ROM"):
            verify_run_paths(capture, run, manifest)
        path.write_bytes(filename.encode())


def test_recorded_run_rejects_relative_rom_argument_before_manifest_binding(tmp_path):
    from verify_city_delivery import verify_run_paths

    capture = tmp_path / "capture"
    run_path = capture / "custom"
    run = {"argv": ["Keisho", "--config", str(run_path / "config"),
                    "--nvram", str(run_path / "saves"), "daytona2.zip"],
           "trace": str(run_path / "cars.csv")}
    with pytest.raises(ValueError, match="ROM"):
        verify_run_paths(capture, run, {})


def write_go_trace(path, previous_scene="15", previous_frame="100", previous_address="123",
                   previous_credited="0", go_raw="0", go_credited="0", go_player_credited="0"):
    fields = ("frame", "scene", "course", "slot", "address", "is_player", "segment",
              "raw_laps", "credited_laps", "player_credited_laps", "finish_flag")
    previous = dict(zip(fields, (previous_frame, previous_scene, "1", "-1", previous_address,
                                 "1", "191", "-1", previous_credited, "0", "0")))
    opponent = dict(zip(fields, ("100", previous_scene, "1", "4", "456", "0", "70", "0", "0", "0", "0")))
    go = dict(zip(fields, ("106", "17", "1", "-1", "123", "1", "0", go_raw,
                           go_credited, go_player_credited, "0")))
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows((previous, opponent, go))


@pytest.mark.parametrize("previous_scene", ("15", "16"))
def test_go_requires_six_frame_same_car_fresh_transition(tmp_path, previous_scene):
    from verify_city_delivery import first_race_frame

    trace = tmp_path / "cars.csv"
    write_go_trace(trace, previous_scene=previous_scene)
    assert first_race_frame(trace) == 106


@pytest.mark.parametrize("change", ({"previous_scene": "13"}, {"previous_frame": "94"},
                                      {"previous_address": "999"}, {"previous_credited": "1"},
                                      {"go_raw": "1"}, {"go_credited": "1"},
                                      {"go_player_credited": "1"}))
def test_go_rejects_stale_counters_or_unproven_transition(tmp_path, change):
    from verify_city_delivery import first_race_frame

    trace = tmp_path / "cars.csv"
    write_go_trace(trace, **change)
    with pytest.raises(ValueError, match="GO transition"):
        first_race_frame(trace)


@pytest.mark.parametrize("changed_package", (False, True))
def test_copied_capture_cannot_certify_fresh_restart(tmp_path, monkeypatch, changed_package):
    from verify_city_delivery import verify_delivery

    monkeypatch.setattr("verify_city_delivery.verify", lambda capture, mode: {"complete_laps": []})

    primary = tmp_path / "primary"
    run_path = primary / "custom"
    run_path.mkdir(parents=True)
    trace = run_path / "cars.csv"
    write_go_trace(trace)
    checksum = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    frames = (100, 106)
    screenshots = {}
    chain = hashlib.sha256()
    for frame in frames:
        image = run_path / f"frame_{frame:06}.png"
        image.write_bytes(f"frame {frame}".encode())
        screenshots[image.name] = checksum(image)
        chain.update(f"{frame}:{screenshots[image.name]}\n".encode())
    package = tmp_path / "package"
    package.mkdir()
    package_hashes = {}
    for filename, key in (("daytona2.zip", "custom_rom_sha256"),
                          ("games.xml", "custom_database_sha256"),
                          ("models.bin", "model_bank_sha256")):
        path = package / filename
        path.write_bytes(filename.encode())
        package_hashes[key] = checksum(path)
    manifest = {"runs": [{"mode": "custom", "exit_code": 0, "outputs_verified": True,
                          "argv": ["Keisho", "--config", str(run_path / "config"),
                                   "--nvram", str(run_path / "saves"), str(package / "daytona2.zip")],
                          "trace": str(trace), "trace_sha256": checksum(trace), "screenshots": screenshots}],
                "continuous_frames": list(frames), "binary_sha256": "binary-hash", **package_hashes}
    (primary / "capture.json").write_text(json.dumps(manifest))
    restart = tmp_path / "restart"
    shutil.copytree(primary, restart)
    video = tmp_path / "lap.mp4"
    video.write_bytes(b"video")
    video.with_suffix(".json").write_text(json.dumps({
        "capture_manifest_sha256": checksum(primary / "capture.json"), "video_sha256": checksum(video),
        "trace_sha256": checksum(trace), "ordered_frame_hash_chain": chain.hexdigest()}))

    if changed_package:
        (package / "daytona2.zip").write_bytes(b"changed after capture")
    with pytest.raises(ValueError, match="package" if changed_package else "run paths"):
        verify_delivery(primary, restart, video)
