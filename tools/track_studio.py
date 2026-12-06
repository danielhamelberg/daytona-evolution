#!/usr/bin/env python3
"""Local editor for an offline, source-bound racing corridor."""

import math
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QPushButton, QSlider, QSplitter, QVBoxLayout,
    QWidget,
)

from track_studio_model import TrackDocument, load_project


ROOT = Path(__file__).resolve().parents[1]


def road_edges(samples):
    edges = [[], []]
    for sample in samples:
        position = sample["position"]
        tangent = sample["tangent"]
        half_width = sample["width_metres"] / 2
        normal = (-tangent[1], tangent[0])
        for side, edge in zip((-1, 1), edges):
            edge.append((position[0] + side * normal[0] * half_width,
                         position[1] + side * normal[1] * half_width))
    return edges


class MapCanvas(QWidget):
    edited = Signal()

    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.setMinimumSize(500, 450)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.scale = 1.0
        self.center = QPointF()
        self._fitted = False
        self._drag_source = None
        self._drag_position = None
        self._pan_origin = None
        self._pan_center = None
        self._pan_button = None
        self._hover_source = None
        self._editing_enabled = True

    def set_editing_enabled(self, enabled):
        self._editing_enabled = enabled
        if not enabled:
            self._drag_source = None
            self._drag_position = None
            self._pan_origin = None
            self._pan_center = None
            self._pan_button = None
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def fit(self):
        points = self.document.route["route_xz_metres"]
        bounds = QRectF(QPointF(min(point[0] for point in points), min(point[1] for point in points)),
                        QPointF(max(point[0] for point in points), max(point[1] for point in points)))
        self.center = bounds.center()
        self.scale = min((self.width() - 70) / max(bounds.width(), 1),
                         (self.height() - 70) / max(bounds.height(), 1))
        self.scale = max(self.scale, 0.001)
        self._fitted = True
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._fitted:
            self.fit()

    def map_to_screen(self, position):
        return QPointF(self.width() / 2 + (position[0] - self.center.x()) * self.scale,
                       self.height() / 2 + (position[1] - self.center.y()) * self.scale)

    def screen_to_map(self, position):
        return [self.center.x() + (position.x() - self.width() / 2) / self.scale,
                self.center.y() + (position.y() - self.height() / 2) / self.scale]

    def control_at(self, position):
        closest = None
        distance = 12.0
        for control in self.document.controls():
            delta = self.map_to_screen(control["position"]) - position
            measured = math.hypot(delta.x(), delta.y())
            if measured < distance:
                closest = control
                distance = measured
        return closest

    def mousePressEvent(self, event):
        if not self._editing_enabled:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            control = self.control_at(event.position())
            if control is not None:
                if control["protected"]:
                    self.window().show_notice(f"{control['label'] or 'Landmark'} is a protected anchor")
                    return
                self._drag_source = control["source_index"]
                self._drag_position = list(control["position"])
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.update()
                return
        if event.button() in (Qt.MouseButton.LeftButton, Qt.MouseButton.MiddleButton):
            self._pan_button = event.button()
            self._pan_origin = event.position()
            self._pan_center = QPointF(self.center)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if not self._editing_enabled:
            return
        if self._drag_source is not None:
            self._drag_position = self.screen_to_map(event.position())
            self.update()
        elif self._pan_origin is not None:
            delta = event.position() - self._pan_origin
            self.center = QPointF(self._pan_center.x() - delta.x() / self.scale,
                                  self._pan_center.y() - delta.y() / self.scale)
            self.update()
        elif self._editing_enabled:
            control = self.control_at(event.position())
            hover = control["source_index"] if control and not control["protected"] else None
            if hover != self._hover_source:
                self._hover_source = hover
                self.update()
            self.setCursor(Qt.CursorShape.OpenHandCursor if control and not control["protected"]
                           else Qt.CursorShape.ArrowCursor)

    def leaveEvent(self, event):
        self._hover_source = None
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        if not self._editing_enabled:
            return
        if self._drag_source is not None and event.button() == Qt.MouseButton.LeftButton:
            source = self._drag_source
            position = self._drag_position
            self._drag_source = None
            self._drag_position = None
            self.setCursor(Qt.CursorShape.ArrowCursor)
            try:
                self.document.move_control(source, position)
            except (ValueError, KeyError, TypeError) as error:
                self.window().show_notice(str(error))
            else:
                self.edited.emit()
            self.update()
        elif self._pan_origin is not None and event.button() == self._pan_button:
            self._pan_origin = None
            self._pan_center = None
            self._pan_button = None
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event):
        if not self._editing_enabled:
            return
        cursor = event.position()
        before = self.screen_to_map(cursor)
        factor = math.pow(1.15, event.angleDelta().y() / 120)
        self.scale = max(0.01, min(self.scale * factor, 20.0))
        after = self.screen_to_map(cursor)
        self.center += QPointF(before[0] - after[0], before[1] - after[1])
        self.update()

    def _polyline(self, painter, points):
        if len(points) < 2:
            return
        path = QPainterPath(self.map_to_screen(points[0]))
        for point in points[1:]:
            path.lineTo(self.map_to_screen(point))
        painter.drawPath(path)

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#12232c"))
        painter.setPen(QPen(QColor("#4a7b83"), 2, Qt.PenStyle.DashLine))
        self._polyline(painter, self.document.route["route_xz_metres"])
        preview = self.document.preview
        if preview:
            left, right = road_edges(preview["samples"])
            if len(left) > 2:
                polygon = QPolygonF([self.map_to_screen(point) for point in left + list(reversed(right))])
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#3d5059"))
                painter.drawPolygon(polygon)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor("#ffd27a"), 2.2))
                self._polyline(painter, left)
                self._polyline(painter, right)
                painter.setPen(QPen(QColor("#d8e6e1"), 1.3, Qt.PenStyle.DashLine))
                self._polyline(painter, [sample["position"] for sample in preview["samples"]])
        for control in self.document.controls():
            position = (self._drag_position if control["source_index"] == self._drag_source
                        else control["position"])
            center = self.map_to_screen(position)
            protected = control["protected"]
            painter.setPen(QPen(QColor("#11232c"), 2))
            painter.setBrush(QColor("#31dfc1") if protected else QColor("#ffbc5f"))
            if protected:
                painter.drawRect(QRectF(center.x() - 6, center.y() - 6, 12, 12))
            else:
                painter.drawEllipse(center, 5, 5)
            if control["label"] and (protected or control["source_index"] in
                                     (self._hover_source, self._drag_source)):
                painter.setFont(QFont("Arial", 10, QFont.Weight.DemiBold))
                painter.setPen(QColor("#effbf6"))
                painter.drawText(center + QPointF(10, -9), control["label"])
        painter.setPen(QColor("#9bbdc4"))
        painter.setFont(QFont("Arial", 9))
        painter.drawText(16, 25, "MAP  ·  drag amber controls  ·  wheel zoom  ·  drag empty space to pan")
        if preview is None:
            painter.setPen(QColor("#ff9b8c"))
            painter.drawText(16, 46, "Geometry invalid — reference and controls remain editable")


