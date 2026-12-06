"""Guarded native rolling-start speed cap from each car's authored route point."""

import struct

from course_start import branch


HOOK_RAM = 0x28590
HOOK_CROM = 0x600000 + HOOK_RAM
ARENA_CROM = 0x5FFE00
ARENA_GUEST = 0xFF800000 + ARENA_CROM
ORIGINAL_INSTRUCTION = 0xD02F0044


def cap_spawn_speed(crom):
    expected = struct.pack(">3I", 0x3C40000B, 0xC022FCE8, ORIGINAL_INSTRUCTION)
    if len(crom) != 0x800000 or crom[HOOK_CROM - 8:HOOK_CROM + 4] != expected:
        raise ValueError("Spawn-speed hook does not match the verified BOTE instructions")
    words = [
        0x3821FFE0, 0x90610000, 0x90810004, 0x7C600026, 0x90610008,
        0x3C600010, 0x88635FC4, 0x2C030001, 0,
        0x806F0118, 0xA08F0116, 0x7C632214, 0x8083000C, 0x9081000C,
        0x2C040000, 0, 0x3C60000B, 0x8063FCE8, 0x7C041840, 0,
        0xC021000C, 0x80610008, 0x7C6FF120, 0x80610000, 0x80810004,
        0x38210020, ORIGINAL_INSTRUCTION, branch(ARENA_GUEST + 27 * 4, HOOK_RAM + 4),
    ]
    for index, opcode in ((8, 0x40820000), (15, 0x40810000), (19, 0x40800000)):
        words[index] = opcode | ((21 - index) * 4)
    stub = struct.pack(">" + "I" * len(words), *words)
    if crom[ARENA_CROM:ARENA_CROM + len(stub)] != b"\xff" * len(stub):
        raise ValueError("Spawn-speed hook arena is not blank")
    result = bytearray(crom)
    struct.pack_into(">I", result, HOOK_CROM, branch(HOOK_RAM, ARENA_GUEST))
    result[ARENA_CROM:ARENA_CROM + len(stub)] = stub
    return bytes(result), {
        "type": "native-route-cap-v1", "hook_crom_offset": HOOK_CROM,
        "arena_crom_offset": ARENA_CROM, "arena_bytes": len(stub),
        "scope": "course 1 at the existing full rolling-start car initializer",
        "effect": "Initial speed is min(stock speed, positive authored route speed); original native stores remain",
        "limitations": "Does not change start positions, route choice, later AI control, collision or retirement"}
