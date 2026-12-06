from pathlib import Path
import struct
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Research probe uses macOS SHA-256 support")


@pytest.fixture(scope="module")
def controller_probe(tmp_path_factory):
    libraries = [ROOT / f"build/keisho-hd/src/lib{name}.a" for name in ("sm2_cpu_ppc", "sm2_cpu_jit", "sm2_core")]
    if not all(path.exists() for path in libraries):
        pytest.skip("Build the pinned Keisho native CPU libraries first")
    output = tmp_path_factory.mktemp("controller-probe") / "probe"
    subprocess.run(["c++", "-std=c++20", "-O2", "-Wall", "-Wextra", "-Werror",
                    "-I", str(ROOT / "vendor/Keisho/src"), str(ROOT / "tools/probe_city_route_controller.cpp"),
                    *map(str, libraries), "-o", str(output)], check=True)
    return output


@pytest.fixture
def unverified_inputs(tmp_path):
    crom, snapshot = tmp_path / "crom", tmp_path / "snapshot"
    crom.write_bytes(bytes(0x800000))
    ram = bytearray(0x800000)
    struct.pack_into(">I", ram, 0x501080 + 0x118, 0xFF800000)
    snapshot.write_bytes(ram)
    return crom, snapshot


def test_controller_rejects_matching_but_unverified_program_images(controller_probe, unverified_inputs):
    result = subprocess.run([str(controller_probe), *map(str, unverified_inputs), "501080"], capture_output=True, text=True)
    assert result.returncode != 0
    assert "revision" in result.stderr


@pytest.mark.parametrize("address", ["2fffff", "7ef001", "7ff000"])
def test_controller_rejects_car_in_reserved_or_stack_memory(controller_probe, unverified_inputs, address):
    result = subprocess.run([str(controller_probe), *map(str, unverified_inputs), address], capture_output=True, text=True)
    assert result.returncode != 0
    assert "Invalid saved car address" in result.stderr
