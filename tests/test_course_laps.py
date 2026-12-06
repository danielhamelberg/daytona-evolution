import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_course_laps import finish_evidence, inspect_laps, select_player_samples


@pytest.fixture
def lap_rows():
    rows = []
    for index in range(194):
        segment = (index - 1) % 192
        credit = (index - 1) // 192
        angle = segment * math.tau / 192
        rows.append({"frame": str(index * 6), "segment": str(segment), "credited_laps": str(credit),
                     "raw_laps": str(credit), "player_credited_laps": str(credit),
                     "checkpoint_mask": "2147483648", "checkpoint_required": "2147483648",
                     "x": str(math.cos(angle) * 100), "y": "0", "z": str(math.sin(angle) * 100),
                     "speed": "1", "surface": "0"})
    return rows


def test_full_loop_requires_native_credit_and_continuous_travel(lap_rows):
    laps = inspect_laps(lap_rows)
    assert len(laps) == 1 and laps[0]["passed"]
    assert laps[0]["forward_segment_steps"] == 192


@pytest.mark.parametrize("problem", ["teleport", "missing", "no_credit", "checkpoint", "reverse"])
def test_invalid_lap_evidence_does_not_pass(lap_rows, problem):
    if problem == "teleport":
        lap_rows[50]["x"] = "1000"
    elif problem == "missing":
        del lap_rows[50]
    elif problem == "no_credit":
        lap_rows[-1]["credited_laps"] = "0"
    elif problem == "checkpoint":
        lap_rows[-2]["checkpoint_mask"] = "0"
    else:
        lap_rows[50]["segment"] = "20"
    assert not inspect_laps(lap_rows)[0]["passed"]


def test_partial_lap_is_not_claimed(lap_rows):
    assert inspect_laps(lap_rows[20:]) == []


def test_local_backtracking_is_counted_signed_not_as_an_extra_loop(lap_rows):
    lap_rows[51]["segment"] = "48"
    lap = inspect_laps(lap_rows)[0]
    assert lap["passed"]
    assert lap["forward_segment_steps"] == 193
    assert lap["backward_segment_steps"] == 1
    assert lap["net_segment_steps"] == 192


def test_native_zeroed_start_line_can_include_first_race_lap(lap_rows):
    rows = lap_rows[1:]
    rows[0]["sequence_segment"] = "0"
    assert inspect_laps(rows)[0]["passed"]
    rows[0]["raw_laps"] = "-1"
    assert inspect_laps(rows) == []


def test_finish_requires_clock_flag_counters_and_full_traversals():
    row = {"frame": "19092", "required_laps": "8", "race_clock": "200", "finish_flag": "-1",
           "credited_laps": "8", "player_credited_laps": "8"}
    laps = [{"passed": True}] * 8
    assert finish_evidence([row], laps)["finished_with_time_remaining"]
    assert finish_evidence([row], laps[:7]) is None
    assert finish_evidence([{}], laps) is None
    for key, value in (("race_clock", "0"), ("finish_flag", "0"), ("credited_laps", "7"), ("player_credited_laps", "7")):
        assert finish_evidence([dict(row, **{key: value})], laps) is None


def terminal_rows(lap_rows):
    rows = [dict(row, slot="-1", course="1", scene="17", address="5247104", required_laps="1", race_clock="200", finish_flag="0")
            for row in lap_rows[1:]]
    rows[0]["sequence_segment"] = "0"
    rows[-1].update(scene="18", finish_flag="-1")
    return rows


@pytest.mark.parametrize("scene", ["18", "19"])
def test_immediate_native_finish_state_can_complete_the_final_lap(lap_rows, scene):
    rows = terminal_rows(lap_rows)
    rows[-1]["scene"] = scene
    samples = select_player_samples(rows + [dict(rows[-1], scene="21", frame="5000")])
    assert samples == rows
    laps = inspect_laps(samples)
    assert len(laps) == 1 and laps[0]["passed"]
    assert finish_evidence(samples, laps)["finished_with_time_remaining"]


def test_time_over_does_not_merge_a_later_race(lap_rows):
    rows = terminal_rows(lap_rows)
    failed = dict(rows[-1], scene="23", finish_flag="0", race_clock="-1")
    later = [dict(row, frame=str(int(row["frame"]) + 5000)) for row in rows]
    assert select_player_samples(rows[:-1] + [failed] + later) == rows[:-1]


@pytest.mark.parametrize("field,value", [("scene", "21"), ("frame", "5000"), ("address", "5247200"),
                                         ("required_laps", "2"), ("credited_laps", "2"), ("raw_laps", "2"),
                                         ("player_credited_laps", "2"), ("finish_flag", "0"), ("race_clock", "0")])
@pytest.mark.parametrize("scene", ["18", "19"])
def test_finish_state_does_not_accept_replay_gaps_other_cars_or_bad_counters(lap_rows, field, value, scene):
    rows = terminal_rows(lap_rows)
    rows[-1]["scene"] = scene
    rows[-1][field] = value
    samples = select_player_samples(rows)
    assert samples == rows[:-1]
    assert inspect_laps(samples) == []


@pytest.mark.parametrize("problem", ["teleport", "checkpoint", "reverse", "nonfinite"])
@pytest.mark.parametrize("scene", ["18", "19"])
def test_terminal_crossing_retains_full_lap_continuity_guards(lap_rows, problem, scene):
    rows = terminal_rows(lap_rows)
    rows[-1]["scene"] = scene
    if problem == "teleport":
        rows[-1]["x"] = "1000"
    elif problem == "checkpoint":
        rows[-2]["checkpoint_mask"] = "0"
    elif problem == "reverse":
        rows[50]["segment"] = "20"
    else:
        rows[-1]["x"] = "nan"
    samples = select_player_samples(rows)
    laps = inspect_laps(samples)
    assert not laps[0]["passed"]
    assert finish_evidence(samples, laps) is None
