import hashlib
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import course_ai_zones
from course_compile import validate_design


def policy(ranges=None):
    return {"type": "native-centerline-zones-v1", "ranges": [[0, 34], [73, 110]] if ranges is None else ranges}


@pytest.mark.parametrize("ranges", [[], [[0, 192]], [[-1, 5]], [[6, 5]], [[True, 5]], [[0, 1.5]],
                                   [[0]], [[0, 10], [10, 20]], [[20, 30], [0, 10]], "all"])
def test_invalid_corner_ranges_are_rejected(ranges):
    with pytest.raises(ValueError):
        course_ai_zones.validate_zones(policy(ranges))


def test_corner_policy_is_explicit():
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1,
              "warp": {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 1},
              "ai_corner_zones": policy()}
    validate_design(design)
    for candidate in (None, {}, dict(policy(), teleport=True), {"type": "disable-collisions", "ranges": [[0, 191]]}):
        with pytest.raises(ValueError):
            validate_design(dict(design, ai_corner_zones=candidate))


@pytest.fixture
def source(monkeypatch):
    original = bytearray(b"\xff" * 0x800000)
    struct.pack_into(">I", original, course_ai_zones.POINTER, course_ai_zones.ORIGINAL_POINTER)
    monkeypatch.setattr(course_ai_zones, "CROM_SHA256", hashlib.sha256(original).hexdigest())
    design = {"game": "daytona2", "course": 1, "ai_corner_zones": policy()}
    return bytes(original), design


def test_zone_compiler_changes_only_beginner_pointer_and_reserved_table(source):
    original, design = source
    compiled = bytearray(original)
    compiled[0] = 123
    changed, report = course_ai_zones.compile_ai_zones(original, compiled, design)
    assert changed[0] == 123 and report["table_bytes"] == 12
    assert struct.unpack_from(">I", changed, course_ai_zones.POINTER)[0] == 0xFF800000 + course_ai_zones.ARENA_START
    assert struct.unpack_from(">6h", changed, course_ai_zones.ARENA_START) == (0, 34, 73, 110, -1, -1)
    allowed = set(range(course_ai_zones.POINTER, course_ai_zones.POINTER + 4))
    allowed.update(range(course_ai_zones.ARENA_START, course_ai_zones.ARENA_START + 12))
    assert all(offset in allowed for offset, (before, after) in enumerate(zip(compiled, changed)) if before != after)


def test_zone_source_code_pointer_and_allocation_guards(source):
    original, design = source
    with pytest.raises(ValueError, match="verified original"):
        course_ai_zones.compile_ai_zones(bytes(10), original, design)
    for offset in (course_ai_zones.POINTER, course_ai_zones.CODE_START, course_ai_zones.ARENA_START):
        changed = bytearray(original)
        changed[offset] ^= 1
        with pytest.raises(ValueError):
            course_ai_zones.compile_ai_zones(original, changed, design)
    with pytest.raises(ValueError, match="beginner"):
        course_ai_zones.compile_ai_zones(original, original, dict(design, course=2))
