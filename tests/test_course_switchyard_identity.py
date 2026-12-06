import math
import struct
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_landmarks import encode_beacon, validate_landmarks
from course_model_bank_format import read_bank, write_bank
from course_scene import decode_model
from course_switchyard_identity import ALPHABET, TYPE, append_polygons, identity_polygons, validate_identity
from package_course_models import MARKER
import verify_switchyard_identity


def gate():
    return {"segment": 8, "label": "SWITCHYARD", "accent": [0, 232, 255], "secondary": [240, 40, 174], "ribs": 4}


def course():
    ribbon = [[[-11 + index * 0.1, 0, index * 8], [11 + index * 0.1, 2, index * 8],
               [11 + (index + 1) * 0.1, 2, index * 8 + 8], [-11 + (index + 1) * 0.1, 0, index * 8 + 8]]
              for index in range(192)]
    return {"ribbon": ribbon, "surfaces": [{"vertices": quad} for quad in ribbon]}


@pytest.mark.parametrize("change", [{"segment": True}, {"segment": 9}, {"label": ""}, {"label": " "},
                                     {"label": "lowercase"}, {"label": "A" * 13}, {"accent": [True, 1, 2]},
                                     {"secondary": [0, 256, 1]}, {"ribs": 5}, {"ribs": 1}, {"ribs": True}, {"extra": 1}])
def test_invalid_identity_fields_are_rejected(change):
    with pytest.raises(ValueError):
        validate_identity({"type": TYPE, "gates": [dict(gate(), **change)]})


def test_vector_alphabet_and_policy_dispatch():
    assert set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -") <= set(ALPHABET)
    policy = {"type": TYPE, "gates": [gate()]}
    assert validate_landmarks(policy) == [gate()]
    with pytest.raises(ValueError, match="duplicate"):
        validate_identity({"type": TYPE, "gates": [gate(), gate()]})


def test_native_portals_follow_ribbon_and_clear_road_bounds():
    polygons, report = identity_polygons(course(), gate())
    assert [station["segment"] for station in report["stations"]] == [8, 9, 10, 11]
    assert all(station["center"][2] == station["segment"] * 8 + 4 for station in report["stations"])
    assert report["maximum_underlying_surface_height"] == 2
    assert min(point[1] for polygon in polygons for point in polygon["positions"]) == 10
    assert len(polygons) > 250
    address, origin = 0x508010, [1.25, 0.5, 65.5]
    stream = encode_beacon(polygons, origin)
    decoded, end = decode_model(stream, address, origin, base_offset=address * 4)
    assert end == address * 4 + len(stream)
    assert len(decoded) == len(polygons)
    for actual, expected in zip(decoded, polygons):
        assert actual["header"][0] == 64
        assert actual["header"][1] & ~4 == 0x13
        assert actual["header"][6] == 0x810000
        for vertex, position in zip(actual["vertices"], expected["positions"]):
            assert math.dist(vertex["position"], position) <= math.sqrt(3) / 4096


def test_host_stream_preserved_except_termination_and_appended_faces():
    polygons, _ = identity_polygons(course(), gate())
    address, origin = 0x508010, [0, 0, 0]
    original = encode_beacon(polygons[:2], origin)
    combined, count, terminal = append_polygons(original, address, origin, polygons[2:])
    assert count == 2 and terminal == 92
    prefix = bytearray(original)
    struct.pack_into("<I", prefix, terminal + 4, struct.unpack_from("<I", prefix, terminal + 4)[0] & ~4)
    assert combined[:len(original)] == prefix
    decoded, end = decode_model(combined, address, origin, base_offset=address * 4)
    assert len(decoded) == len(polygons) and end == address * 4 + len(combined)
    with pytest.raises(ValueError, match="trailing"):
        append_polygons(original + b"\x00" * 4, address, origin, polygons)


