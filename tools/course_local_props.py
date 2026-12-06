"""Rigidly place verified native animated props along the authored beginner deformation."""

import hashlib
import struct

from course_compile import transform_heading, transform_point
from course_inspect import SETS


CROM_SHA256 = SETS["daytona2"]["sha256"]
LIST_START, LIST_END = 0x6BA8DC, 0x6BB7BC
FUNCTION_COUNTS = {0x54AC8: 5, 0x57868: 3}
CODE_RANGES = ((0x652BE0, 0x652D04), (0x654AC8, 0x654C4C), (0x657868, 0x6579E4))


def compile_local_props(original, compiled, design):
    if (design.get("game") != "daytona2" or design.get("course") != 1
            or design.get("local_props") != {"type": "native-rigid-props-v1"}):
        raise ValueError("Unsupported local-prop design")
    if len(original) != 0x800000 or hashlib.sha256(original).hexdigest() != CROM_SHA256:
        raise ValueError("Local props do not match the verified BOTE source")
    if len(compiled) != len(original) or any(original[start:end] != compiled[start:end]
                                           for start, end in (*CODE_RANGES, (LIST_START, LIST_END + 4))):
        raise ValueError("Local-prop loader, animation code or object list was already changed")
    if struct.unpack_from(">I", original, LIST_END)[0] != 0xFFFFFFFF:
        raise ValueError("Unexpected beginner object-list terminator")
    output = bytearray(compiled)
    counts = dict.fromkeys(FUNCTION_COUNTS, 0)
    records = []
    for offset in range(LIST_START, LIST_END, 32):
        function = struct.unpack_from(">I", original, offset + 20)[0]
        if function not in FUNCTION_COUNTS:
            continue
        counts[function] += 1
        if original[offset] != 0 or struct.unpack_from(">I", original, offset + 4)[0] != 0:
            raise ValueError("Unsupported local-prop loader flags or non-yaw rotation")
        position = struct.unpack_from(">3f", original, offset + 8)
        yaw = struct.unpack_from(">H", original, offset + 2)[0]
        transformed = transform_point(position, design["warp"])
        transformed_yaw = transform_heading(yaw, position, design["warp"])
        struct.pack_into(">3f", output, offset + 8, *transformed)
        struct.pack_into(">H", output, offset + 2, transformed_yaw)
        records.append({"record_ram": offset - 0x600000, "function": function,
                        "original_position": list(position), "position": transformed,
                        "original_yaw": yaw, "yaw": transformed_yaw,
                        "changed": list(position) != transformed or yaw != transformed_yaw})
    if counts != FUNCTION_COUNTS:
        raise ValueError("Unexpected local-prop function counts")
    return bytes(output), {
        "type": "native-rigid-props-v1", "records": records,
        "changed_records": sum(record["changed"] for record in records),
        "scope": "Eight verified local animated objects; native position and yaw only",
        "preserved": "Animation phase, frame tables, task code, visibility IDs and local meshes",
        "limitations": "Rigid anchors/tangents, not a vertex shear; procedural actors and wreck scripts remain separate"}
