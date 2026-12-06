import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_course_ai import NORMAL_TASK, RETIRED_TASK
from verify_course_ai_zones import summarize


def samples():
    row = {"frame": "6", "address": "5242880", "slot": "0", "course": "1", "scene": "17",
           "task": str(NORMAL_TASK), "segment": "20", "raw_laps": "1"}
    control = {"frame": "6", "address": "5242880", "slot": "0", "field_b7": "0",
               "offset_31c": "-8", "steering": "-32767"}
    return row, control


def test_race_and_post_finish_retirements_have_distinct_scopes():
    row, control = samples()
    rows = [row, dict(row, frame="12", task=str(RETIRED_TASK)),
            dict(row, address="5246976", frame="18", scene="21", task=str(RETIRED_TASK))]
    report = summarize(rows, [control], [[0, 34]])
    assert report["race_retirements"] == 1
    assert report["capture_retirements_including_post_finish"] == 2
    assert report["mean_absolute_lateral_request"] == 8
    assert report["saturated_steering_fraction"] == 1


@pytest.mark.parametrize("change", [{"scene": "21"}, {"segment": "0"}, {"segment": "34"},
                                     {"raw_laps": "0"}, {"slot": "-1"}])
def test_nonqualifying_samples_do_not_enter_request_statistics(change):
    row, control = samples()
    with pytest.raises(ValueError, match="No healthy"):
        summarize([dict(row, **change)], [control], [[0, 34]])


def test_invalid_or_missing_controller_samples_are_rejected():
    row, control = samples()
    for controls in ([], [control, control], [dict(control, slot="1")], [dict(control, offset_31c="nan")]):
        with pytest.raises(ValueError):
            summarize([row], controls, [[0, 34]])
