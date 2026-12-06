import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_landmarks import ancestor_nodes, append_model, beacon_polygons, encode_beacon, validate_landmarks
from course_scene import decode_model
import verify_course_landmarks


def gate():
    return {"segment": 8, "label": "SWITCHBACK", "accent": [0, 224, 240]}


@pytest.mark.parametrize("change", [{"segment": True}, {"segment": 9}, {"label": "unsupported"},
                                     {"label": " "}, {"label": "SWITCHBACK X"}, {"accent": [0, 256, 1]},
                                     {"accent": [True, 1, 2]}, {"extra": 1}])
def test_invalid_beacon_authoring_is_rejected(change):
    with pytest.raises(ValueError):
        validate_landmarks({"type": "native-apex-beacons-v1", "gates": [dict(gate(), **change)]})


def test_duplicate_beacons_and_wrong_policy_are_rejected():
    for policy in ({"type": "native-apex-beacons-v1", "gates": [gate(), gate()]},
                   {"type": "new-collision", "gates": [gate()]}, {"type": "native-apex-beacons-v1", "gates": []}):
        with pytest.raises(ValueError):
            validate_landmarks(policy)


def authored():
    ribbon = [[[-11, 0, index * 8], [11, 2, index * 8], [11, 2, index * 8 + 8], [-11, 0, index * 8 + 8]]
              for index in range(192)]
    course = {"ribbon": ribbon, "surfaces": [{"vertices": quad} for quad in ribbon]}
    return beacon_polygons(course, gate())


def test_suspended_geometry_clears_all_overlapping_surface_bounds():
    polygons, report = authored()
    assert report["maximum_underlying_surface_height"] == 2
    assert min(point[1] for polygon in polygons for point in polygon["positions"]) == 10
    assert report["minimum_vertical_clearance"] == 8
    assert report["polygons"] == len(polygons) > 60
    assert report["underlying_surface_count"] >= 1
    assert report["right"] == [-1, 0, 0]


def test_native_faces_roundtrip_without_textures_lighting_or_los_collision():
    polygons, _ = authored()
    origin = [3.25, 1.5, 65.75]
    encoded = encode_beacon(polygons, origin)
    data = bytes(0x400000) + encoded
    decoded, end = decode_model(data, 0x100000, origin)
    assert end == len(data) and len(decoded) == len(polygons)
    for actual, expected in zip(decoded, polygons):
        assert actual["header"][1] & 0x13 == 0x13
        assert actual["header"][6] == 0x810000
        assert actual["header"][4] == sum(channel << shift for channel, shift in zip(expected["color"], (24, 16, 8)))
        for vertex, point in zip(actual["vertices"], expected["positions"]):
            assert math.dist(vertex["position"], point) <= math.sqrt(3) / 4096


def test_appending_preserves_existing_native_polygons_except_terminator():
    polygons, _ = authored()
    original = encode_beacon(polygons[:2], [0, 0, 0])
    encoded, count, end, terminal = append_model(bytes(0x400000) + original, 0x100000, [0, 0, 0], polygons[2:])
    assert count == 2 and end == 0x400000 + len(original)
    expected = bytearray(original)
    flags = struct.unpack_from("<I", expected, terminal + 4)[0]
    struct.pack_into("<I", expected, terminal + 4, flags & ~4)
    assert encoded[:len(original)] == expected
    decoded, end = decode_model(bytes(0x400000) + encoded, 0x100000, [0, 0, 0])
    assert len(decoded) == len(polygons) and end == 0x400000 + len(encoded)


def test_ancestor_bounds_include_parent_but_not_siblings():
    nodes = {
        1: {"offset": 40, "words": [2, 0, 0, 0, 0, 0, 0, 2, 4, 0]},
        2: {"offset": 80, "words": [2, 0, 0, 0, 0, 0, 0, 0x1100000, 3, 0]},
        3: {"offset": 120, "words": [2, 0, 0, 0, 0, 0, 0, 0x1100010, 0, 0]},
        4: {"offset": 160, "words": [2, 0, 0, 0, 0, 0, 0, 0x1100020, 0, 0]},
    }
    assert ancestor_nodes(b"", nodes, 108) == {1, 2}
    assert ancestor_nodes(b"", nodes, 148) == {1, 3}
    assert ancestor_nodes(b"", nodes, 188) == {4}


def test_empty_and_out_of_range_geometry_is_rejected():
    with pytest.raises(ValueError, match="Empty"):
        encode_beacon([], [0, 0, 0])
    polygons, _ = authored()
    with pytest.raises(ValueError, match="coordinate"):
        encode_beacon(polygons, [10000, 0, 0])


@pytest.mark.parametrize("corruption", [None, "host", "material", "vertex"])
def test_geometry_audit_rejects_changed_host_material_or_vertex(monkeypatch, corruption):
    polygons, geometry = authored()
    original = encode_beacon(polygons[:1], [0, 0, 0])
    before = bytes(0x400000) + original
    encoded, count, end, terminal = append_model(before, 0x100000, [0, 0, 0], polygons)
    new_address = 0x100100
    after = bytearray(new_address * 4) + encoded
    record = dict(geometry, host_model=0x100000, model=new_address, world_origin=[0, 0, 0],
                  original_polygons=count, original_bytes=end - 0x400000,
                  original_terminal_header_offset=terminal, bytes=len(encoded))
    monkeypatch.setattr(verify_course_landmarks, "beacon_polygons", lambda course, gate: (polygons, geometry))
    monkeypatch.setattr(verify_course_landmarks, "decode_course", lambda *args: {
        "surfaces": [{"vertices": [[-100, 2, 0], [100, 2, 0], [100, 2, 200], [-100, 2, 200]]}]})
    if corruption:
        offset = new_address * 4 + {"host": 16, "material": len(original) + 24, "vertex": len(original) + 30}[corruption]
        after[offset] ^= 16
        with pytest.raises(ValueError):
            verify_course_landmarks.inspect_geometry(b"", before, after, {"records": [record]}, {"landmarks": {"gates": [gate()]}})
    else:
        result = verify_course_landmarks.inspect_geometry(b"", before, after, {"records": [record]}, {"landmarks": {"gates": [gate()]}})
        assert result[0]["minimum_vertical_clearance"] >= 8 - 1 / 4096


def test_preset_trace_prefix_keeps_all_cars_at_the_terminal_frame():
    data = b"frame,slot\n6,-1\n6,0\n12,-1\n12,0\n18,-1\n"
    assert verify_course_landmarks.trace_prefix(data, 12) == b"frame,slot\n6,-1\n6,0\n12,-1\n12,0\n"


@pytest.mark.parametrize("data,last_frame", [(b"frame,slot\n6,-1", 6), (b"frame,slot\n6,-1\n", 12),
                                            (b"frame,slot\n6,-1\n", 7), (b"frame,slot\n12,-1\n6,-1\n", 12)])
def test_preset_prefix_rejects_incomplete_missing_or_out_of_order_samples(data, last_frame):
    with pytest.raises(ValueError):
        verify_course_landmarks.trace_prefix(data, last_frame)
