import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_course_ai import NORMAL_TASK, RETIRED_TASK, inspect_ai_laps


@pytest.fixture
def opponent_lap():
    rows = []
    for index in range(194):
        segment = (index - 1) % 192
        credit = (index - 1) // 192
        angle = segment * math.tau / 192
        rows.append({"frame": str(index * 6), "segment": str(segment), "credited_laps": str(credit),
                     "raw_laps": str(credit), "x": str(math.cos(angle) * 100), "y": "0",
                     "z": str(math.sin(angle) * 100), "speed": "1", "surface": "0", "task": str(NORMAL_TASK)})
    return rows


def test_ai_lap_requires_full_traversal_and_both_native_counters(opponent_lap):
    laps = inspect_ai_laps(opponent_lap)
    assert len(laps) == 1 and laps[0]["passed"]
    assert laps[0]["forward_segment_steps"] == 192
    assert inspect_ai_laps(opponent_lap[10:]) == []


@pytest.mark.parametrize("problem", ["retired", "cleanup_threshold", "counter", "teleport", "reverse", "missing", "nonfinite"])
def test_invalid_opponent_lap_is_never_counted(opponent_lap, problem):
    if problem == "retired":
        opponent_lap[50]["task"] = str(RETIRED_TASK)
    elif problem == "cleanup_threshold":
        opponent_lap[50]["credited_laps"] = "4"
    elif problem == "counter":
        opponent_lap[-1]["raw_laps"] = "0"
    elif problem == "teleport":
        opponent_lap[50]["x"] = "1000"
    elif problem == "reverse":
        opponent_lap[50]["segment"] = "20"
    elif problem == "missing":
        del opponent_lap[50]
    else:
        opponent_lap[50]["speed"] = "nan"
    assert not inspect_ai_laps(opponent_lap)[0]["passed"]