class RoadInspector(QWidget):
    def __init__(self, document, parent=None):
        super().__init__(parent)
        self.document = document
        self.progress = 0
        self.setMinimumHeight(190)

    def set_progress(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#152933"))
        painter.setPen(QColor("#d2e7e9"))
        painter.drawText(15, 23, "OFFLINE ROAD VIEW")
        preview = self.document.preview
        if not preview or len(preview["samples"]) < 2:
            painter.setPen(QColor("#ff9b8c"))
            painter.drawText(15, 50, "No road to inspect until geometry is valid")
            return
        samples = preview["samples"]
        count = len(samples) - 1
        start = min(int(self.progress / 1000 * count), count - 1)
        camera = samples[start]
        origin = camera["position"]
        tangent = camera["tangent"]
        half_width = self.width() / 2
        horizon = self.height() * 0.42
        focal = min(self.width() * 0.95, self.height() * 2.4)

        def project(point):
            relative = (point[0] - origin[0], point[1] - origin[1])
            depth = relative[0] * tangent[0] + relative[1] * tangent[1] + 8.0
            lateral = relative[0] * -tangent[1] + relative[1] * tangent[0]
            return QPointF(half_width + focal * lateral / depth,
                           horizon + focal * 4.0 / depth)

        segments = []
        for offset in range(min(180, count)):
            if offset * preview["length_metres"] / count > 350:
                break
            index = (start + offset) % count
            near = samples[index]
            far = samples[(index + 1) % count]
            left, right = road_edges((near, far))
            if any((point[0] - origin[0]) * tangent[0] + (point[1] - origin[1]) * tangent[1] < -7
                   for point in left + right):
                continue
            polygon = QPolygonF([project(left[0]), project(left[1]),
                                 project(right[1]), project(right[0])])
            segments.append((polygon, index))
        for polygon, index in reversed(segments):
            painter.setPen(QPen(QColor("#d6a86a"), 1))
            painter.setBrush(QColor("#50626b") if index % 8 else QColor("#596c73"))
            painter.drawPolygon(polygon)
        painter.setPen(QColor("#b9d1d5"))
        painter.drawText(15, self.height() - 14,
                         f"Station {camera['distance_metres']:.0f} m / {preview['length_metres']:.0f} m")


class ExportThread(QThread):
    completed = Signal(object, object)

    def __init__(self, document, output, parent=None):
        super().__init__(parent)
        self.document = document
        self.output = output

    def run(self):
        try:
            result = self.document.export(self.output)
        except Exception as error:
            self.completed.emit(None, str(error))
        else:
            self.completed.emit(result, None)


class TrackStudio(QMainWindow):
    def __init__(self, document=None):
        super().__init__()
        self.document = document if document is not None else TrackDocument()
        self.saved_project = self.document.project()
        self.export_thread = None
        self.validation_state = "unvalidated"
        self.validated_revision = None
        self.export_error = ""
        self.project_path = None
        self.setWindowTitle("Track Studio")
        self.resize(1380, 900)
        self.setStyleSheet(
            "QMainWindow,QWidget{background:#15232c;color:#e3f0ee;}"
            "QPushButton{background:#264853;border:1px solid #47727a;border-radius:5px;padding:8px 12px;}"
            "QPushButton:hover{background:#326371;} QPushButton:disabled{color:#819295;background:#24363d;}"
            "QDoubleSpinBox{background:#223740;border:1px solid #4d747b;padding:5px;}"
            "QFrame#sidebar{background:#1b303a;border:1px solid #35535d;border-radius:8px;}"
            "QLabel#heading{font-size:23px;font-weight:bold;color:#ffcf80;}"
            "QLabel#section{font-size:13px;font-weight:bold;color:#7fe4cf;}"
        )
        body = QWidget()
        layout = QVBoxLayout(body)
        heading = QLabel("TRACK STUDIO  /  " + self.document.route["name"].upper())
        heading.setObjectName("heading")
        heading.setMaximumHeight(36)
        layout.addWidget(heading)
        subtitle = QLabel("Source-bound street design · offline road authoring · native race preview unavailable")
        subtitle.setStyleSheet("color:#a7c3c6")
        subtitle.setMaximumHeight(24)
        layout.addWidget(subtitle)
        toolbar = QHBoxLayout()
        self.buttons = {}
        for key, title, action in (
            ("open", "Open project…", self.open_project),
            ("save", "Save new project…", self.save_project),
            ("undo", "Undo", self.undo),
            ("redo", "Redo", self.redo),
            ("fit", "Fit map", self.fit_map),
            ("export", "Validate && export…", self.export_project),
        ):
            button = QPushButton(title)
            button.setObjectName(key)
            button.clicked.connect(action)
            toolbar.addWidget(button)
            self.buttons[key] = button
        layout.addLayout(toolbar)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        self.map_canvas = MapCanvas(self.document)
        self.map_canvas.edited.connect(self.document_changed)
        splitter.addWidget(self.map_canvas)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setMinimumWidth(320)
        sidebar.setMaximumWidth(390)
        side_layout = QVBoxLayout(sidebar)
        section = QLabel("ROAD PARAMETERS")
        section.setObjectName("section")
        side_layout.addWidget(section)
        form = QFormLayout()
        self.inputs = {}
        for key, label, low, high, step in (
            ("minimum_radius_metres", "Minimum radius (m)", 18, 1000, 0.1),
            ("road_width_metres", "Road width (m)", 12, 16, 0.5),
            ("waterfront_width_metres", "Waterfront width (m)", 12, 16, 0.5),
        ):
            spin = QDoubleSpinBox()
            spin.setObjectName(key)
            spin.setRange(low, high)
            spin.setSingleStep(step)
            spin.setDecimals(1)
            spin.valueChanged.connect(lambda value, setting=key: self.update_setting(setting, value))
            self.inputs[key] = spin
            form.addRow(label, spin)
        side_layout.addLayout(form)
        note = QLabel("Amber circles are movable controls. Teal squares mark protected landmarks. "
                      "Edits stay within 30 m of their source points. Invalid geometry remains undoable.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#a9c5c6")
        side_layout.addWidget(note)
        section = QLabel("CHECKED EXPORT")
        section.setObjectName("section")
        side_layout.addWidget(section)
        self.validation_label = QLabel()
        self.validation_label.setObjectName("validation")
        self.validation_label.setWordWrap(True)
        side_layout.addWidget(self.validation_label)
        self.error_label = QLabel()
        self.error_label.setWordWrap(True)
        self.error_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        side_layout.addWidget(self.error_label)
        section = QLabel("3D ROAD INSPECTION")
        section.setObjectName("section")
        side_layout.addWidget(section)
        self.inspector = RoadInspector(self.document)
        side_layout.addWidget(self.inspector)
        self.station = QSlider(Qt.Orientation.Horizontal)
        self.station.setRange(0, 1000)
        self.station.valueChanged.connect(self.inspector.set_progress)
        side_layout.addWidget(self.station)
        side_layout.addStretch()
        splitter.addWidget(sidebar)
        splitter.setStretchFactor(0, 1)
        layout.addWidget(splitter, 1)
        self.status = QLabel()
        self.status.setStyleSheet("color:#9bbdc4;padding:5px")
        self.status.setMaximumHeight(32)
        layout.addWidget(self.status)
        self.setCentralWidget(body)
        self._make_shortcuts()
        self._initial_fit_done = False
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._initial_fit_done:
            self.map_canvas.fit()
            self._initial_fit_done = True

    def _make_shortcuts(self):
        for shortcut, callback in (("Ctrl+Z", self.undo), ("Ctrl+Shift+Z", self.redo),
                                   ("Ctrl+Y", self.redo), ("Ctrl+O", self.open_project),
                                   ("Ctrl+S", self.save_project)):
            action = QAction(self)
            action.setShortcut(shortcut)
            action.triggered.connect(callback)
            self.addAction(action)

    def show_notice(self, message):
        self.status.setText(message)

    def refresh(self):
        suffix = " · unsaved changes" if self.document.project() != self.saved_project else ""
        self.setWindowTitle("Track Studio · " + self.document.route["name"] + suffix)
        for key, spin in self.inputs.items():
            spin.blockSignals(True)
            spin.setValue(self.document.state[key])
            spin.blockSignals(False)
        busy = self.export_thread is not None and self.export_thread.isRunning()
        self.buttons["undo"].setEnabled(not busy and self.document.can_undo)
        self.buttons["redo"].setEnabled(not busy and self.document.can_redo)
        self.buttons["export"].setEnabled(not busy and self.document.preview is not None)
        self.buttons["open"].setEnabled(not busy)
        self.buttons["save"].setEnabled(not busy)
        self.buttons["fit"].setEnabled(not busy)
        for spin in self.inputs.values():
            spin.setEnabled(not busy)
        self.map_canvas.set_editing_enabled(not busy)
        if busy:
            message, color = "Checking full geometry and source binding…", "#ffe19b"
        elif self.document.preview is None:
            message, color = "INVALID GEOMETRY · edit or undo to recover", "#ff9889"
        elif self.validation_state == "passed" and self.validated_revision == self.document.revision:
            message, color = "CHECKED EXPORT PASSED · current revision", "#86edc8"
        elif self.validation_state == "stale":
            message, color = "STALE VALIDATION · edits need a new checked export", "#ffe19b"
        elif self.validation_state == "invalid":
            message, color = "CHECKED EXPORT FAILED · review error and retry", "#ff9889"
        else:
            message, color = "UNVALIDATED PREVIEW · export for a full check", "#ffe19b"
        self.validation_label.setText(message)
        self.validation_label.setStyleSheet(f"font-weight:bold;color:{color};padding:8px 0")
        self.error_label.setText(self.document.error or self.export_error)
        self.error_label.setStyleSheet("color:#ff9889")
        self.map_canvas.update()
        self.inspector.update()

    def document_changed(self):
        self.export_error = ""
        if self.validated_revision is not None:
            self.validation_state = "stale"
        else:
            self.validation_state = "unvalidated"
        self.refresh()

    def update_setting(self, key, value):
        if self.export_thread is not None and self.export_thread.isRunning():
            return
        try:
            self.document.update(**{key: value})
        except (ValueError, KeyError, TypeError) as error:
            self.show_notice(str(error))
        else:
            self.document_changed()
        self.refresh()

    def undo(self):
        if self.buttons["undo"].isEnabled():
            self.document.undo()
            self.document_changed()

    def redo(self):
        if self.buttons["redo"].isEnabled():
            self.document.redo()
            self.document_changed()

    def fit_map(self):
        self.map_canvas.fit()

    def save_project(self):
        if not self.buttons["save"].isEnabled():
            return False
        path, _ = QFileDialog.getSaveFileName(self, "Save a new Track Studio project", str(ROOT / "runtime/course-research"),
                                              "Track Studio project (*.json)")
        if not path:
            return False
        try:
            self.document.save_project(Path(path))
        except (ValueError, OSError, KeyError, TypeError) as error:
            QMessageBox.warning(self, "Project not saved", str(error))
            return False
        self.project_path = Path(path)
        self.saved_project = self.document.project()
        self.refresh()
        self.show_notice(f"Saved new project: {path}")
        return True

    def confirm_unsaved_changes(self):
        if self.document.project() == self.saved_project:
            return True
        choice = QMessageBox.question(self, "Unsaved track edits", "Save a new project before continuing?",
                                      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                      | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save)
        if choice == QMessageBox.StandardButton.Save:
            return self.save_project()
        return choice == QMessageBox.StandardButton.Discard

    def open_project(self):
        if not self.buttons["open"].isEnabled():
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open Track Studio project", str(ROOT / "runtime/course-research"),
                                              "Track Studio project (*.json)")
        if not path:
            return
        try:
            document = load_project(Path(path))
        except (ValueError, OSError, KeyError, TypeError) as error:
            QMessageBox.warning(self, "Project not opened", str(error))
            return
        if not self.confirm_unsaved_changes():
            return
        self.document = document
        self.saved_project = document.project()
        self.map_canvas.document = document
        self.inspector.document = document
        self.map_canvas.fit()
        self.station.setValue(0)
        self.project_path = Path(path)
        self.validation_state = "unvalidated"
        self.validated_revision = None
        self.export_error = ""
        self.refresh()
        self.show_notice(f"Opened project: {path}")

    def export_project(self):
        if not self.buttons["export"].isEnabled():
            return
        path = QFileDialog.getExistingDirectory(self, "Choose parent folder for a new export",
                                                str(ROOT / "runtime/course-research"))
        if not path:
            return
        target, _ = QFileDialog.getSaveFileName(self, "Name the new export directory",
                                                str(Path(path) / "track-studio-export"))
        if not target:
            return
        self.start_export(Path(target))

    def start_export(self, output):
        if self.export_thread is not None and self.export_thread.isRunning():
            return False
        if self.document.preview is None:
            self.show_notice("Geometry is invalid; edit or undo before export")
            return False
        revision = self.document.revision
        self.validation_state = "checking"
        self.export_error = ""
        self.export_thread = ExportThread(self.document, Path(output), self)
        self.export_thread.completed.connect(lambda result, error: self.export_finished(revision, output, result, error))
        self.export_thread.start()
        self.refresh()
        return True

    def export_finished(self, revision, output, result, error):
        self.export_thread.wait()
        self.export_thread = None
        if error is not None:
            self.validation_state = "invalid"
            self.export_error = error
            self.show_notice(f"Checked export failed: {error}")
        elif revision != self.document.revision:
            self.validation_state = "stale"
            self.show_notice("Export completed for an older revision; validate again")
        else:
            self.validated_revision = revision
            self.validation_state = "passed"
            self.saved_project = self.document.project()
            self.project_path = Path(output) / "project.json"
            self.show_notice(f"Checked offline package: {output}")
        self.refresh()

    def closeEvent(self, event):
        if self.export_thread is not None and self.export_thread.isRunning():
            self.show_notice("Checked export is still running; close after it finishes")
            event.ignore()
            return
        if not self.confirm_unsaved_changes():
            event.ignore()
            return
        super().closeEvent(event)


def main():
    application = QApplication(sys.argv)
    try:
        studio = TrackStudio()
    except (ValueError, OSError, KeyError, TypeError) as error:
        QMessageBox.critical(None, "Track Studio cannot open", str(error))
        return 2
    studio.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
