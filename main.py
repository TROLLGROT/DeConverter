"""De Converter — Entry point (Windows Taskbar-pinnable smart offline file converter)."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path
from typing import List


def _set_windows_app_id() -> None:
    """Register explicit AppUserModelID so Windows taskbar pins De Converter cleanly with its own icon."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DeConverter.SmartConverter.1.0")
        except Exception:
            pass


def main() -> int:
    _set_windows_app_id()

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication

    from ui.icons import get_app_icon
    from ui.main_window import MainWindow
    from ui.theme import build_dark_qss

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("De Converter")
    app.setOrganizationName("DeConverter")
    app.setStyleSheet(build_dark_qss())
    app.setWindowIcon(get_app_icon())

    # Accept files dropped onto the .exe / shortcut or passed via CLI
    initial_files: List[Path] = []
    for arg in sys.argv[1:]:
        p = Path(arg.strip().strip('"'))
        if p.exists():
            initial_files.append(p)

    win = MainWindow(initial_files=initial_files or None)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
