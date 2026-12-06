import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from analyze_course_trace import native_lap_evidence


def row(frame, segment, credit, raw, global_credit=None):
    return {"frame": str(frame), "segment": str(segment), "credited_laps": str(credit), "raw_laps": str(raw),
            "sequence_segment": str(segment), "checkpoint_mask": "2147483648", "checkpoint_required": "2147483648",
            "player_credited_laps": str(credit if global_credit is None else global_credit)}


def test_segment_wrap_alone_does_not_count_as_native_credit():
    evidence = native_lap_evidence([row(100, 191, 0, 0), row(106, 0, 0, 1)])
    assert evidence["credit_events"] == []


def test_records_native_credit_and_preserves_partial_lap_caveat():
    evidence = native_lap_evidence([row(100, 180, 0, 0), row(106, 191, 0, 0), row(112, 0, 1, 1)])
    assert evidence["credit_events"][0]["credited_change"] == 1
    assert evidence["credit_events"][0]["frame"] == 112
    assert evidence["player_and_global_counters_agree"]
    assert "initial partial lap" in evidence["limitations"]


def test_missing_or_disagreeing_counters_are_not_silently_accepted():
    assert native_lap_evidence([{"frame": "100"}]) is None
    assert native_lap_evidence([]) is None
    evidence = native_lap_evidence([row(100, 12, 1, 1, 0)])
    assert not evidence["player_and_global_counters_agree"]
