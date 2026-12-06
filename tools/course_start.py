"""Guarded native BOTE rolling-start timer extension, scoped to the authored course."""

import struct


HOOK_RAM = 0x19410
HOOK_CROM = 0x600000 + HOOK_RAM
ARENA_CROM = 0x5FFF00
ARENA_GUEST = 0xFF800000 + ARENA_CROM
ORIGINAL_INSTRUCTION = 0x3C400010


def branch(source, destination):
    displacement = (destination - source + 0x80000000) % 0x100000000 - 0x80000000
    if displacement % 4 or not -(1 << 25) <= displacement < (1 << 25):
        raise ValueError("Native branch is unaligned or out of range")
    return 0x48000000 | (displacement & 0x03FFFFFC)


def extend_course_start(crom, delay):
    if isinstance(delay, bool) or not isinstance(delay, int) or not 1 <= delay <= 1800:
        raise ValueError("Course intro delay must be 1..1800 native frames")
    if len(crom) != 0x800000 or struct.unpack_from(">I", crom, HOOK_CROM)[0] != ORIGINAL_INSTRUCTION:
        raise ValueError("Native rolling-start hook does not match the verified BOTE instruction")
    words = [ORIGINAL_INSTRUCTION, 0x88825FC4, 0x2C040001, 0x40820014,
             0x888262CD, 0x2C040000, 0x41820008, 0x38630000 | delay,
             branch(ARENA_GUEST + 32, HOOK_RAM + 4)]
    stub = struct.pack(">9I", *words)
    if crom[ARENA_CROM:ARENA_CROM + len(stub)] != b"\xff" * len(stub):
        raise ValueError("Native rolling-start code arena is not blank")
    result = bytearray(crom)
    struct.pack_into(">I", result, HOOK_CROM, branch(HOOK_RAM, ARENA_GUEST))
    result[ARENA_CROM:ARENA_CROM + len(stub)] = stub
    report = {"type": "course-scoped-delay-v1", "extra_frames": delay,
              "hook_crom_offset": HOOK_CROM, "arena_crom_offset": ARENA_CROM, "arena_bytes": len(stub),
              "scope": "course byte 0x105FC4 == 1 and full rolling-start mode 0x1062CD != 0",
              "effect": "Adds native intro frames before the existing game transition; no position/progress writes",
              "limitations": "Delay is calibrated to this authored route and speed envelope; other settings need validation"}
    return bytes(result), report
