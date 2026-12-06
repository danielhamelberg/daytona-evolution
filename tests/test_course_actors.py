import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_course_actors import envelope, inspect_frame_coverage, inspect_snapshot, native_rows, road_clearance


def snapshot():
    ram = bytearray(0x800000)
    ram[0x105FC4] = 1
    ram[0x105005] = 17
    for location, address in ((0x1058C4, 0x500000), (0x1058E4, 0x400000),
                              (0x105940, 0x401000), (0x105898, 0x402000)):
        struct.pack_into(">I", ram, location, address)
    struct.pack_into(">H", ram, 0x400014, 78)
    struct.pack_into(">i", ram, 0x401058, -2)
    struct.pack_into(">I", ram, 0x402000, 0x10008)
    ram[0x402F4D] = 7
    for index in range(119):
        struct.pack_into(">I", ram, 0x500008 + index * 128, 128)
        struct.pack_into(">I", ram, 0xBA8DC + index * 32 + 20, 0x56068)
    return ram


def test_snapshot_matches_all_bytes_and_independent_native_globals():
    ram = snapshot()
    fields = native_rows(ram)
    assert len(fields) == 119 and fields[118]["address"] == 0x500000 + 118 * 128
    assert fields[0]["camera_segment"] == 78 and fields[0]["controller_pause"] == -2
    assert fields[0]["player_flags"] == 0x10008 and fields[0]["player_camera_state"] == 7
    rows = [{key: str(value) for key, value in row.items()} for row in fields.values()]
    assert inspect_snapshot(rows, ram) == 119
    for key, value in (("initializer", "0"), ("object_hex", "00" * 128), ("camera_segment", "79")):
        changed = [dict(rows[0], **{key: value}), *rows[1:]]
        with pytest.raises(ValueError, match="mismatch"):
            inspect_snapshot(changed, ram)
    for changed in (rows[:-1], [rows[0], *rows[:-1]]):
        with pytest.raises(ValueError, match="Incomplete or duplicate"):
            inspect_snapshot(changed, ram)


@pytest.mark.parametrize("address", [0, 0x500001, 0x800000 - 119 * 128 + 4])
def test_bad_pool_is_rejected(address):
    ram = snapshot()
    struct.pack_into(">I", ram, 0x1058C4, address)
    with pytest.raises(ValueError, match="pool"):
        native_rows(ram)


def test_optional_native_pointers_have_explicit_sentinels():
    ram = snapshot()
    for location in (0x1058E4, 0x105940, 0x105898):
        struct.pack_into(">I", ram, location, 0x7FFFFC)
    fields = native_rows(ram)[0]
    assert fields["camera_segment"] == -1 and fields["controller_pause"] == -1
    assert fields["player_flags"] == 0 and fields["player_camera_state"] == 255
    struct.pack_into(">I", ram, 0x500008, 0)
    assert len(native_rows(ram)) == 118
    ram[0x105FC4] = 2
    with pytest.raises(ValueError, match="beginner"):
        native_rows(ram)


def actor(initializer=0x56068):
    obj = bytearray(128)
    orbit = initializer == 0x56068
    struct.pack_into(">II", obj, 8, 128, 0x56110 if orbit else 0x56F78)
    struct.pack_into(">I", obj, 20, 0xC03EA if orbit else 0xC0424)
    struct.pack_into(">3f", obj, 28, 10, 20, 30)
    struct.pack_into(">f", obj, 0x38, 15)
    obj[0x60] = 1
    return obj, {"initializer": str(initializer), "object_hex": obj.hex()}


def geometry():
    return {pointer: {"radius_xz": 9, "minimum_y": -6, "maximum_y": 7}
            for pointer in (0xC03EA, 0xC0424, 0xC0446)}


def test_orbit_envelope_includes_full_orbit_not_only_stored_anchor():
    _, row = actor()
    shape = envelope(row, geometry())
    assert shape["radius_xz"] == 24 and shape["minimum_y"] == 14
    assert road_clearance(shape, [([33, 2, 29], [35, 3, 31])]) == (11, 0)
    assert road_clearance(shape, [([35, 2, 29], [36, 3, 31])]) is None
    assert road_clearance(shape, [([33, 2, 29], [35, 15, 31])]) == (-1, 0)


def test_follower_bounds_include_bob_even_in_paused_task():
    obj, row = actor(0x56EC4)
    shape = envelope(row, geometry())
    assert shape["radius_xz"] == 9 and shape["minimum_y"] == 12.5 and shape["maximum_y"] == 28.5
    struct.pack_into(">I", obj, 12, 0x57280)
    assert envelope(dict(row, object_hex=obj.hex()), geometry()) == shape
    obj[0x60] = 0
    assert envelope(dict(row, object_hex=obj.hex()), geometry()) is None
    assert envelope(dict(row, initializer=str(0x56AB8)), geometry()) is None


@pytest.mark.parametrize("offset,layout,value", [(8, ">I", 64), (12, ">I", 0), (20, ">I", 0xC0424),
                                               (28, ">f", math.nan), (0x38, ">f", -1), (0x38, ">f", math.inf)])
def test_unverified_or_nonfinite_actor_states_are_rejected(offset, layout, value):
    obj, row = actor()
    struct.pack_into(layout, obj, offset, value)
    with pytest.raises(ValueError):
        envelope(dict(row, object_hex=obj.hex()), geometry())


def test_frame_coverage_allows_native_non_course_transition_but_not_missing_samples():
    rows = [{"slot": "-1", "course": course, "frame": str(frame), "scene": scene}
            for frame, course, scene in ((6, "1", "13"), (12, "174", "13"), (18, "1", "16"), (24, "1", "17"))]
    assert inspect_frame_coverage({6, 18, 24}, rows) == 2
    for frames in ({6, 18}, {6, 12, 18, 24}, {18, 24}):
        with pytest.raises(ValueError, match="cover"):
            inspect_frame_coverage(frames, rows)
