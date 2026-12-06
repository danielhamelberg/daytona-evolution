import copy
import json
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from test_city_centerline import authored_source
import city_centerline


def adjustable_source(authored_source):
    route_path, design_path, _ = authored_source
    route = json.loads(route_path.read_text())
    route["anchors"] = route["anchors"][:3]
    design = json.loads(design_path.read_text())
    return route, design


def test_authored_offset_changes_road_without_changing_geography(authored_source):
    route, design = adjustable_source(authored_source)
    original = copy.deepcopy(route)
    design["control_adjustments"] = [{"source_index": 3, "offset_metres": [3, 0], "reason": "Corner shaping"}]
    result = city_centerline.build_centerline(route, design)
    assert result["adaptations"]["control_adjustments"] == design["control_adjustments"]
    assert result["validation"]["passed"]
    assert result["primitives"] != city_centerline.build_centerline(route, {key: value for key, value in design.items()
                                                                           if key != "control_adjustments"})["primitives"]
    assert route == original


@pytest.mark.parametrize("adjustment", [
    {"source_index": 0, "offset_metres": [1, 0], "reason": "Anchor"},
    {"source_index": 3, "offset_metres": [31, 0], "reason": "Too far"},
    {"source_index": 3, "offset_metres": [math.nan, 0], "reason": "NaN"},
    {"source_index": 3, "offset_metres": [True, 0], "reason": "Boolean"},
    {"source_index": 3, "offset_metres": [1, 0], "reason": ""},
    {"source_index": 9, "offset_metres": [1, 0], "reason": "Unknown"},
])
def test_authored_offsets_reject_unbound_or_invalid_edits(authored_source, adjustment):
    route, design = adjustable_source(authored_source)
    design["control_adjustments"] = [adjustment]
    with pytest.raises(ValueError, match="adjustment"):
        city_centerline.build_centerline(route, design)


def test_authored_offsets_reject_duplicate_controls(authored_source):
    route, design = adjustable_source(authored_source)
    adjustment = {"source_index": 3, "offset_metres": [1, 0], "reason": "Shape"}
    design["control_adjustments"] = [adjustment, adjustment]
    with pytest.raises(ValueError, match="adjustment"):
        city_centerline.build_centerline(route, design)


def test_document_retains_failed_edits_and_undo_restores_geometry(authored_source):
    from track_studio_model import TrackDocument

    document = TrackDocument(*authored_source[:2])
    initial = copy.deepcopy(document.preview)
    assert initial and not document.can_undo
    document.update(minimum_radius_metres=60)
    assert document.preview is None and "collide" in document.error
    failed_revision = document.revision
    assert document.undo()
    assert document.preview == initial and document.error == ""
    assert document.revision > failed_revision
    assert document.redo() and document.preview is None
    document.undo()
    document.update(minimum_radius_metres=20)
    assert not document.can_redo
    assert document.preview["length_metres"] != initial["length_metres"]
    assert "validation" not in document.preview


def test_document_drag_protects_anchors_and_round_trips(tmp_path):
    from track_studio_model import TrackDocument, load_project

    document = TrackDocument()
    original = copy.deepcopy(document.route)
    control = next(control for control in document.controls() if not control["protected"])
    position = [control["position"][0] + 1, control["position"][1]]
    document.move_control(control["source_index"], position)
    assert document.preview and not document.error
    assert next(item for item in document.controls() if item["source_index"] == control["source_index"])["position"] == position
    project_path = tmp_path / "editable.track.json"
    document.save_project(project_path)
    reopened = load_project(project_path)
    assert reopened.project() == document.project()
    assert reopened.preview == document.preview
    assert document.route == original
    with pytest.raises(ValueError, match="exists"):
        document.save_project(project_path)
    anchor = next(control for control in document.controls() if control["protected"])
    with pytest.raises(ValueError, match="anchor"):
        document.move_control(anchor["source_index"], position)


