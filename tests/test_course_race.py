import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_race import ORIGINAL_PACE, PACE_OFFSET, scale_lap_budget


def test_pace_changes_only_beginner_lap_targets_not_initial_clock():
    source = bytearray(0x800000)
    struct.pack_into(">8I", source, PACE_OFFSET, *ORIGINAL_PACE)
    before = bytes(source)
    changed, report = scale_lap_budget(source, 1.65)
    assert source == before
    actual = struct.unpack_from(">8I", changed, PACE_OFFSET)
    assert actual[::2] == ORIGINAL_PACE[::2]
    assert actual[1::2] == tuple(math.ceil(value * 1.65) for value in ORIGINAL_PACE[1::2])
    assert len(report["rows"]) == 4
    allowed = {PACE_OFFSET + difficulty * 8 + 4 + byte for difficulty in range(4) for byte in range(4)}
    assert all(index in allowed for index, (first, second) in enumerate(zip(before, changed)) if first != second)
    assert scale_lap_budget(source, 1)[0] == before


@pytest.mark.parametrize("scale", [0, 3.1, math.nan, True])
def test_pace_rejects_bad_scale(scale):
    with pytest.raises(ValueError, match="scale"):
        scale_lap_budget(bytes(0x800000), scale)


def test_pace_rejects_unknown_table():
    with pytest.raises(ValueError, match="verified original"):
        scale_lap_budget(bytes(0x800000), 1.65)
