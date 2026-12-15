"""Entry point for SnapStitch."""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from snapstitch.app import SnapStitchApp


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    qt_app = QApplication(sys.argv)
    qt_app.setApplicationName("SnapStitch")

    app = SnapStitchApp(qt_app)
    if not app.start_single_instance_server():
        # Another instance is already running; wake signal sent.
        app.hotkey_manager.uninstall(qt_app)
        return 0

    return qt_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
