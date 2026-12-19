"""Application bootstrap: theme, high-DPI setup and the main window."""
from __future__ import annotations

import ctypes
import faulthandler
import os
import sys
import time
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from . import accel
from .config import ACCELERATION_LOADING_MS, APP_NAME, CACHE_DIR, VERSION
from .main_window import MainWindow
from .theme import APP_QSS
from .ui.acceleration_dialog import AccelerationDialog
from .ui.icons import app_icon
from .ui.launcher import LaunchDialog
from .ui.music_window import MusicEditorWindow
from .ui.photo_window import PhotoEditorWindow

_crash_log = None


def _install_crash_logging() -> None:
    """Keep faulthandler and uncaught exceptions on disk for silent crashes."""
    global _crash_log
    try:
        log_dir = CACHE_DIR / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "crash.log"
        if log_path.exists() and log_path.stat().st_size > 2 * 1024 * 1024:
            log_path.unlink()
        _crash_log = open(log_path, "a", encoding="utf-8", buffering=1)
        _crash_log.write(
            f"\n=== {APP_NAME} {VERSION} · session started "
            f"{time.strftime('%Y-%m-%d %H:%M:%S')} ===\n"
        )
        faulthandler.enable(_crash_log, all_threads=True)
    except Exception:
        _crash_log = None


def _log_crash(text: str) -> None:
    if _crash_log is None:
        return
    try:
        _crash_log.write(
            f"--- uncaught {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n{text}\n"
        )
        _crash_log.flush()
    except Exception:
        pass


def _install_excepthook() -> None:
    def handle(exc_type, exc_value, exc_tb):
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        print(text, file=sys.stderr)
        _log_crash(text)
        try:
            QMessageBox.critical(
                None,
                f"{APP_NAME} — unexpected error",
                text[-4000:],
            )
        except Exception:
            pass

    sys.excepthook = handle


def _ask_acceleration(app: QApplication) -> str:
    """Show the setup screen, then ask once whether to use the CPU or GPU."""
    dialog = AccelerationDialog()
    dialog.begin_loading()
    screen = app.primaryScreen()
    if screen is not None:
        dialog.move(screen.availableGeometry().center() - dialog.rect().center())
    QTimer.singleShot(ACCELERATION_LOADING_MS, dialog.show_choice)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    choice = dialog.choice if accepted and dialog.choice else "cpu"
    accel.set_mode(choice)
    return choice


def main() -> int:
    if os.name == "nt":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                f"Codeman.Editor.{VERSION}"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName("Codeman")
    app.setStyle("Fusion")
    app.setStyleSheet(APP_QSS)
    app.setFont(QFont("Segoe UI", 9))

    _install_crash_logging()
    _install_excepthook()

    app.setWindowIcon(app_icon())
    choice = _ask_acceleration(app)

    launcher = LaunchDialog()
    screen = app.primaryScreen()
    if screen is not None:
        launcher.move(screen.availableGeometry().center() - launcher.rect().center())
    if launcher.exec() != QDialog.DialogCode.Accepted:
        return 0

    if launcher.mode == "authors":
        from .author_app import AuthorWindow, launch_author_program

        if launch_author_program():
            return 0
        window = AuthorWindow()
        screen = app.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            window.resize(
                min(1260, max(1020, available.width() - 80)),
                min(920, max(720, available.height() - 80)),
            )
            window.move(available.center() - window.rect().center())
        window.show()
        return app.exec()

    if launcher.mode == "photo":
        window = PhotoEditorWindow()
    elif launcher.mode == "music":
        window = MusicEditorWindow()
    else:
        window = MainWindow()
        window.acceleration_choice = choice
        window.acceleration_pref = "auto" if choice == "gpu" else "cpu"
    app.setWindowIcon(window.windowIcon())

    if screen is not None:
        available = screen.availableGeometry()
        if launcher.mode == "photo":
            width = min(1360, max(1100, available.width() - 80))
            height = min(900, max(720, available.height() - 80))
        elif launcher.mode == "music":
            width = min(1440, max(1120, available.width() - 80))
            height = min(940, max(780, available.height() - 80))
        else:
            width = min(1480, max(1180, available.width() - 80))
            height = min(920, max(760, available.height() - 80))
        window.resize(width, height)
        window.move(available.center() - window.rect().center())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())