def test_width_schedule_follows_edited_straight_and_total_length():
    from track_studio_model import TrackDocument

    document = TrackDocument()
    document.update(minimum_radius_metres=18.5)
    assert document.preview, document.error
    preview = document.preview
    widths = document.design()["widths"]
    assert widths[-1]["distance_metres"] == preview["length_metres"]
    assert widths[2]["distance_metres"] == pytest.approx(preview["primitives"][0]["length_metres"] - 40)
    assert widths[3]["distance_metres"] == preview["primitives"][0]["length_metres"]
    assert preview["samples"][0]["width_metres"] == 12


def test_short_straight_does_not_compress_width_ramps(authored_source):
    from track_studio_model import TrackDocument

    document = TrackDocument(*authored_source[:2])
    document.update(waterfront_width_metres=16)
    assert document.preview is None and "80" in document.error


def test_reopen_and_export_reject_changed_source(authored_source, tmp_path):
    from track_studio_model import TrackDocument

    document = TrackDocument(*authored_source[:2])
    project = document.project()
    route_path = authored_source[0]
    route_path.write_text(route_path.read_text() + "\n")
    with pytest.raises(ValueError, match="binding|changed|stale"):
        TrackDocument.from_project(project)
    output = tmp_path / "cannot-export"
    with pytest.raises(ValueError, match="binding|changed|stale"):
        document.export(output)
    assert not output.exists()


def test_save_rejects_stale_binding_before_publishing_project(authored_source, tmp_path):
    from track_studio_model import TrackDocument

    document = TrackDocument(*authored_source[:2])
    design_path = authored_source[1]
    design_path.write_text(design_path.read_text() + "\n")
    output = tmp_path / "stale-project.json"
    with pytest.raises(ValueError, match="binding|changed|stale"):
        document.save_project(output)
    assert not output.exists()


def test_checked_export_matches_current_design_and_preserves_sources(authored_source, tmp_path):
    from track_studio_model import TrackDocument, load_project
    from build_city_centerline import build

    document = TrackDocument(*authored_source[:2])
    sources = {path: path.read_bytes() for path in authored_source}
    document.update(minimum_radius_metres=20)
    output = tmp_path / "checked"
    artifact = document.export(output)
    assert artifact["validation"]["passed"]
    assert artifact["native_binding"] is None
    assert artifact["validation"]["minimum_radius_metres"] == 20
    assert load_project(output / "project.json").state == document.state
    rebuild = tmp_path / "rebuild"
    build(authored_source[0], output / "design.json", rebuild)
    assert (output / "centerline.json").read_bytes() == (rebuild / "centerline.json").read_bytes()
    assert all(path.read_bytes() == content for path, content in sources.items())
    with pytest.raises(ValueError, match="exists"):
        document.export(output)
    document.update(minimum_radius_metres=60)
    with pytest.raises(ValueError, match="collide"):
        document.export(tmp_path / "invalid")
    assert not (tmp_path / "invalid").exists()


def test_preview_does_not_bypass_full_corridor_validation(authored_source, tmp_path):
    from track_studio_model import TrackDocument

    route_path, design_path, _ = authored_source
    design = json.loads(design_path.read_text())
    design["maximum_deviation_metres"] = 3
    design_path.write_text(json.dumps(design))
    document = TrackDocument(route_path, design_path)
    assert document.preview and not document.error
    output = tmp_path / "geographically-invalid"
    with pytest.raises(ValueError, match="deviation"):
        document.export(output)
    assert not output.exists()


@pytest.mark.parametrize("change", [{"road_width_metres": 17}, {"minimum_radius_metres": math.inf},
                                   {"waterfront_width_metres": True}, {"unknown": 1}])
def test_bad_settings_do_not_change_document(authored_source, change):
    from track_studio_model import TrackDocument

    document = TrackDocument(*authored_source[:2])
    before = document.project()
    with pytest.raises(ValueError):
        document.update(**change)
    assert document.project() == before and not document.can_undo
