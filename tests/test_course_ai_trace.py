import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from verify_course_ai_trace import inspect_row, native_fields


def test_native_ai_fields_use_per_car_controls_and_guard_route_reads():
    ram, crom = bytearray(0x800000), bytearray(64)
    address = 0x500000
    struct.pack_into(">i", ram, address + 0xC0, -32767)
    struct.pack_into(">I", ram, address + 0x100, 127)
    struct.pack_into(">I", ram, address + 0xBC, 255)
    struct.pack_into(">I", ram, address + 0x118, 0xFF800000)
    struct.pack_into(">f", crom, 12, 0.6)
    fields = native_fields(ram, crom, address)
    assert fields["steering"] == -32767 and fields["throttle"] == 127 and fields["brake"] == 255
    assert fields["route_valid"] == 1 and fields["route_speed"] == pytest.approx(0.6)
    row = {name: format(value, ".9g") if isinstance(value, float) else str(value) for name, value in fields.items()}
    inspect_row(row, fields)
    for name, value in (("steering", "32767"), ("route_speed", "0.9"), ("route_speed", "nan")):
        with pytest.raises(ValueError, match="mismatch"):
            inspect_row(dict(row, **{name: value}), fields)
    for offset in (1, 200 * 28, 65535):
        struct.pack_into(">H", ram, address + 0x116, offset)
        assert native_fields(ram, crom, address)["route_valid"] == 0
    struct.pack_into(">H", ram, address + 0x116, 0)
    struct.pack_into(">I", ram, address + 0x118, 0x200000)
    struct.pack_into(">f", ram, 0x20000C, 0.7)
    assert native_fields(ram, crom, address)["route_speed"] == pytest.approx(0.7)
    struct.pack_into(">I", ram, address + 0x118, 0xFFFFFFFC)
    assert native_fields(ram, crom, address)["route_valid"] == 0
    for bad in (0, 0x500001, 0x7FFFF0):
        with pytest.raises(ValueError, match="car address"):
            native_fields(ram, crom, bad)
