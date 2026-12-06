import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCloseEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from track_studio import TrackStudio


@pytest.fixture(scope="session")
def application():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def studio(application, monkeypatch):
    window = TrackStudio()
    window.show()
    application.processEvents()
    yield window
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Discard)
    window.close()
    application.processEvents()


def screen_point(canvas, control):
    point = canvas.map_to_screen(control["position"])
    return QPoint(round(point.x()), round(point.y()))


def test_real_mouse_drag_commits_once_and_undo_restores(studio, application):
    canvas = studio.map_canvas
    controls = studio.document.controls()
    movable = next(control for control in controls if not control["protected"])
    original = list(movable["position"])
    start = screen_point(canvas, movable)
    finish = start + QPoint(5, 0)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas, finish)
    application.processEvents()
    assert studio.document.revision == 0
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=finish)
    application.processEvents()
    moved = next(control for control in studio.document.controls()
                 if control["source_index"] == movable["source_index"])
    assert studio.document.revision == 1
    assert moved["position"] != original
    assert studio.document.can_undo
    QTest.mouseClick(studio.buttons["undo"], Qt.MouseButton.LeftButton)
    restored = next(control for control in studio.document.controls()
                    if control["source_index"] == movable["source_index"])
    assert restored["position"] == original
    assert studio.document.can_redo


def test_anchor_drag_is_rejected_and_map_zoom_pans(studio, application):
    canvas = studio.map_canvas
    anchor = next(control for control in studio.document.controls() if control["protected"])
    original = list(anchor["position"])
    start = screen_point(canvas, anchor)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas, start + QPoint(15, 5))
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=start + QPoint(15, 5))
    application.processEvents()
    assert studio.document.revision == 0
    assert "protected" in studio.status.text().lower()
    assert next(control for control in studio.document.controls()
                if control["source_index"] == anchor["source_index"])["position"] == original
    scale = canvas.scale
    center = QPoint(canvas.width() // 2, canvas.height() // 2)
    event = QWheelEvent(center, canvas.mapToGlobal(center), QPoint(), QPoint(0, 120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.ScrollUpdate, False)
    QApplication.sendEvent(canvas, event)
    assert canvas.scale > scale
    before = canvas.center
    QTest.mousePress(canvas, Qt.MouseButton.MiddleButton, pos=center)
    QTest.mouseMove(canvas, center + QPoint(20, 10))
    QTest.mouseRelease(canvas, Qt.MouseButton.MiddleButton, pos=center + QPoint(20, 10))
    assert canvas.center != before


def test_invalid_preview_and_checked_export_become_stale_after_edit(studio, application, tmp_path):
    radius = studio.inputs["minimum_radius_metres"]
    radius.setValue(1000)
    application.processEvents()
    assert studio.document.preview is None
    assert "INVALID GEOMETRY" in studio.validation_label.text()
    assert studio.error_label.text()
    assert not studio.buttons["export"].isEnabled()
    QTest.mouseClick(studio.buttons["undo"], Qt.MouseButton.LeftButton)
    assert studio.document.preview is not None
    assert studio.start_export(tmp_path / "checked")
    assert not radius.isEnabled()
    assert not studio.buttons["undo"].isEnabled()
    close_event = QCloseEvent()
    QApplication.sendEvent(studio, close_event)
    assert not close_event.isAccepted()
    assert studio.isVisible()
    for _ in range(600):
        application.processEvents()
        if studio.export_thread is None:
            break
        QTest.qWait(50)
    assert studio.export_thread is None
    assert studio.validation_state == "passed", studio.status.text()
    assert (tmp_path / "checked" / "project.json").exists()
    radius.setValue(18.5)
    application.processEvents()
    assert studio.document.preview is not None
    assert studio.validation_state == "stale"
    assert "STALE VALIDATION" in studio.validation_label.text()


def test_save_and_open_project_actions_use_bound_document(studio, application, tmp_path, monkeypatch):
    project = tmp_path / "saved-project.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(project), ""))
    QTest.mouseClick(studio.buttons["save"], Qt.MouseButton.LeftButton)
    assert project.exists()
    studio.inputs["minimum_radius_metres"].setValue(18.5)
    assert studio.document.state["minimum_radius_metres"] == 18.5
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(project), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Discard)
    QTest.mouseClick(studio.buttons["open"], Qt.MouseButton.LeftButton)
    application.processEvents()
    assert studio.document.state["minimum_radius_metres"] == 18
    assert studio.inputs["minimum_radius_metres"].value() == 18
    assert studio.validation_state == "unvalidated"


def test_unsaved_edits_survive_cancelled_open_and_close(studio, application, tmp_path, monkeypatch):
    project = tmp_path / "baseline.json"
    studio.document.save_project(project)
    studio.inputs["minimum_radius_metres"].setValue(18.5)
    prompts = []

    def cancel(*arguments):
        prompts.append(arguments)
        return QMessageBox.StandardButton.Cancel

    monkeypatch.setattr(QMessageBox, "question", cancel)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(project), ""))
    QTest.mouseClick(studio.buttons["open"], Qt.MouseButton.LeftButton)
    assert len(prompts) == 1
    assert studio.document.state["minimum_radius_metres"] == 18.5
    close_event = QCloseEvent()
    QApplication.sendEvent(studio, close_event)
    assert len(prompts) == 2 and not close_event.isAccepted()
    assert studio.isVisible()
    QTest.mouseClick(studio.buttons["undo"], Qt.MouseButton.LeftButton)
    QApplication.sendEvent(studio, QCloseEvent())
    assert len(prompts) == 2


def test_save_before_open_preserves_the_edited_version(studio, application, tmp_path, monkeypatch):
    import json

    baseline = tmp_path / "baseline.json"
    edited = tmp_path / "edited.json"
    studio.document.save_project(baseline)
    studio.inputs["minimum_radius_metres"].setValue(18.5)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args: QMessageBox.StandardButton.Save)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_args: (str(edited), ""))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(baseline), ""))
    QTest.mouseClick(studio.buttons["open"], Qt.MouseButton.LeftButton)
    assert edited.exists()
    assert json.loads(edited.read_text())["state"]["minimum_radius_metres"] == 18.5
    assert studio.document.state["minimum_radius_metres"] == 18


def test_drag_in_progress_cannot_commit_during_export(studio, application, tmp_path):
    canvas = studio.map_canvas
    movable = next(control for control in studio.document.controls() if not control["protected"])
    start = screen_point(canvas, movable)
    finish = start + QPoint(3, 0)
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(canvas, finish)
    application.processEvents()
    initial_revision = studio.document.revision
    assert studio.start_export(tmp_path / "checked")
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=finish)
    released_revision = studio.document.revision
    for _ in range(600):
        application.processEvents()
        if studio.export_thread is None:
            break
        QTest.qWait(50)
    assert studio.export_thread is None
    assert released_revision == initial_revision
    assert studio.validation_state == "passed", studio.status.text()
