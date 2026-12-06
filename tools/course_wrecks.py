"""Preserve native wreck-event placement on the corresponding authored collision surfaces."""

import hashlib
import math
import struct

from course_inspect import SETS, decode_course


CROM_SHA256 = SETS["daytona2"]["sha256"]
GROUPS = ((0xBB6DC, 0xC15AC, 0xC160C, 1116, (1116, 690)),
          (0xBB6FC, 0xC15B4, 0xC1648, 733, (733, 405)),
          (0xBB71C, 0xC15BC, 0xC1684, 882, (641, 639)))
GUARDED_RANGES = ((0x6BB6DC, 0x6BB73C), (0x6C15AC, 0x6C16C0),
                  (0x65C110, 0x65D200), (0x61E91C, 0x61E950), (0x628804, 0x628898))


def map_surface_pose(position, yaw, original, changed):
    from course_surface import mix, quad_weights

    if original == changed:
        return list(position), yaw
    if original[2] == original[3]:
        raise ValueError("Wreck placement requires a verified four-corner surface")
    weights = quad_weights(original, position, tolerance=0.000001)
    if weights is None:
        raise ValueError("Wreck position is outside its verified original collision surface")
    along, across = weights[2] + weights[3], weights[1] + weights[2]

    def tangents(quad):
        return ([(1 - across) * (quad[3][axis] - quad[0][axis]) + across * (quad[2][axis] - quad[1][axis]) for axis in (0, 2)],
                [(1 - along) * (quad[1][axis] - quad[0][axis]) + along * (quad[2][axis] - quad[3][axis]) for axis in (0, 2)])

    original_along, original_across = tangents(original)
    new_along, new_across = tangents(changed)
    determinant = original_along[0] * original_across[1] - original_along[1] * original_across[0]
    if abs(determinant) < 1e-8:
        raise ValueError("Wreck surface has a degenerate horizontal tangent basis")
    direction_x, direction_z = math.sin(yaw * math.tau / 65536), math.cos(yaw * math.tau / 65536)
    along_weight = (direction_x * original_across[1] - direction_z * original_across[0]) / determinant
    across_weight = (original_along[0] * direction_z - original_along[1] * direction_x) / determinant
    transformed_x = along_weight * new_along[0] + across_weight * new_across[0]
    transformed_z = along_weight * new_along[1] + across_weight * new_across[1]
    if math.hypot(transformed_x, transformed_z) < 1e-8:
        raise ValueError("Authored wreck surface collapses its heading")
    heading = round(math.atan2(transformed_x, transformed_z) * 65536 / math.tau) & 65535
    mapped = mix(changed, weights)
    mapped[1] = position[1]
    return list(struct.unpack(">3f", struct.pack(">3f", *mapped))), heading


def compile_wrecks(original, compiled, design):
    if (design.get("game") != "daytona2" or design.get("course") != 1
            or design.get("wrecks") != {"type": "native-surface-wrecks-v1"}):
        raise ValueError("Unsupported native wreck policy")
    if len(original) != 0x800000 or hashlib.sha256(original).hexdigest() != CROM_SHA256:
        raise ValueError("Wreck events do not match the verified BOTE source")
    if len(compiled) != len(original) or any(original[start:end] != compiled[start:end] for start, end in GUARDED_RANGES):
        raise ValueError("Native wreck tables or code were already changed")
    old_course = decode_course(original, "daytona2", 1)
    new_course = decode_course(compiled, "daytona2", 1)
    output, groups = bytearray(compiled), []
    for controller, descriptor, table, controller_surface, surfaces in GROUPS:
        offset = 0x600000 + controller
        if struct.unpack_from(">2I", original, offset + 20) != (0x5C110, descriptor):
            raise ValueError("Unexpected native wreck controller descriptor")
        if struct.unpack_from(">I", original, 0x600000 + descriptor + 4)[0] != table:
            raise ValueError("Unexpected native wreck spawn table")
        records = []
        for address, surface, kind in ((offset + 8, controller_surface, "controller"),
                                      (0x600000 + table, surfaces[0], "wreck"),
                                      (0x600000 + table + 20, surfaces[1], "wreck")):
            position = struct.unpack_from(">3f", original, address)
            yaw = 0 if kind == "controller" else struct.unpack_from(">H", original, address + 14)[0]
            if kind == "wreck" and any(struct.unpack_from(">H", original, address + index)[0] for index in (12, 16)):
                raise ValueError("Unsupported non-level native wreck pose")
            mapped, heading = map_surface_pose(position, yaw, old_course["surfaces"][surface]["vertices"],
                                               new_course["surfaces"][surface]["vertices"])
            struct.pack_into(">3f", output, address, *mapped)
            if kind == "wreck":
                struct.pack_into(">H", output, address + 14, heading)
            records.append({"kind": kind, "position_ram": address - 0x600000, "surface": surface,
                            "original_position": list(position), "position": mapped,
                            "original_yaw": yaw, "yaw": heading if kind == "wreck" else yaw})
        if original[0x600000 + table + 40:0x600000 + table + 60] != bytes(18) + b"\xff\xff":
            raise ValueError("Unexpected native wreck table terminator")
        groups.append({"controller_ram": controller, "descriptor_ram": descriptor, "table_ram": table, "records": records})
    return bytes(output), {
        "type": "native-surface-wrecks-v1", "groups": groups,
        "scope": "Three beginner event anchors and six scripted wreck spawns; native collision-quad coordinates",
        "preserved": "Event gates, segment ranges, pool selection, cleanup tasks/counters, authored Y, pitch and roll",
        "limitations": "Native activation/recovery and natural event occurrence require separate checks"}
