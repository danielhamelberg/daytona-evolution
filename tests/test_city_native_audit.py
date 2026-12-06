import hashlib
import json
import math
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import course_inspect
from city_centerline import fit_fillets
from test_course_compile import routable_course
from test_course_inspect import synthetic_course


@pytest.fixture
def native_source(routable_course, tmp_path, monkeypatch):
    data = bytearray(routable_course)
    for index in range(3):
        struct.pack_into(">2H", data, 0x1008 + index * 4, index, 1)
    source = tmp_path / "crom.bin"
    source.write_bytes(data)
    specification = dict(course_inspect.SETS["daytona2"], sha256=hashlib.sha256(data).hexdigest())
    monkeypatch.setitem(course_inspect.SETS, "daytona2", specification)
    return source


def corridor():
    return {"format": "city-racing-centerline-v1", "name": "fixture", "native_binding": None,
            "projection": {"axes": ["east", "south"], "type": "local-equirectangular-metres"},
            "primitives": fit_fillets([[0, 0], [100, 0], [100, 100], [0, 100], [0, 0]], 18),
            "widths": [{"distance_metres": 0, "width_metres": 12}], "validation": {"passed": True}}


def test_audit_rejects_wrong_revision(native_source):
    from audit_city_native import audit_native

    original = native_source.read_bytes()
    native_source.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match="revision"):
        audit_native(native_source, corridor())


def test_audit_reports_route_wrap_and_surface_ids(native_source):
    from audit_city_native import audit_native

    before = native_source.read_bytes()
    report = audit_native(native_source, corridor())
    assert report["format"] == "city-native-audit-v1"
    assert report["topology"]["segment_count"] == 3
    assert report["topology"]["surface_count"] == 3
    assert len(report["routes"]) == 8
    for lane in report["routes"]:
        assert lane["count"] == 3 and lane["lookahead_count"] == 8
        assert lane["surface_ids"] == [0, 1, 2]
        assert lane["position_wrap_verified"]
        assert lane["lookahead_speed_differs"]
    ranges = {item["name"]: item for item in report["ranges"]}
    assert ranges["road_ribbon"]["length_bytes"] == 3 * 64
    assert ranges["route_0"]["length_bytes"] == 11 * 28
    assert ranges["route_0"]["sha256"] == hashlib.sha256(before[0x3000:0x3000 + 11 * 28]).hexdigest()
    assert report["segment_map"]["segment_ids"] == [0, 1, 2]
    assert native_source.read_bytes() == before


def test_audit_does_not_invent_scale_from_bounds(native_source):
    from audit_city_native import audit_native

    report = audit_native(native_source, corridor())
    assert report["coordinate_scale"]["metres_per_native_unit"] is None
    assert report["coordinate_scale"]["status"] == "unknown"
    assert not report["ready_for_binding"]
    assert "coordinate_scale" in report["unresolved"]
    assert report["precision"]["coordinate_encoding"] == "big-endian IEEE-754 binary32"
    assert report["grid"]["native_xz_domain"] == [-16.0, 16.0]
    assert report["grid"]["upper_bound_exclusive"]


def test_audit_rejects_bad_wrap_even_with_matching_source_hash(native_source, monkeypatch):
    from audit_city_native import audit_native

    data = bytearray(native_source.read_bytes())
    struct.pack_into(">f", data, 0x3000 + 3 * 28, 99)
    native_source.write_bytes(data)
    monkeypatch.setitem(course_inspect.SETS["daytona2"], "sha256", hashlib.sha256(data).hexdigest())
    with pytest.raises(ValueError, match="wrap"):
        audit_native(native_source, corridor())


def test_sampling_plan_bounds_curves_and_limits_straight_length():
    from audit_city_native import sampling_plan

    centerline = corridor()
    report = sampling_plan(centerline, maximum_error_metres=0.1, maximum_span_metres=20)
    stations = report["stations_metres"]
    total = math.fsum(primitive["length_metres"] for primitive in centerline["primitives"])
    assert stations[0] == 0 and stations[-1] == pytest.approx(total)
    assert len(stations) == report["required_segments"] + 1
    assert all(0 < finish - start <= 20 + 1e-8 for start, finish in zip(stations, stations[1:]))
    assert report["maximum_boundary_error_bound_metres"] <= 0.1 + 1e-8
    assert report["arc_segments"] > 4
    assert report["line_segments"] >= 16


def test_sampling_includes_width_transitions_and_bounds_them():
    from audit_city_native import sampling_plan

    centerline = corridor()
    centerline["primitives"] = fit_fillets([[0, 0], [200, 0], [200, 200], [0, 200], [0, 0]], 18)
    total = math.fsum(primitive["length_metres"] for primitive in centerline["primitives"])
    centerline["widths"] = [{"distance_metres": 0, "width_metres": 12},
                            {"distance_metres": 40, "width_metres": 16},
                            {"distance_metres": 124, "width_metres": 16},
                            {"distance_metres": 164, "width_metres": 12},
                            {"distance_metres": total, "width_metres": 12}]
    report = sampling_plan(centerline, maximum_error_metres=0.01, maximum_span_metres=40)
    assert all(any(abs(value - knot) < 1e-8 for value in report["stations_metres"]) for knot in [0, 40, 124, 164, total])
    assert report["maximum_boundary_error_bound_metres"] <= 0.01 + 1e-8
    assert len([value for value in report["stations_metres"] if 0 < value < 40]) >= 12


@pytest.mark.parametrize("error,span", [(0, 20), (math.nan, 20), (0.1, -1), (0.1, True)])
def test_sampling_rejects_invalid_tolerances(error, span):
    from audit_city_native import sampling_plan

    with pytest.raises(ValueError):
        sampling_plan(corridor(), maximum_error_metres=error, maximum_span_metres=span)
