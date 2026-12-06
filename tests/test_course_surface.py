import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from course_surface import load_field, mix, quad_weights


@pytest.mark.parametrize("along,across", [(0, 0), (0.25, 0.75), (0.99, 0.01), (1, 1)])
def test_inverse_bilinear_mapping_roundtrip(along, across):
    vertices = [[0, 0, 0], [8, 2, 1], [10, 5, 12], [-2, 1, 10]]
    weights = [(1 - along) * (1 - across), (1 - along) * across, along * across, along * (1 - across)]
    assert quad_weights(vertices, mix(vertices, weights)) == pytest.approx(weights, abs=1e-7)


def test_triangle_inverse_and_outside_rejection():
    triangle = [[0, 0, 0], [8, 2, 0], [0, 1, 10], [0, 1, 10]]
    assert quad_weights(triangle, [2, 99, 5]) == pytest.approx([0.25, 0.25, 0.5, 0])
    assert quad_weights(triangle, [20, 0, 20]) is None
    assert quad_weights([[0, 0, 0]] * 4, [0, 0, 0]) is None


@pytest.fixture
def field(tmp_path):
    design = {"warp": {"start_z": -10, "end_z": 170, "amplitude": 22, "speed_factor": 0.55}}
    sources = [b"bank", b"vrom", b"original", b"compiled"]
    report = {"format": "daytona-native-surface-field-v1", "design": design,
              "records": [{"original": [1, 2, 3], "mapped": [4, 5, 6]}]}
    for key, source in zip(("source_bank_sha256", "source_vrom_sha256", "source_crom_sha256", "compiled_crom_sha256"), sources):
        report[key] = hashlib.sha256(source).hexdigest()
    path = tmp_path / "field.json"
    path.write_text(json.dumps(report))
    return path, design, sources, report


def test_field_maps_known_vertices_and_preserves_outside(field):
    path, design, sources, _ = field
    transform = load_field(path, design, *sources)
    assert transform([1, 2, 3]) == [4, 5, 6]
    transform([1, 2, 3])[0] = 100
    assert transform([1, 2, 3]) == [4, 5, 6]
    assert transform([1, 2, 200]) == [1, 2, 200]


@pytest.mark.parametrize("index", range(4))
def test_field_rejects_mismatched_rom_regions(field, index):
    path, design, sources, _ = field
    sources[index] = b"different"
    with pytest.raises(ValueError, match="does not match"):
        load_field(path, design, *sources)


@pytest.mark.parametrize("problem", ["duplicate", "nonfinite", "dimension"])
def test_field_rejects_invalid_vertices(field, problem):
    path, design, sources, report = field
    if problem == "duplicate":
        report["records"] *= 2
    elif problem == "nonfinite":
        report["records"][0]["mapped"][0] = float("nan")
    else:
        report["records"][0]["mapped"] = [1, 2]
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="vertices|vertex"):
        load_field(path, design, *sources)