@pytest.fixture(scope="module")
def container():
    payload = struct.pack("<19I", 0, 4, 0, 0, 0, 0, 0x800000, *([0] * 12))
    entries = [{"address": (MARKER + 64 + index * 76) // 4, "payload": payload,
                "polygons": 1, "renderer_vertices": 3} for index in range(2)]
    regions = {"crom": bytes(0x800000), "banked_crom": bytes(0x4000000), "vrom": bytes(0x4000000)}
    data, regions["vrom"] = write_bank(entries, regions)
    return data, regions, entries


def test_model_bank_read_write_is_byte_exact(container):
    data, regions, expected = container
    entries = read_bank(data, regions)
    assert entries == expected
    output, vrom = write_bank(entries, regions)
    assert output == data and vrom == regions["vrom"]


@pytest.mark.parametrize("offset", [0, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56, 60, 88])
def test_corrupt_bank_cannot_be_decorated(container, offset):
    data, regions, _ = container
    corrupt = bytearray(data)
    corrupt[offset] ^= 1
    with pytest.raises(ValueError):
        read_bank(corrupt, regions)


def test_writer_rejects_changed_ids_and_vertex_budget(container):
    _, regions, entries = container
    changed = [dict(entry) for entry in entries]
    changed[0]["address"] += 1
    with pytest.raises(ValueError, match="model entry"):
        write_bank(changed, regions)
    changed[0] = dict(entries[0], renderer_vertices=5000001)
    with pytest.raises(ValueError, match="model entry"):
        write_bank(changed, regions)


@pytest.mark.parametrize("corruption", [None, "host", "material", "vertex", "culling"])
def test_independent_portal_geometry_audit_rejects_corruption(monkeypatch, corruption):
    authored_course = course()
    polygons, geometry = identity_polygons(authored_course, gate())
    address, origin = 0x508010, [0, 0, 0]
    before = encode_beacon(polygons[:2], origin)
    combined, count, terminal = append_polygons(before, address, origin, polygons)
    output = bytearray(combined)
    if corruption in ("host", "material", "vertex"):
        offset = {"host": 16, "material": len(before) + 24, "vertex": len(before) + 31}[corruption]
        output[offset] ^= 16
    old_entries = [{"address": address, "payload": before, "polygons": 2}]
    new_entries = [{"address": address, "payload": output, "polygons": 2 + len(polygons)}]
    record = dict(geometry, address=address, world_origin=origin, original_bytes=len(before),
                  original_polygons=count, original_terminal_header_offset=terminal, reference_offset=28)
    monkeypatch.setattr(verify_switchyard_identity, "decode_course", lambda *args: authored_course)
    monkeypatch.setattr(verify_switchyard_identity, "inspect_scene", lambda *args: ({1: {"world": origin}}, {}))
    monkeypatch.setattr(verify_switchyard_identity, "ancestor_nodes", lambda *args: {1} if corruption == "culling" else set())
    monkeypatch.setattr(verify_switchyard_identity, "node_offset", lambda *args: 0)
    arguments = (b"", bytes(40), old_entries, new_entries, {"records": [record]}, {"landmarks": {"gates": [gate()]}})
    if corruption:
        with pytest.raises(ValueError):
            verify_switchyard_identity.inspect_geometry(*arguments)
    else:
        result = verify_switchyard_identity.inspect_geometry(*arguments)
        assert result[0]["minimum_vertical_clearance"] >= 8 - 1 / 4096


def test_screenshot_difference_counts_single_channel_changes():
    before = Image.new("RGB", (5, 5))
    after = before.copy()
    for location, color in (((1, 1), (1, 0, 0)), ((2, 1), (0, 1, 0)), ((3, 1), (0, 0, 1))):
        after.putpixel(location, color)
    assert verify_switchyard_identity.image_difference(before, after) == {"bounds": (1, 1, 4, 2), "changed_pixels": 3}
    assert verify_switchyard_identity.image_difference(before, before) == {"bounds": None, "changed_pixels": 0}
