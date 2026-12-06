import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from probe_course_start import TIMERS, extend_timers
from course_start import ARENA_CROM, ARENA_GUEST, HOOK_CROM, HOOK_RAM, ORIGINAL_INSTRUCTION, branch, extend_course_start


def test_intro_experiment_changes_only_verified_table_words():
    source = bytearray(0x800000)
    for offset, value in TIMERS:
        struct.pack_into(">I", source, offset, value)
    before = bytes(source)
    changed = extend_timers(source, 400)
    assert source == before
    for offset, value in TIMERS:
        assert struct.unpack_from(">I", changed, offset)[0] == value + 400
    allowed = {offset + byte for offset, _ in TIMERS for byte in range(4)}
    assert all(index in allowed for index, (first, second) in enumerate(zip(before, changed)) if first != second)


def test_intro_experiment_rejects_unknown_source_and_invalid_delay():
    with pytest.raises(ValueError, match="verified original"):
        extend_timers(bytes(0x800000), 400)
    for delay in (0, -1, 1801, 0.5):
        with pytest.raises(ValueError, match="delay"):
            extend_timers(bytes(0x800000), delay)


def test_scoped_hook_preserves_shared_table_and_other_bytes():
    source = bytearray(b"\xff" * 0x800000)
    struct.pack_into(">I", source, HOOK_CROM, ORIGINAL_INSTRUCTION)
    before = bytes(source)
    changed, report = extend_course_start(source, 394)
    assert source == before
    assert struct.unpack_from(">I", changed, HOOK_CROM)[0] == branch(HOOK_RAM, ARENA_GUEST)
    assert report["arena_bytes"] == 36
    allowed = set(range(HOOK_CROM, HOOK_CROM + 4)) | set(range(ARENA_CROM, ARENA_CROM + 36))
    assert all(index in allowed for index, (first, second) in enumerate(zip(before, changed)) if first != second)


def test_scoped_hook_rejects_unverified_code_or_occupied_arena():
    with pytest.raises(ValueError, match="verified BOTE"):
        extend_course_start(bytes(0x800000), 394)
    source = bytearray(0x800000)
    struct.pack_into(">I", source, HOOK_CROM, ORIGINAL_INSTRUCTION)
    with pytest.raises(ValueError, match="not blank"):
        extend_course_start(source, 394)
    with pytest.raises(ValueError, match="delay"):
        extend_course_start(source, True)


def test_native_branch_wraps_address_space_and_checks_range():
    instruction = branch(HOOK_RAM, ARENA_GUEST)
    displacement = instruction & 0x03FFFFFC
    if displacement & 0x02000000:
        displacement -= 0x04000000
    assert (HOOK_RAM + displacement) & 0xFFFFFFFF == ARENA_GUEST
    with pytest.raises(ValueError, match="out of range"):
        branch(0, 0x04000000)
    with pytest.raises(ValueError, match="unaligned"):
        branch(0, 3)
