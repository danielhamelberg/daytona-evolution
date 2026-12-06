#!/usr/bin/env python3
"""Desktop controls for the real emulator pack, editable assets and RAE workspace."""

import json
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from visual_pack import (
    HUD_ORIGINALS, ORIGINALS, OVERRIDES, PACK, ROOT, RUNTIME, build_pack,
    active_replacement_for, catalogue, import_replacement, load_settings, replacement_for, source_for,
)


class VisualLab(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.process = None
        self.log_handle = None
        self.setWindowTitle("Daytona Visual Lab — Sega Evolution × Wild Arcade")
        self.resize(1240, 850)
        self.setStyleSheet("QMainWindow,QWidget{background:#121c29;color:#e3edf8;} "
                           "QLineEdit,QComboBox,QDoubleSpinBox,QListWidget{background:#1b2b3d;padding:6px;border:1px solid #344d68;} "
                           "QPushButton{background:#25466b;padding:9px;border-radius:4px;} QPushButton:hover{background:#33608c;} "
                           "QLabel#heading{font-size:25px;font-weight:bold;color:#8fd8ff;} QLabel#note{color:#a8bed4;}")
        container = QWidget()
        layout = QVBoxLayout(container)
        heading = QLabel("DAYTONA  /  VISUAL LAB")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        note = QLabel("Real emulator assets • reversible presets • crisp live HUD • no ROM rewriting")
        note.setObjectName("note")
        layout.addWidget(note)
        splitter = QSplitter()
        controls = QWidget()
        form = QFormLayout(controls)
        self.preset = QComboBox()
        for label, value in (("Sega Evolution — faithful HD", "evolution"),
                             ("Wild Arcade — bold cel finish", "arcade"), ("Original — no visual mod", "original")):
            self.preset.addItem(label, value)
        self.preset.setCurrentIndex(self.preset.findData(self.settings["preset"]))
        form.addRow("Look", self.preset)
        self.toggles = {}
        for key, label in (("car", "HD car assets"), ("track", "HD track materials"), ("hud", "HD text / HUD")):
            checkbox = QCheckBox(label)
            checkbox.setChecked(self.settings[key])
            self.toggles[key] = checkbox
            form.addRow(checkbox)
        self.scale = QComboBox()
        for value in (2, 4, 6):
            self.scale.addItem(f"{value}× ({496 * value} × {384 * value})", value)
        self.scale.setCurrentIndex(self.scale.findData(self.settings["render_scale"]))
        form.addRow("Render size", self.scale)
        self.filter = QComboBox()
        self.filter.addItem("xBRZ — edge-aware reconstruction", "xbrz")
        self.filter.addItem("Native pixels — exact fallback", "nearest")
        self.filter.setCurrentIndex(self.filter.findData(self.settings["hud_filter"]))
        form.addRow("Unmapped HUD", self.filter)
        self.values = {}
        for key, label in (("ink_weight", "Extra text weight"), ("outline_weight", "Extra outline weight"),
                           ("arcade_strength", "Wild Arcade intensity")):
            spin = QDoubleSpinBox()
            spin.setRange(0, 1)
            spin.setSingleStep(0.05)
            spin.setValue(self.settings[key])
            self.values[key] = spin
            form.addRow(label, spin)
        for title, action in (("Apply controls", self.apply), ("Play selected look", self.play),
                              ("Open RAE asset workspace", self.open_rae),
                              ("Open before / after evidence", lambda: self.open_path(ROOT / "evidence/START-HERE.html"))):
            button = QPushButton(title)
            button.clicked.connect(action)
            form.addRow(button)
        explanation = QLabel("HUD PNG edits reload live within one second.\n"
                             "3D PNG edits: F10 → Enhancements → Reload,\n"
                             "or restart using Play. Filter/preset changes need restart.\n\n"
                             "Wild Arcade affects 3D colour/shading only.\n"
                             "Wording, HUD layout and game logic stay original.")
        explanation.setWordWrap(True)
        explanation.setObjectName("note")
        form.addRow(explanation)
        splitter.addWidget(controls)
        browser = QWidget()
        browser_layout = QVBoxLayout(browser)
        self.scope = QComboBox()
        self.scope.addItems(["Upgraded / custom assets", "All original 3D assets", "All captured 2D assets"])
        self.scope.currentIndexChanged.connect(self.refresh_list)
        browser_layout.addWidget(self.scope)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Find by label or texture hash")
        self.search.textChanged.connect(self.filter_list)
        browser_layout.addWidget(self.search)
        self.assets = QListWidget()
        self.assets.currentItemChanged.connect(self.preview)
        self.assets.itemChanged.connect(self.toggle_asset)
        browser_layout.addWidget(self.assets)
        splitter.addWidget(browser)
        preview = QWidget()
        preview_layout = QVBoxLayout(preview)
        self.original = QLabel("Select an asset")
        self.enhanced = QLabel()
        for title, label in (("ORIGINAL", self.original), ("APPLIED REPLACEMENT", self.enhanced)):
            preview_layout.addWidget(QLabel(title))
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setMinimumSize(320, 220)
            preview_layout.addWidget(label)
        self.asset_note = QLabel()
        self.asset_note.setWordWrap(True)
        self.asset_note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        preview_layout.addWidget(self.asset_note)
        for title, action in (("Import replacement PNG…", self.import_png),
                              ("Reveal editable master / PNG", self.reveal_master),
                              ("Re-render edited HUD SVG", self.render_master),
                              ("Reset selected user override", self.reset_override)):
            button = QPushButton(title)
            button.clicked.connect(action)
            preview_layout.addWidget(button)
        splitter.addWidget(preview)
        splitter.setSizes([350, 370, 430])
        layout.addWidget(splitter)
        self.status = QLabel("Ready. Original ROM files remain untouched.")
        layout.addWidget(self.status)
        self.setCentralWidget(container)
        self.refresh_list()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(1000)

    def open_path(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def apply(self):
        try:
            self.settings = self.values_from_controls()
            installed = build_pack(self.settings)
            self.status.setText(f"Applied {len(installed)} editable replacements. HUD is live; restart for preset/filter changes.")
            self.preview()
        except Exception as error:
            QMessageBox.warning(self, "Cannot apply pack", str(error))
            return False
        return True

    def values_from_controls(self):
        settings = dict(self.settings)
        settings.update({key: widget.isChecked() for key, widget in self.toggles.items()})
        settings.update({key: widget.value() for key, widget in self.values.items()})
        settings.update(preset=self.preset.currentData(), render_scale=self.scale.currentData(),
                        hud_filter=self.filter.currentData())
        return settings

    def play(self):
        if not self.apply():
            return
        if self.process and self.process.poll() is None:
            self.status.setText("Close the existing emulator with F9 to save cleanly, then press Play.")
            return
        if self.log_handle:
            self.log_handle.close()
        self.log_handle = (RUNTIME / "last-run.log").open("w")
        self.process = subprocess.Popen([sys.executable, str(ROOT / "tools/play_hd.py")],
                                        cwd=ROOT, stdout=self.log_handle, stderr=subprocess.STDOUT)
        self.status.setText("Starting Daytona. 5 = coin, 1 = start, arrows = steering, Left Ctrl = accelerator, F9 = quit.")

    def poll(self):
        if self.process and self.process.poll() is not None:
            self.status.setText(f"Launcher exited ({self.process.returncode}). Log: {RUNTIME / 'last-run.log'}")
            self.process = None
            if self.log_handle:
                self.log_handle.close()
                self.log_handle = None

    def open_rae(self):
        subprocess.Popen([sys.executable, str(ROOT / "tools/rae_workspace.py")], cwd=ROOT / "vendor/RAE")

    def refresh_list(self, *_args):
        if not hasattr(self, "assets"):
            return
        self.assets.blockSignals(True)
        self.assets.clear()
        if self.scope.currentIndex() == 0:
            entries = catalogue()
        else:
            folder = ORIGINALS if self.scope.currentIndex() == 1 else HUD_ORIGINALS
            prefix = "tex_" if self.scope.currentIndex() == 1 else "hud_"
            entries = [{"file": path.name, "label": path.name, "method": "captured original"}
                       for path in sorted(folder.glob(prefix + "*.png"))]
        for entry in entries:
            item = QListWidgetItem(entry["label"])
            item.setData(Qt.ItemDataRole.UserRole, entry)
            item.setToolTip(entry["file"])
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked if entry["file"] in self.settings["disabled"] else Qt.CheckState.Checked)
            self.assets.addItem(item)
        self.assets.blockSignals(False)
        self.filter_list()
        if self.assets.count():
            self.assets.setCurrentRow(0)

    def filter_list(self, *_args):
        needle = self.search.text().lower()
        for index in range(self.assets.count()):
            item = self.assets.item(index)
            item.setHidden(needle not in (item.text() + item.toolTip()).lower())

    def selected_name(self):
        item = self.assets.currentItem()
        return item.data(Qt.ItemDataRole.UserRole)["file"] if item else None

    def toggle_asset(self, item):
        name = item.data(Qt.ItemDataRole.UserRole)["file"]
        disabled = set(self.settings["disabled"])
        if item.checkState() == Qt.CheckState.Unchecked:
            disabled.add(name)
        else:
            disabled.discard(name)
        self.settings["disabled"] = sorted(disabled)

    def preview(self, *_args):
        name = self.selected_name()
        if not name:
            return
        paths = (source_for(name), active_replacement_for(name))
        for label, path in zip((self.original, self.enhanced), paths):
            if path.exists():
                pixmap = QPixmap(str(path))
                label.setPixmap(pixmap.scaled(400, 240, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
            else:
                label.clear()
                label.setText("No applied replacement. HUD may still use the selected fallback filter.")
        self.asset_note.setText(f"{name}\nApplied: {paths[1]}\nEditable: {replacement_for(name)}\n"
                               "Preview is fitted to this pane; inspect evidence at 100% for pixels.")

    def import_png(self):
        name = self.selected_name()
        if not name:
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Import PNG for " + name, str(ROOT), "PNG image (*.png)")
        if not filename:
            return
        try:
            import_replacement(name, Path(filename))
            self.apply()
        except Exception as error:
            QMessageBox.warning(self, "Import rejected", str(error))

    def reveal_master(self):
        name = self.selected_name()
        if not name:
            return
        master = PACK / "hud-svg" / Path(name).with_suffix(".svg")
        path = master if master.exists() else replacement_for(name)
        if not path.exists():
            path = source_for(name)
        subprocess.run(["open", "-R", str(path)], check=False)

    def render_master(self):
        name = self.selected_name()
        if not name or not name.startswith("hud_"):
            self.status.setText("Select an upgraded 2D text asset with an SVG master first.")
            return
        self.apply()

    def reset_override(self):
        name = self.selected_name()
        if not name:
            return
        path = OVERRIDES / ("hud" if name.startswith("hud_") else "load") / name
        if path.exists():
            answer = QMessageBox.question(self, "Reset user edit?", "Move your selected override to a .backup file and restore the built-in asset?")
            if answer == QMessageBox.StandardButton.Yes:
                backup = path.with_suffix(".backup.png")
                if backup.exists():
                    QMessageBox.warning(self, "Backup exists", "Move the previous .backup.png aside before resetting again.")
                    return
                path.rename(backup)
                self.apply()


def main():
    app = QApplication(sys.argv)
    window = VisualLab()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
