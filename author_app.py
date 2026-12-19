"""Standalone bootstrap for Editor Authors, the animation authoring studio."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .config import APP_NAME, ROOT_DIR, VERSION
from .theme import APP_QSS
from .ui.anim_author import AuthorWindow
from .ui.icons import app_icon


def _pythonw() -> Path:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        return exe
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.exists() else exe


def launch_author_program() -> bool:
    """Start Editor Authors as its own process so it can sit beside the editor."""
    script = Path(ROOT_DIR) / "authors.py"
    if not script.exists():
        return False
    try:
        subprocess.Popen([str(_pythonw()), str(script)], cwd=str(ROOT_DIR))
    except OSError:
        return False
    return True


def main() -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"Codeman.Editor.Authors.{VERSION}"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(f"{APP_NAME} — Editor Authors")
    app.setApplicationDisplayName("Editor Authors")
    app.setApplicationVersion(VERSION)
    app.setOrganizationName("Codeman")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)
    app.setFont(QFont("Segoe UI", 9))
    app.setWindowIcon(app_icon())

    window = AuthorWindow()
    screen = app.primaryScreen()
    if screen is not None:
        available = screen.availableGeometry()
        width = min(1260, max(1020, available.width() - 80))
        height = min(920, max(720, available.height() - 80))
        window.resize(width, height)
        window.move(available.center() - window.rect().center())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())