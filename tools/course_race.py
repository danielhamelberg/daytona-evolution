"""Authored race-time budgets in the verified beginner-only native difficulty table."""

import math
import struct


PACE_OFFSET = 0x6CE058
ORIGINAL_PACE = (3420, 1140, 3420, 1111, 2850, 1083, 2850, 1068)


def scale_lap_budget(crom, scale):
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or not 1 <= scale <= 3:
        raise ValueError("Lap-time budget scale must be finite and between 1 and 3")
    if len(crom) != 0x800000 or struct.unpack_from(">8I", crom, PACE_OFFSET) != ORIGINAL_PACE:
        raise ValueError("Beginner difficulty table does not match verified original data")
    result = bytearray(crom)
    rows = []
    for difficulty in range(4):
        initial, target = ORIGINAL_PACE[difficulty * 2:difficulty * 2 + 2]
        authored = math.ceil(target * scale)
        struct.pack_into(">I", result, PACE_OFFSET + difficulty * 8 + 4, authored)
        rows.append({"difficulty": difficulty, "initial_frames": initial,
                     "original_average_lap_frames": target, "authored_average_lap_frames": authored})
    return bytes(result), {"type": "beginner-lap-budget-v1", "scale": scale, "crom_offset": PACE_OFFSET,
                           "rows": rows, "effect": "Original game computes checkpoint bonuses from this per-course budget; "
                                                    "no running clock, lap or checkpoint counters are patched"}
