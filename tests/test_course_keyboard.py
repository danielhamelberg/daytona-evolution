import sys
import json
import subprocess
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from check_course_keyboard import assess, host_preflight


def rows():
    result = []
    for frame, steering, gas, brake in ((5700, 128, 255, 0), (5820, 0, 255, 0), (5928, 255, 255, 0),
                                       (6096, 128, 0, 255), (6300, 128, 0, 0)):
        for sample in range(3):
            result.append({"frame": str(frame + sample * 6), "scene": "17", "course": "1", "slot": "-1",
                           "input_steer": str(steering), "input_accel": str(gas), "input_brake": str(brake), "speed": "0.7"})
    return result


def test_keyboard_check_requires_pedals_both_steering_directions_and_release():
    report = assess(rows())
    assert report["passed"]
    assert report["gas_samples"] == 9
    assert report["left_with_gas_samples"] == report["right_with_gas_samples"] == report["brake_samples"] == 3


@pytest.mark.parametrize("field,value", [("scene", "15"), ("course", "2"), ("slot", "0"),
                                        ("input_steer", "128"), ("input_accel", "0"), ("input_brake", "0")])
def test_keyboard_check_does_not_accept_missing_controls_or_nonplayer_samples(field, value):
    assert not assess([dict(row, **{field: value}) for row in rows()])["passed"]


def test_keyboard_check_rejects_stuck_keys():
    modified = [dict(row, input_accel="255") if int(row["frame"]) >= 6300 else row for row in rows()]
    assert not assess(modified)["passed"]


@pytest.mark.parametrize("trusted,locked,returncode,ready", [(True, False, 0, True), (True, True, 2, False),
                                                           (False, False, 2, False), (True, False, 2, False),
                                                           (True, None, 0, False)])
def test_host_preflight_requires_explicit_unlocked_trusted_session(tmp_path, monkeypatch, trusted, locked, returncode, ready):
    helper = tmp_path / "helper"
    helper.write_bytes(b"bounded helper")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        args, returncode, json.dumps({"accessibility_trusted": trusted, "screen_locked": locked}), ""))
    assert host_preflight(helper, tmp_path) is ready
    report = tmp_path / "keyboard-proof.json"
    assert report.exists() is not ready
    if not ready:
        assert json.loads(report.read_text())["passed"] is False


def test_host_preflight_records_unreadable_session_without_launching(tmp_path, monkeypatch):
    helper = tmp_path / "helper"
    helper.write_bytes(b"bounded helper")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args, 1, "", "No session"))
    assert not host_preflight(helper, tmp_path)
    assert json.loads((tmp_path / "keyboard-proof.json").read_text())["failure"] == "No session"
def test_city_keyboard_keeps_focus_command_outside_key_mapping():
    from check_course_keyboard import native_key_name
    assert native_key_name("focus", True) == "focus"
    assert native_key_name("left", True) == "city-left"
    assert native_key_name("gas", False) == "gas"
