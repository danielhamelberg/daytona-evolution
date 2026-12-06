"""Author the game's existing centerline-request zones for custom beginner corners."""

import hashlib
import struct

from course_inspect import SETS


CROM_SHA256 = SETS["daytona2"]["sha256"]
POINTER = 0x6AFC74
ORIGINAL_POINTER = 0xAFC84
CODE_START, CODE_END = 0x62770C, 0x627770
ARENA_START, ARENA_END = 0x5FFC00, 0x5FFD00


def validate_zones(policy):
    if not isinstance(policy, dict) or set(policy) != {"type", "ranges"} or policy["type"] != "native-centerline-zones-v1":
        raise ValueError("Invalid native AI corner-zone policy")
    ranges = policy["ranges"]
    if not isinstance(ranges, list) or not 1 <= len(ranges) <= 63:
        raise ValueError("AI corner zones require 1..63 segment ranges")
    previous = -1
    for pair in ranges:
        if (not isinstance(pair, list) or len(pair) != 2 or any(isinstance(value, bool) or not isinstance(value, int) for value in pair)
                or not previous < pair[0] <= pair[1] < 192):
            raise ValueError("AI corner-zone ranges must be ordered, disjoint beginner segments")
        previous = pair[1]
    return ranges


def compile_ai_zones(original, compiled, design):
    if design.get("game") != "daytona2" or design.get("course") != 1:
        raise ValueError("AI corner zones support only verified beginner course data")
    ranges = validate_zones(design.get("ai_corner_zones"))
    if len(original) != 0x800000 or hashlib.sha256(original).hexdigest() != CROM_SHA256:
        raise ValueError("AI corner zones require the verified original BOTE source")
    if (len(compiled) != len(original) or compiled[CODE_START:CODE_END] != original[CODE_START:CODE_END]
            or struct.unpack_from(">I", compiled, POINTER)[0] != ORIGINAL_POINTER):
        raise ValueError("AI corner-zone dispatch or pointer was already changed")
    if compiled[ARENA_START:ARENA_END] != b"\xff" * (ARENA_END - ARENA_START):
        raise ValueError("AI corner-zone table arena is not blank")
    table = b"".join(struct.pack(">2h", *pair) for pair in ranges) + struct.pack(">2h", -1, -1)
    output = bytearray(compiled)
    struct.pack_into(">I", output, POINTER, 0xFF800000 + ARENA_START)
    output[ARENA_START:ARENA_START + len(table)] = table
    return bytes(output), {"type": "native-centerline-zones-v1", "ranges": ranges, "pointer_crom": POINTER,
                           "table_crom": ARENA_START, "table_bytes": len(table),
                           "effect": "Original 0x2770C clears the lateral request at car +0x31C and sets its existing zone bit",
                           "preserved": "Steering, braking, collision, retirement and lap logic; all other courses' tables",
                           "limitations": "Native corner discipline, not forced car positioning or a hard prohibition on passing"}
