#!/usr/bin/env python3
"""Open the real RAE asset browser on the local Model 3 texture workspace."""

import sys
import os
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication
from rae.ui import MainWindow


def main():
    root = Path(__file__).resolve().parents[1]
    os.chdir(root / "vendor/RAE")
    app = QApplication(sys.argv)
    window = MainWindow()
    window.setWindowTitle("Daytona Visual Lab — RAE Model 3 workspace")
    window.show()
    QTimer.singleShot(0, lambda: window.open_rom_path(str(root / "Daytona-Visual-Lab.m3assets")))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
