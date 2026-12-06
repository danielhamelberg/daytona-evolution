import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import capture_course
from capture_course import capture_frames


def test_capture_scrubs_all_inherited_test_and_keyboard_inputs():
    keys = ("KEISHO_UI_SCRIPT", "DAYTONA_CITY_KEYS", "DAYTONA_COURSE_DRIVE", "DAYTONA_COURSE_TRACE",
            "DAYTONA_COURSE_SCENE_TRACE", "DAYTONA_COURSE_SCENE_FRAME", "DAYTONA_COURSE_AI_TRACE",
            "DAYTONA_COURSE_ACTOR_TRACE", "DAYTONA_COURSE_MODEL_BANK")
    original = dict.fromkeys(keys, "inherited")
    original["PATH"] = "preserved"
    assert capture_course.clean_capture_environment(original) == {"PATH": "preserved"}
    assert original["DAYTONA_COURSE_DRIVE"] == "inherited"


def test_capture_output_validation_requires_native_trace_and_requested_artifacts(tmp_path):
    from capture_course import verify_outputs, digest
    with pytest.raises(RuntimeError, match="cars.csv"):
        verify_outputs(tmp_path, scene=True, ai=True, actors=True)
    for name in ("cars.csv", "scene.csv", "ai.csv"):
        (tmp_path / name).write_text("frame\n1\n")
    with pytest.raises(RuntimeError, match="actors.csv"):
        verify_outputs(tmp_path, scene=True, ai=True, actors=True)
    (tmp_path / "actors.csv").write_text("frame\n1\n")
    report = verify_outputs(tmp_path, scene=True, ai=True, actors=True)
    assert report["outputs_verified"] is True
    assert report["trace_sha256"] == digest(tmp_path / "cars.csv")


def test_continuous_capture_includes_only_one_uniform_interval():
    from capture_course import continuous_frames
    assert continuous_frames(100, 20, 30, 2) == [20, 22, 24, 26, 28, 30]


@pytest.mark.parametrize("start,end,stride", [(0, 20, 2), (20, 100, 2), (30, 20, 2),
                                               (20, 30, 0), (20, 31, 2), (True, 30, 2)])
def test_continuous_capture_rejects_gaps_and_invalid_bounds(start, end, stride):
    from capture_course import continuous_frames
    with pytest.raises(ValueError):
        continuous_frames(100, start, end, stride)


def test_default_capture_schedule_is_preserved():
    assert capture_frames(6001) == [1800, 3600, 4800, 5100, 5800, 6000]
    assert capture_frames(1) == []
    assert len(capture_frames(21001)) == 18


def test_custom_capture_schedule_is_sorted_and_deduplicated():
    assert capture_frames(7001, [6910, 5800, 6890, 5800]) == [5800, 6890, 6910]


@pytest.mark.parametrize("frames", [[], [0], [-1], [7001], [8000], [1.5], [True]])
def test_custom_capture_schedule_rejects_invalid_frames(frames):
    with pytest.raises(ValueError):
        capture_frames(7001, frames)


def test_scene_trace_defaults_to_frame_6000_and_accepts_override():
    assert capture_course.scene_frame(6001, None, True) == 6000
    assert capture_course.scene_frame(5201, 5200, True) == 5200


@pytest.mark.parametrize("frame_count,requested,enabled", [
    (6000, None, True), (5200, 5200, True), (5201, 0, True),
    (5201, -1, True), (5201, True, True), (5201, 5200, False),
])
def test_scene_frame_rejects_invalid_or_unrequested_trace(frame_count, requested, enabled):
    with pytest.raises(ValueError):
        capture_course.scene_frame(frame_count, requested, enabled)
