import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_compile import validate_design
from course_spawn import ARENA_CROM, ARENA_GUEST, HOOK_CROM, HOOK_RAM, cap_spawn_speed
from course_start import branch


def source_crom():
    source = bytearray(b"\xff" * 0x800000)
    struct.pack_into(">5I", source, HOOK_CROM - 8,
                     0x3C40000B, 0xC022FCE8, 0xD02F0044, 0xD02F0034, 0xD02F02C4)
    return bytes(source)


def test_spawn_hook_changes_only_instruction_and_reserved_stub():
    original = source_crom()
    changed, report = cap_spawn_speed(original)
    assert struct.unpack_from(">I", changed, HOOK_CROM)[0] == branch(HOOK_RAM, ARENA_GUEST)
    assert report["arena_bytes"] == 112
    assert changed[:ARENA_CROM] == original[:ARENA_CROM]
    assert changed[ARENA_CROM + 112:HOOK_CROM] == original[ARENA_CROM + 112:HOOK_CROM]
    assert changed[HOOK_CROM + 4:] == original[HOOK_CROM + 4:]
    assert struct.unpack_from(">I", changed, ARENA_CROM + 108)[0] == branch(ARENA_GUEST + 108, HOOK_RAM + 4)


def test_spawn_hook_rejects_changed_code_and_occupied_arena():
    for offset in (HOOK_CROM - 8, HOOK_CROM - 4, HOOK_CROM):
        source = bytearray(source_crom())
        source[offset] ^= 1
        with pytest.raises(ValueError, match="verified BOTE"):
            cap_spawn_speed(source)
    source = bytearray(source_crom())
    source[ARENA_CROM] = 0
    with pytest.raises(ValueError, match="not blank"):
        cap_spawn_speed(source)
    with pytest.raises(ValueError, match="verified BOTE"):
        cap_spawn_speed(bytes(100))


def test_spawn_policy_requires_explicit_supported_design():
    design = {"format": "daytona-course-design-v1", "game": "daytona2", "course": 1,
              "warp": {"type": "xz-shear-sine-cubed", "start_z": -10, "end_z": 170,
                       "amplitude": 22, "speed_factor": 1}, "spawn_speed": {"type": "native-route-cap-v1"}}
    validate_design(design)
    for policy in (None, {}, {"type": "force-speed"}, {"type": "native-route-cap-v1", "speed": 5}):
        with pytest.raises(ValueError, match="spawn-speed"):
            validate_design(dict(design, spawn_speed=policy))
