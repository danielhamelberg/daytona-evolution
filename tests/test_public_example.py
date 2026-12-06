import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


def test_synthetic_example_builds_without_roms_or_private_geography(tmp_path):
    from make_city_example import write_example
    from build_city_centerline import build

    source = tmp_path / "example"
    write_example(source)
    route = json.loads((source / "route.json").read_text())
    assert route["name"] == "Synthetic Arcade Loop"
    assert "synthetic" in route["attribution"].lower()
    artifact = build(source / "route.json", source / "design.json", tmp_path / "compiled")
    assert artifact["validation"]["passed"]
    assert artifact["native_binding"] is None
    with pytest.raises(FileExistsError):
        write_example(source)


def test_public_editor_defaults_to_distributable_example():
    from track_studio_model import TrackDocument

    document = TrackDocument()
    assert document.route["name"] == "Synthetic Arcade Loop"
    assert document.preview and not document.error
    assert any(not control["protected"] for control in document.controls())
