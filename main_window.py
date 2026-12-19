"""Main application window: the CapCut-style editing desk."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import accel, tts
from .config import (
    ACCELERATION_LOADING_MS,
    ANIMATIONS_DIR,
    APP_NAME,
    AUTOSAVE_DIR,
    AUTOSAVE_FILE,
    DEFAULT_IMAGE_DURATION,
    DEFAULT_TEXT_DURATION,
    EXPORTS_DIR,
    MIN_CLIP_DURATION,
    PREVIEW_FAST_MAX_DIM,
    PREVIEW_MAX_DIM,
    PROJECT_EXTENSION,
    PROJECT_FILTER,
    PROJECTS_DIR,
    SUPPORTED_FILTER,
    TAGLINE,
    VERSION,
)
from .exporter import AudioMixJob, ExportJob, collect_audio
from .media import MediaProbeError, kind_for_path, media_thumbnail, probe_media
from .model import Clip, History, Project, TextStyle, Track, find_free_start, new_id
from .render import FrameRenderer
from .ui.export_dialog import ExportDialog
from .ui.acceleration_dialog import AccelerationDialog
from .ui.icons import app_icon, brand_mark, make_icon
from .ui.inspector import Inspector
from .ui.media_pool import MediaPool
from .ui.preview import PreviewPanel
from .ui.qt_utils import pil_to_pixmap
from .ui.timeline import TimelinePanel
from .utils import clamp, fmt_duration, safe_filename


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.project = Project()
        self.project_path: Path | None = None
        self.playhead = 0.0
        self.playing = False
        self._loop = False
        self.selected_clip_id: str | None = None
        self._dirty = False
        self._renderer: FrameRenderer | None = None
        self._export_job: ExportJob | None = None
        self._last_export: Path | None = None
        self._last_import_dir = Path.home() / "Videos"
        self._last_project_dir = PROJECTS_DIR
        self._clipboard: dict | None = None
        self.fast_preview = False
        self.acceleration_choice: str | None = None
        self.acceleration_pref = "auto"
        self._playing_from = 0.0
        self._play_start = 0.0
        self._audio_player: QMediaPlayer | None = None
        self._audio_sink: QAudioOutput | None = None
        self._audio_path: Path | None = None
        self._audio_signature: tuple | None = None
        self._audio_job: AudioMixJob | None = None
        self._voice_player: QMediaPlayer | None = None
        self._voice_sink: QAudioOutput | None = None

        self.history = History()

        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setMinimumSize(1180, 760)
        self.resize(1480, 920)

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(33)
        self._play_timer.timeout.connect(self._play_tick)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.timeout.connect(self._render_preview)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(2500)
        self._autosave_timer.timeout.connect(self._write_autosave)

        self._build_ui()
        self._connect_signals()
        self._load_project_object(Project(), None, announce=False, keep_recovery=True)
        self._update_history_buttons()

        QApplication.instance().installEventFilter(self)
        QTimer.singleShot(0, self.timeline.canvas.setFocus)
        QTimer.singleShot(0, self._offer_recovery)

    # -- ui construction ---------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_topbar())

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(10, 10, 10, 8)
        body_layout.setSpacing(8)

        self.media_pool = MediaPool()
        self.preview = PreviewPanel()
        self.inspector = Inspector()
        self.timeline = TimelinePanel(self._timeline_thumbnail)

        self.work_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.work_splitter.setChildrenCollapsible(False)
        self.work_splitter.setHandleWidth(8)
        media_frame = self._framed(self.media_pool, "Panel", minimum=250)
        preview_frame = self._framed(self.preview, "PreviewFrame", minimum=460, margins=12)
        inspector_frame = self._framed(self.inspector, "Panel", minimum=310)
        self.work_splitter.addWidget(media_frame)
        self.work_splitter.addWidget(preview_frame)
        self.work_splitter.addWidget(inspector_frame)
        self.work_splitter.setStretchFactor(0, 0)
        self.work_splitter.setStretchFactor(1, 1)
        self.work_splitter.setStretchFactor(2, 0)
        self.work_splitter.setSizes([300, 920, 360])

        self.main_splitter = QSplitter(Qt.Orientation.Vertical)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(8)
        self.main_splitter.addWidget(self.work_splitter)
        self.main_splitter.addWidget(self.timeline)
        self.main_splitter.setStretchFactor(0, 1)
        self.main_splitter.setStretchFactor(1, 0)
        self.main_splitter.setSizes([560, 360])
        self.timeline.setMinimumHeight(280)

        body_layout.addWidget(self.main_splitter, 1)
        root.addWidget(body, 1)
        self.setCentralWidget(central)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        self.status_label = QLabel("Ready · Space to play · S to split")
        status.addWidget(self.status_label, 1)
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setFixedSize(180, 10)
        self.export_progress.setTextVisible(False)
        self.export_progress.setStyleSheet(
            "QProgressBar{background:#22222c;border:none;border-radius:5px;}"
            "QProgressBar::chunk{background:#7b61ff;border-radius:5px;}"
        )
        self.export_progress.hide()
        status.addPermanentWidget(self.export_progress)
        self.export_cancel_button = QPushButton("Cancel")
        self.export_cancel_button.setObjectName("Small")
        self.export_cancel_button.setFixedHeight(22)
        self.export_cancel_button.hide()
        self.export_cancel_button.clicked.connect(self._cancel_export)
        status.addPermanentWidget(self.export_cancel_button)
        version = QLabel(f"v{VERSION}")
        version.setObjectName("Muted")
        status.addPermanentWidget(version)

    def _build_topbar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(60)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(10)

        mark = brand_mark(32)

        brand = QVBoxLayout()
        brand.setContentsMargins(0, 0, 0, 0)
        brand.setSpacing(0)
        brand_name = QLabel(APP_NAME)
        brand_name.setObjectName("BrandName")
        brand_sub = QLabel(TAGLINE.upper())
        brand_sub.setObjectName("BrandSub")
        brand.addWidget(brand_name)
        brand.addWidget(brand_sub)

        layout.addWidget(mark)
        layout.addLayout(brand)
        layout.addSpacing(22)

        self.project_label = QLabel(self.project.name)
        self.project_label.setObjectName("ProjectName")
        layout.addWidget(self.project_label)
        layout.addStretch(1)

        self.undo_button = self._top_tool("undo", "Undo (Ctrl+Z)", self.undo)
        self.redo_button = self._top_tool("redo", "Redo (Ctrl+Shift+Z)", self.redo)
        layout.addWidget(self.undo_button)
        layout.addWidget(self.redo_button)
        layout.addSpacing(6)

        import_button = QPushButton("Import")
        import_button.setObjectName("Ghost")
        import_button.setIcon(make_icon("import", "#c9c9da"))
        import_button.setIconSize(QSize(15, 15))
        import_button.setToolTip("Import video, images or audio (Ctrl+I)")
        import_button.clicked.connect(lambda: self.import_media())
        layout.addWidget(import_button)

        text_button = QPushButton("Text")
        text_button.setObjectName("Ghost")
        text_button.setIcon(make_icon("text", "#c9c9da"))
        text_button.setIconSize(QSize(15, 15))
        text_button.setToolTip("Add a text layer (Ctrl+T)")
        text_button.clicked.connect(lambda: self.add_text())
        layout.addWidget(text_button)

        menu_button = QToolButton()
        menu_button.setText("···")
        menu_button.setObjectName("MenuDots")
        menu_button.setToolTip("Project menu")
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self._build_menu(menu_button))
        layout.addWidget(menu_button)

        self.export_button = QPushButton("Export")
        self.export_button.setObjectName("Primary")
        self.export_button.setIcon(make_icon("export", "#ffffff"))
        self.export_button.setIconSize(QSize(14, 14))
        self.export_button.setToolTip("Export video or GIF (Ctrl+E)")
        self.export_button.clicked.connect(lambda: self.export_video())
        layout.addWidget(self.export_button)
        return bar

    def _build_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.addAction("New project\tCtrl+N", lambda: self.new_project())
        menu.addAction("Open project…\tCtrl+O", lambda: self.open_project())
        menu.addAction("Save project\tCtrl+S", lambda: self.save_project())
        menu.addAction("Save project as…\tCtrl+Shift+S", lambda: self.save_project_as())
        menu.addAction(
            "Save current frame as PNG…\tCtrl+Shift+E", lambda: self.export_frame()
        )
        menu.addSeparator()
        menu.addAction("Project settings", lambda: self.show_project_settings())
        menu.addAction("CPU / GPU mode…", lambda: self.ask_acceleration())
        self.fast_preview_action = menu.addAction("Fast preview (lower resolution)")
        self.fast_preview_action.setCheckable(True)
        self.fast_preview_action.setChecked(self.fast_preview)
        self.fast_preview_action.toggled.connect(self.set_fast_preview)
        menu.addAction("Add marker at playhead\tM", lambda: self.add_marker())
        menu.addAction("Split all clips at playhead\tShift+S", lambda: self.split_all_at_playhead())
        self.loop_action = menu.addAction("Loop playback")
        self.loop_action.setCheckable(True)
        self.loop_action.setChecked(self._loop)
        self.loop_action.toggled.connect(self.set_loop_playback)
        menu.addAction("Clear timeline markers", lambda: self.clear_markers())
        menu.addAction("Keyboard shortcuts", lambda: self._show_shortcuts())
        menu.addAction("Switch to photo editor", lambda: self.open_photo_editor())
        menu.addAction("Switch to music creator", lambda: self.open_music_editor())
        menu.addAction(
            "Create custom animations — Editor Authors…", lambda: self.open_authors()
        )
        menu.addAction("Refresh animation list", lambda: self.refresh_animations())
        menu.addAction("Open animations folder", lambda: self.open_animations_folder())
        menu.addAction("Open projects folder", lambda: self.open_projects_folder())
        menu.addAction("Open Auto-Save folder", lambda: self.open_autosave_folder())
        menu.addSeparator()
        menu.addAction(f"About {APP_NAME}", lambda: self._about())
        return menu

    def _framed(
        self,
        widget: QWidget,
        object_name: str,
        minimum: int = 0,
        margins: int = 0,
    ) -> QFrame:
        frame = QFrame()
        frame.setObjectName(object_name)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(margins, margins, margins, margins)
        layout.setSpacing(0)
        layout.addWidget(widget)
        if minimum:
            frame.setMinimumWidth(minimum)
        return frame

    def _top_tool(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#c9c9da"))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _connect_signals(self) -> None:
        self.media_pool.importRequested.connect(lambda: self.import_media())
        self.media_pool.addRequested.connect(self.add_media_clip)
        self.media_pool.mediaActivated.connect(self.add_media_clip)

        self.preview.playPause.connect(self.toggle_play)
        self.preview.jumpStart.connect(self.seek_start)
        self.preview.jumpEnd.connect(self.seek_end)
        self.preview.stepBack.connect(lambda: self.step_frame(-1))
        self.preview.stepForward.connect(lambda: self.step_frame(1))

        self.inspector.editStarted.connect(self.push_undo)
        self.inspector.changed.connect(self.on_project_changed)
        self.inspector.voiceoverRequested.connect(self.generate_voiceover)
        self.inspector.voiceSampleRequested.connect(self.preview_voice_sample)

        self.timeline.canvas.playheadChanged.connect(self._on_timeline_seek)
        self.timeline.canvas.scrubStarted.connect(self._on_scrub_started)
        self.timeline.canvas.selectionChanged.connect(self._on_timeline_selection)
        self.timeline.canvas.editStarted.connect(self.push_undo)
        self.timeline.canvas.changed.connect(self.on_project_changed)
        self.timeline.canvas.mediaDropped.connect(self.add_media_clip)
        self.timeline.canvas.filesDropped.connect(self._handle_dropped_files)
        self.timeline.canvas.contextSplit.connect(
            lambda clip_id, at: self.split_clip(clip_id, at)
        )
        self.timeline.canvas.contextDelete.connect(self.delete_clip)
        self.timeline.canvas.contextDuplicate.connect(self.duplicate_clip)
        self.timeline.canvas.contextCopy.connect(self.copy_clip)
        self.timeline.canvas.contextCrossfade.connect(self.crossfade_with_next)
        self.timeline.canvas.contextRippleDelete.connect(self.ripple_delete_clip)
        self.timeline.canvas.contextPaste.connect(self.paste_clip)
        self.timeline.canvas.contextAddText.connect(self.add_text)
        self.timeline.canvas.contextAddMarker.connect(self.add_marker)
        self.timeline.splitRequested.connect(lambda: self.split_clip())
        self.timeline.deleteRequested.connect(lambda: self.delete_clip())
        self.timeline.addTextRequested.connect(lambda: self.add_text())
        self.timeline.addVideoTrackRequested.connect(lambda: self.add_track("video"))
        self.timeline.addAudioTrackRequested.connect(lambda: self.add_track("audio"))

    # -- project lifecycle -------------------------------------------------
    def _load_project_object(
        self,
        project: Project,
        path: Path | None,
        announce: bool = True,
        keep_recovery: bool = False,
    ) -> None:
        self.pause()
        self._stop_audio_preview()
        self._stop_voice_sample()
        self._cancel_audio_mix()
        if self._audio_path is not None:
            try:
                self._audio_path.unlink()
            except OSError:
                pass
        self._audio_signature = None
        self._audio_path = None
        if not keep_recovery:
            self._clear_autosave_file()
        self.project = project
        self.project_path = path
        self.selected_clip_id = None
        self._clipboard = None
        self.playhead = 0.0
        self.history.clear()
        self._dirty = False
        self._close_renderer()

        self.media_pool.refresh(project)
        self.timeline.set_project(project)
        self.timeline.select(None)
        self.inspector.set_selection(project, None, None)
        self.preview.set_project_info(project.width, project.height, project.fps)
        self.preview.set_empty_state(project.duration <= 0)
        self._ensure_renderer()
        self.set_playhead(0.0)
        self._update_title()
        self._update_history_buttons()
        self.timeline.canvas.setFocus()

        if announce:
            self.show_status(
                f"Opened “{project.name}” · {len(project.media)} media · "
                f"{sum(len(t.clips) for t in project.tracks)} clips"
            )

    def new_project(self) -> None:
        if not self.maybe_save():
            return
        self._load_project_object(Project(), None)
        self.show_status("New project · import media to begin")

    def open_project(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open project", str(self._last_project_dir), PROJECT_FILTER
        )
        if path:
            self.open_project_path(Path(path))

    def open_project_path(self, path: Path) -> None:
        if not path.exists():
            QMessageBox.warning(self, "Open project", f"File not found:\n{path}")
            return
        if not self.maybe_save():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            project = Project.from_dict(data)
        except Exception as exc:
            QMessageBox.warning(
                self, "Open project", f"Could not open this project:\n{exc}"
            )
            return
        self._last_project_dir = path.parent
        self._load_project_object(project, path)
        missing = [m.name for m in project.media.values() if m.missing]
        if missing:
            names = "\n".join(f"• {name}" for name in missing[:12])
            QMessageBox.warning(
                self,
                "Missing media",
                "These source files could not be found:\n\n"
                f"{names}\n\nAffected clips will show “Media offline”.",
            )

    def maybe_save(self) -> bool:
        if not self._dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Unsaved changes")
        box.setText(f"Save changes to “{self.project.name}”?")
        box.setInformativeText("Your edits will be lost if you don't save them.")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        result = box.exec()
        if result == QMessageBox.StandardButton.Save:
            return self.save_project()
        return result == QMessageBox.StandardButton.Discard

    def save_project(self) -> bool:
        if self.project_path is None:
            return self.save_project_as()
        return self._write_project(self.project_path)

    def save_project_as(self) -> bool:
        default = self.project_path or (
            self._last_project_dir / f"{safe_filename(self.project.name)}.cmed"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Save project", str(default), PROJECT_FILTER
        )
        if not path:
            return False
        target = Path(path)
        if target.suffix.lower() != PROJECT_EXTENSION:
            target = target.with_name(target.name + PROJECT_EXTENSION)
        if not self._write_project(target):
            return False
        self.project_path = target
        self._last_project_dir = target.parent
        return True

    def _write_project(self, path: Path) -> bool:
        adopt_name = self.project.name in ("", "Untitled project")
        if adopt_name:
            self.project.name = path.stem
            self.project_label.setText(self.project.name)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = json.dumps(
                self.project.to_dict(), indent=2, ensure_ascii=False
            )
            temp = path.with_suffix(path.suffix + ".tmp")
            temp.write_text(payload, encoding="utf-8")
            os.replace(temp, path)
        except OSError as exc:
            QMessageBox.warning(self, "Save project", f"Could not save:\n{exc}")
            return False
        if adopt_name:
            self.inspector.refresh()
        self._dirty = False
        self._clear_autosave_file()
        self._update_title()
        self.show_status(f"Saved to {path.name}")
        return True

    def open_projects_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(PROJECTS_DIR)))

    def open_autosave_folder(self) -> None:
        AUTOSAVE_DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(AUTOSAVE_DIR)))

    # -- auto-save ---------------------------------------------------------
    def _schedule_autosave(self) -> None:
        if self._dirty:
            self._autosave_timer.start()

    def _write_autosave(self) -> None:
        """Mirror the unsaved project to the Auto-Save folder after edits."""
        if not self._dirty:
            return
        try:
            AUTOSAVE_DIR.mkdir(parents=True, exist_ok=True)
            payload = {
                "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "project_path": str(self.project_path) if self.project_path else None,
                "project": self.project.to_dict(),
            }
            temp = AUTOSAVE_FILE.with_suffix(".tmp")
            temp.write_text(
                json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            os.replace(temp, AUTOSAVE_FILE)
        except (OSError, TypeError, ValueError):
            pass

    def _clear_autosave_file(self) -> None:
        self._autosave_timer.stop()
        try:
            AUTOSAVE_FILE.unlink(missing_ok=True)
        except OSError:
            pass

    def _offer_recovery(self) -> None:
        try:
            payload = json.loads(AUTOSAVE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        data = payload.get("project") if isinstance(payload, dict) else None
        if not isinstance(data, dict):
            self._clear_autosave_file()
            return
        try:
            project = Project.from_dict(data)
        except Exception:
            self._clear_autosave_file()
            return
        saved_at = payload.get("saved_at")
        clip_count = sum(len(track.clips) for track in project.tracks)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Recover unsaved work")
        box.setText(
            f"Codeman's Editor closed unexpectedly.\nRecover “{project.name}”?"
        )
        box.setInformativeText(
            f"Auto-saved {saved_at or 'recently'} · {clip_count} clip"
            f"{'s' if clip_count != 1 else ''}\n{AUTOSAVE_FILE}"
        )
        restore = box.addButton("Restore", QMessageBox.ButtonRole.AcceptRole)
        box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(restore)
        box.exec()
        if box.clickedButton() is not restore:
            self._clear_autosave_file()
            return
        path_text = payload.get("project_path")
        path = Path(path_text) if isinstance(path_text, str) and path_text else None
        self._load_project_object(project, path, announce=False, keep_recovery=True)
        self._dirty = True
        self._update_title()
        self._schedule_autosave()
        self.show_status("Recovered auto-saved work")

    def open_photo_editor(self) -> None:
        from .ui.photo_window import PhotoEditorWindow

        window = PhotoEditorWindow()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(1360, max(1100, available.width() - 80))
            height = min(900, max(720, available.height() - 80))
            window.resize(width, height)
            window.move(available.center() - window.rect().center())
        window.show()
        self._photo_window = window

    def open_music_editor(self) -> None:
        from .ui.music_window import MusicEditorWindow

        window = MusicEditorWindow()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(1440, max(1120, available.width() - 80))
            height = min(940, max(780, available.height() - 80))
            window.resize(width, height)
            window.move(available.center() - window.rect().center())
        window.show()
        self._music_window = window

    def open_authors(self) -> None:
        from .author_app import launch_author_program

        if launch_author_program():
            self.show_status(
                "Editor Authors opened — installed animations appear in every "
                "clip's Animation list"
            )
        else:
            QMessageBox.warning(
                self,
                "Editor Authors",
                "Editor Authors could not be started. Run authors.py from the "
                "project folder instead.",
            )

    def refresh_animations(self) -> None:
        from . import animations

        animations.installed_animations(force=True)
        self.inspector.refresh()
        self.show_status("Animation list refreshed")

    def open_animations_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(ANIMATIONS_DIR)))

    def show_project_settings(self) -> None:
        self.select_clip(None)

    def _about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<b>{APP_NAME}</b> v{VERSION}<br><br>"
            "A standalone, CapCut-style video and image editor built with "
            "Python, PySide6 and FFmpeg.<br><br>"
            "Projects save as <code>.cmed</code>; exports are H.264 MP4 "
            "with mixed AAC audio.<br><br>"
            "Exports use a hardware GPU encoder (NVENC / Quick Sync / AMF) "
            "when available, with automatic CPU fallback. GPU mode adds "
            "hardware decode and GPU-assisted scaling too.<br><br>"
            f"<span style='color:#9d8cff'>{TAGLINE}</span>",
        )

    def _show_shortcuts(self) -> None:
        rows = [
            ("Play / pause", "Space"),
            ("Split at playhead", "S"),
            ("Split all clips at playhead", "Shift + S"),
            ("Delete clip", "Del"),
            ("Duplicate clip", "Ctrl + D"),
            ("Copy / paste clip", "Ctrl + C / Ctrl + V"),
            ("Ripple delete", "Shift + Del"),
            ("Previous / next cut", "↑ / ↓"),
            ("Add timeline marker", "M"),
            ("Save current frame", "Ctrl + Shift + E"),
            ("Undo / redo", "Ctrl + Z / Ctrl + Shift + Z"),
            ("Step one frame", "← / →"),
            ("Jump one second", "Shift + ← / →"),
            ("Start / end", "Home / End"),
            ("Import media", "Ctrl + I"),
            ("Add text", "Ctrl + T"),
            ("New / open / save", "Ctrl + N / O / S"),
            ("Export video or GIF", "Ctrl + E"),
            ("Deselect", "Esc"),
        ]
        body = "".join(
            f"<tr><td style='padding:3px 18px 3px 0'>{name}</td>"
            f"<td style='padding:3px 0;color:#c8bdff'><b>{key}</b></td></tr>"
            for name, key in rows
        )
        QMessageBox.information(
            self,
            "Keyboard shortcuts",
            f"<table>{body}</table>",
        )

    # -- media -------------------------------------------------------------
    def import_media(self) -> None:
        start = self._last_import_dir if self._last_import_dir.exists() else Path.home()
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Import media", str(start), SUPPORTED_FILTER
        )
        if paths:
            self._last_import_dir = Path(paths[0]).parent
            self._import_with_setup([Path(p) for p in paths])

    def _handle_dropped_files(self, paths: list) -> None:
        candidates = [Path(str(p)) for p in paths if str(p).strip()]
        project_files = [
            p for p in candidates if p.suffix.lower() == PROJECT_EXTENSION
        ]
        if project_files:
            self.open_project_path(project_files[0])
            candidates = [p for p in candidates if p not in project_files]
        if candidates:
            self._import_with_setup(candidates)

    def _import_with_setup(self, paths: list[Path]) -> None:
        """Import selected media behind a setup screen, then ask CPU or GPU once."""
        if self.acceleration_choice is not None or not paths:
            self.import_paths(paths)
            return

        dialog = AccelerationDialog(self)
        dialog.begin_loading()
        dialog.setWindowModality(Qt.WindowModality.ApplicationModal)
        dialog.show()
        QApplication.processEvents()

        started = time.monotonic()
        added = self.import_paths(paths)
        if not added:
            dialog.close()
            return

        elapsed_ms = int((time.monotonic() - started) * 1000)
        delay = max(0, ACCELERATION_LOADING_MS - elapsed_ms)
        QTimer.singleShot(delay, dialog.show_choice)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        mode = dialog.choice if accepted and dialog.choice else "cpu"
        self._apply_acceleration(mode)

    def ask_acceleration(self) -> None:
        dialog = AccelerationDialog(self)
        dialog.show_choice()
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.choice:
            self._apply_acceleration(dialog.choice)

    def _apply_acceleration(self, mode: str) -> None:
        self.acceleration_choice = mode
        self.acceleration_pref = "auto" if mode == "gpu" else "cpu"
        accel.set_mode(mode)
        self._close_renderer()
        self.request_preview()
        if mode == "gpu":
            if accel.opencl_ready():
                self.show_status(
                    "GPU mode · rendering, filters, encode/decode and scaling use the GPU"
                )
            else:
                self.show_status(
                    "GPU mode · OpenCL is unavailable, so preview rendering stays on the CPU"
                )
        else:
            self.show_status("CPU mode · maximum compatibility on any device")

    def import_paths(self, paths: list[Path]) -> int:
        existing = {
            os.path.normcase(os.path.abspath(m.path))
            for m in self.project.media.values()
        }
        added: list[str] = []
        errors: list[str] = []
        skipped = 0
        todo: list[Path] = []
        for raw in paths:
            path = Path(raw)
            if kind_for_path(path) is None:
                skipped += 1
                continue
            key = os.path.normcase(os.path.abspath(path))
            if key in existing:
                skipped += 1
                continue
            existing.add(key)
            todo.append(path)

        if not todo:
            if skipped:
                self.show_status("Those files are already in the project.")
            return 0

        self.pause()
        self.show_status(f"Importing {len(todo)} file{'s' if len(todo) != 1 else ''}…")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        QApplication.processEvents()
        try:
            for path in todo:
                try:
                    item = probe_media(path)
                except MediaProbeError as exc:
                    errors.append(f"{path.name}: {exc}")
                    continue
                except Exception as exc:
                    errors.append(f"{path.name}: {exc}")
                    continue
                self.project.media[item.id] = item
                added.append(item.name)
        finally:
            QApplication.restoreOverrideCursor()

        if added:
            self.media_pool.refresh(self.project)
            if self.selected_clip_id is None:
                self.inspector.refresh()
            self._dirty = True
            self._update_title()
            self.show_status(
                f"Imported {len(added)} item{'s' if len(added) != 1 else ''}"
                + (f" · {skipped} skipped" if skipped else "")
            )
        if errors:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle("Import media")
            box.setText("Some files could not be imported.")
            box.setInformativeText(
                "\n".join(errors[:8])
                + ("\n…" if len(errors) > 8 else "")
                + "\n\nOther supported files were imported successfully."
                if added
                else "\n\n".join(errors[:8])
            )
            box.exec()
        return len(added)

    def _timeline_thumbnail(self, media_id: str, height: int):
        media = self.project.media.get(media_id)
        if media is None:
            return None
        image = media_thumbnail(media, max(24, int(height)))
        if image is None:
            return None
        try:
            return pil_to_pixmap(image)
        except Exception:
            return None

    # -- editing -----------------------------------------------------------
    def push_undo(self, key: str | None = None) -> None:
        self.pause()
        self.history.push(self.project.to_dict(), key)
        self._dirty = True
        self._schedule_autosave()
        self._update_title()
        self._update_history_buttons()

    def undo(self) -> None:
        state = self.history.undo(self.project.to_dict())
        if state is None:
            self.show_status("Nothing to undo")
            return
        self._apply_state(state)
        self.show_status("Undo")

    def redo(self) -> None:
        state = self.history.redo(self.project.to_dict())
        if state is None:
            self.show_status("Nothing to redo")
            return
        self._apply_state(state)
        self.show_status("Redo")

    def _apply_state(self, state: dict) -> None:
        self.pause()
        try:
            project = Project.from_dict(state)
        except Exception as exc:
            QMessageBox.warning(self, "Undo", f"Could not restore that step:\n{exc}")
            return
        # Imported media lives outside undo snapshots; keep bin items intact.
        for media_id, media in self.project.media.items():
            project.media.setdefault(media_id, media)
        keep_selection = self.selected_clip_id
        self.project = project
        self.media_pool.refresh(project)
        self.timeline.set_project(project)
        self._close_renderer()
        self._ensure_renderer()
        self.playhead = clamp(self.playhead, 0.0, project.duration)
        found = project.find_clip(keep_selection) if keep_selection else None
        self.select_clip(found[1].id if found else None)
        self.set_playhead(self.playhead)
        self.preview.set_project_info(project.width, project.height, project.fps)
        self._dirty = True
        self._update_title()
        self._update_history_buttons()

    def on_project_changed(self) -> None:
        self.playhead = clamp(self.playhead, 0.0, self.project.duration)
        self.timeline.refresh()
        self.timeline.set_playhead(self.playhead)
        self._ensure_renderer()
        self.preview.set_project_info(
            self.project.width, self.project.height, self.project.fps
        )
        self.preview.set_time(self.playhead, self.project.duration)
        if self.playing and self.project.duration <= 0:
            self.pause()
        if not self.playing:
            self.preview.set_empty_state(self.project.duration <= 0)
            self.request_preview()
        self._dirty = True
        self._schedule_autosave()
        self._update_title()
        self._update_history_buttons()

    def add_media_clip(
        self, media_id: str, at: float | None = None, track_id: str | None = None
    ) -> None:
        media = self.project.media.get(str(media_id))
        if media is None:
            return
        self.pause()
        preferred = "audio" if media.kind == "audio" else "video"
        track = self.project.track(track_id or None)
        if track is not None and track.kind != preferred:
            track = None
        if track is not None and track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        if track is None:
            unlocked = [
                t
                for t in self.project.tracks_of_kind(preferred)
                if not t.locked
            ]
            if unlocked:
                track = unlocked[0]
            elif self.project.tracks_of_kind(preferred):
                self.show_status(f"All {preferred} tracks are locked")
                return

        volume = 1.0 if media.kind != "video" or media.has_audio else 0.0
        if media.kind == "image":
            duration = DEFAULT_IMAGE_DURATION
        elif media.duration > 0:
            duration = media.duration
        else:
            duration = DEFAULT_IMAGE_DURATION
        duration = max(MIN_CLIP_DURATION, float(duration))

        self.push_undo(f"add-media-{media.id}-{new_id()}")
        if track is None:
            track = self.project.add_track(preferred)
        start = max(0.0, float(at)) if at is not None else self.playhead
        start = find_free_start(track, start, duration)
        clip = Clip(
            id=new_id(),
            kind=media.kind,
            start=start,
            duration=duration,
            media_id=media.id,
            name=media.name,
            volume=volume,
        )
        track.add_clip(clip)
        self.select_clip(clip.id)
        self.on_project_changed()
        self.timeline.ensure_visible(start)
        self.show_status(f"Added “{media.name}” to {track.name}")

    def add_text(self, at: float | None = None) -> None:
        self.pause()
        unlocked = [t for t in self.project.tracks_of_kind("text") if not t.locked]
        if not unlocked and self.project.tracks_of_kind("text"):
            self.show_status("All text tracks are locked")
            return
        self.push_undo(f"add-text-{new_id()}")
        track = unlocked[0] if unlocked else self.project.add_track("text")
        start = max(0.0, float(at)) if at is not None else self.playhead
        start = find_free_start(track, start, DEFAULT_TEXT_DURATION)
        clip = Clip(
            id=new_id(),
            kind="text",
            start=start,
            duration=DEFAULT_TEXT_DURATION,
            name="Text",
            text=TextStyle(),
        )
        track.add_clip(clip)
        self.select_clip(clip.id)
        self.on_project_changed()
        self.timeline.ensure_visible(start)
        self.show_status("Text added · type in the inspector")
        QTimer.singleShot(0, self.inspector.focus_text_field)

    # -- voiceovers --------------------------------------------------------
    def _voiceover_track(self) -> Track:
        for track in self.project.tracks_of_kind("audio"):
            if track.name.startswith("Voiceovers") and not track.locked:
                return track
        return self.project.add_track("audio", "Voiceovers")

    def _prune_media(self, media_id: str) -> bool:
        if any(
            clip.media_id == media_id
            for track in self.project.tracks
            for clip in track.clips
        ):
            return False
        return self.project.media.pop(media_id, None) is not None

    def _remove_linked_voiceover(self, clip: Clip) -> None:
        if clip.text is None or not clip.text.voice_clip_id:
            return
        linked = self.project.find_clip(clip.text.voice_clip_id)
        if linked is None:
            return
        track, audio_clip = linked
        if track.kind != "audio" or track.locked:
            return
        shared = any(
            other is not clip
            and other.text is not None
            and other.text.voice_clip_id == clip.text.voice_clip_id
            for other_track in self.project.tracks
            for other in other_track.clips
        )
        if shared:
            return
        if audio_clip in track.clips:
            track.clips.remove(audio_clip)
        if audio_clip.media_id and self._prune_media(audio_clip.media_id):
            self.media_pool.refresh(self.project)

    def generate_voiceover(self, clip_id: str) -> None:
        found = self.project.find_clip(clip_id)
        if found is None:
            return
        track, clip = found
        style = clip.text
        if clip.kind != "text" or style is None:
            return
        text = style.text.strip()
        if not text:
            self.show_status("Type some text before generating a voiceover")
            return
        voice = style.voice or tts.default_voice()
        if not voice:
            QMessageBox.warning(
                self,
                "Voiceover",
                "No Microsoft speech voices are installed on this PC.\n"
                "Add one in Windows Settings → Time & language → Speech.",
            )
            return

        existing_voice = (
            self.project.find_clip(style.voice_clip_id)
            if style.voice_clip_id
            else None
        )
        if (
            existing_voice is not None
            and existing_voice[0].kind == "audio"
            and existing_voice[0].locked
        ):
            self.show_status(
                f"“{existing_voice[0].name}” is locked — unlock it to update the voiceover"
            )
            return

        self.pause()
        self._stop_voice_sample()
        character = tts.voice_style(style.voice_style)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.show_status(
            f"Creating voiceover · {tts.voice_label(voice)} · {character.label}…"
        )
        QApplication.processEvents()
        result = None
        error: Exception | None = None
        try:
            result = tts.synthesize(text, voice, style.voice_rate, 100, character.key)
        except Exception as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if result is None:
            message = (
                str(error).strip()
                if error is not None
                else "The voiceover could not be created."
            )
            QMessageBox.warning(self, "Voiceover", message)
            self.show_status("Voiceover failed")
            return

        path, duration = result
        duration = max(MIN_CLIP_DURATION, float(duration))
        media_id = ""
        target = os.path.normcase(os.path.abspath(str(path)))
        for existing in self.project.media.values():
            if os.path.normcase(os.path.abspath(existing.path)) == target:
                existing.missing = False
                media_id = existing.id
                break
        added_media = False
        if not media_id:
            try:
                item = probe_media(path)
            except MediaProbeError as exc:
                QMessageBox.warning(self, "Voiceover", str(exc))
                return
            first_line = text.splitlines()[0].strip()[:40]
            item.name = f"Voiceover · {first_line}" if first_line else "Voiceover"
            self.project.media[item.id] = item
            media_id = item.id
            added_media = True

        self.push_undo(f"voiceover-{clip.id}-{new_id()}")
        linked = (
            self.project.find_clip(style.voice_clip_id)
            if style.voice_clip_id
            else None
        )
        if linked is not None and linked[0].kind != "audio":
            linked = None
        old_media_id = None
        if linked is not None:
            voice_track, audio_clip = linked
            old_media_id = audio_clip.media_id
            audio_clip.media_id = media_id
            audio_clip.start = max(0.0, clip.start)
            audio_clip.duration = duration
            audio_clip.source_in = 0.0
            audio_clip.speed = 1.0
            audio_clip.volume = clamp(style.voice_volume, 0.0, 2.0)
            audio_clip.name = self.project.media[media_id].name
            voice_track.sort()
        else:
            voice_track = self._voiceover_track()
            audio_clip = Clip(
                id=new_id(),
                kind="audio",
                start=max(0.0, clip.start),
                duration=duration,
                media_id=media_id,
                name=self.project.media[media_id].name,
                volume=clamp(style.voice_volume, 0.0, 2.0),
            )
            voice_track.add_clip(audio_clip)
            style.voice_clip_id = audio_clip.id
        style.voice = voice
        style.voice_style = character.key

        extended = False
        if duration > clip.duration + 0.01:
            next_start = min(
                (
                    other.start
                    for other in track.clips
                    if other is not clip and other.start > clip.start + 1e-4
                ),
                default=clip.start + duration,
            )
            target_duration = max(
                clip.duration, min(duration, next_start - clip.start)
            )
            if target_duration > clip.duration + 0.01:
                clip.duration = target_duration
                track.sort()
                extended = True

        pruned = (
            old_media_id is not None
            and old_media_id != media_id
            and self._prune_media(old_media_id)
        )
        if added_media or pruned:
            self.media_pool.refresh(self.project)
        self.on_project_changed()
        self.inspector.refresh()
        suffix = " · text extended to fit" if extended else ""
        self.show_status(
            f"Voiceover ready · {fmt_duration(duration)} on {voice_track.name}{suffix}"
        )

    def preview_voice_sample(
        self, voice: str, rate: int, text: str, style: str = "natural"
    ) -> None:
        if not (voice or "").strip():
            self.show_status("Choose a Microsoft voice first")
            return
        self.pause()
        self._stop_voice_sample()
        character = tts.voice_style(style)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.show_status(f"Rendering voice sample · {character.label}…")
        QApplication.processEvents()
        result = None
        error: Exception | None = None
        try:
            result = tts.synthesize(text, voice, rate, 95, character.key)
        except Exception as exc:
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if result is None:
            message = (
                str(error).strip()
                if error is not None
                else "The voice sample could not be created."
            )
            QMessageBox.warning(self, "Voice sample", message)
            return
        path, _duration = result
        player = self._ensure_voice_player()
        if player is None:
            self.show_status("Audio playback is unavailable")
            return
        player.setSource(QUrl.fromLocalFile(str(path)))
        player.play()
        self.show_status(
            f"Playing sample · {tts.voice_label(voice)} · {character.label}"
        )

    def _ensure_voice_player(self) -> QMediaPlayer | None:
        if self._voice_player is None:
            try:
                self._voice_sink = QAudioOutput(self)
                self._voice_sink.setVolume(1.0)
                self._voice_player = QMediaPlayer(self)
                self._voice_player.setAudioOutput(self._voice_sink)
            except Exception:
                self._voice_player = None
        return self._voice_player

    def _stop_voice_sample(self) -> None:
        if self._voice_player is not None:
            self._voice_player.stop()

    def add_track(self, kind: str) -> None:
        self.pause()
        self.push_undo(f"add-track-{kind}-{new_id()}")
        track = self.project.add_track(kind)
        self.on_project_changed()
        self.show_status(f"Added {track.name}")

    def split_clip(self, clip_id: str | None = None, at: float | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to split")
            return
        track, clip = found
        if track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        split_at = self.playhead if at is None else float(at)
        if not (
            clip.start + MIN_CLIP_DURATION <= split_at <= clip.end - MIN_CLIP_DURATION
        ):
            self.show_status("Place the playhead inside the clip to split it")
            return
        self.pause()
        self.push_undo(f"split-{clip.id}-{int(split_at * 1000)}")
        left_duration = split_at - clip.start
        right = clip.clone(
            id=new_id(),
            start=split_at,
            duration=clip.end - split_at,
            source_in=clip.source_in + left_duration * clip.speed,
        )
        if right.text is not None:
            right.text.voice_clip_id = None
        clip.duration = left_duration
        track.add_clip(right)
        track.sort()
        self.select_clip(right.id)
        self.on_project_changed()
        self.set_playhead(split_at)
        self.timeline.ensure_visible(split_at)
        self.show_status("Clip split")

    def split_all_at_playhead(self) -> None:
        at = self.playhead
        targets: list[tuple[object, object]] = []
        for track in self.project.tracks:
            if track.locked:
                continue
            for clip in track.clips:
                if clip.start + MIN_CLIP_DURATION <= at <= clip.end - MIN_CLIP_DURATION:
                    targets.append((track, clip))
        if not targets:
            self.show_status("No unlocked clips cross the playhead here")
            return
        self.pause()
        self.push_undo(f"split-all-{int(round(at * 1000))}-{new_id()}")
        for track, clip in targets:
            left_duration = at - clip.start
            right = clip.clone(
                id=new_id(),
                start=at,
                duration=clip.end - at,
                source_in=clip.source_in + left_duration * clip.speed,
            )
            if right.text is not None:
                right.text.voice_clip_id = None
            clip.duration = left_duration
            track.add_clip(right)
            track.sort()
        self.select_clip(None)
        self.on_project_changed()
        self.set_playhead(at)
        self.timeline.ensure_visible(at)
        count = len(targets)
        self.show_status(f"Split {count} clip{'s' if count != 1 else ''} at the playhead")

    def delete_clip(self, clip_id: str | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to delete")
            return
        track, clip = found
        if track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        self.pause()
        self.push_undo(f"delete-{clip.id}")
        if clip in track.clips:
            track.clips.remove(clip)
        self._remove_linked_voiceover(clip)
        self.select_clip(None)
        self.on_project_changed()
        self.show_status("Clip deleted")

    def duplicate_clip(self, clip_id: str | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to duplicate")
            return
        track, clip = found
        if track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        self.pause()
        self.push_undo(f"duplicate-{clip.id}-{new_id()}")
        start = find_free_start(track, clip.end, clip.duration)
        copy = clip.clone(id=new_id(), start=start)
        if copy.text is not None:
            copy.text.voice_clip_id = None
        track.add_clip(copy)
        self.select_clip(copy.id)
        self.on_project_changed()
        self.timeline.ensure_visible(start)
        self.show_status("Clip duplicated")

    def copy_clip(self, clip_id: str | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to copy")
            return
        track, clip = found
        self._clipboard = {"clip": clip.to_dict(), "track_id": track.id}
        self.show_status("Clip copied · Ctrl+V to paste at the playhead")

    def paste_clip(self) -> None:
        if not self._clipboard:
            self.show_status("Nothing copied yet · select a clip and press Ctrl+C")
            return
        clip = Clip.from_dict(self._clipboard["clip"])
        if clip.text is not None:
            clip.text.voice_clip_id = None
        kind = (
            "text"
            if clip.kind == "text"
            else ("audio" if clip.kind == "audio" else "video")
        )
        track = self.project.track(self._clipboard.get("track_id"))
        if track is not None and (track.locked or track.kind != kind):
            track = None
        if track is None:
            options = [
                candidate
                for candidate in self.project.tracks_of_kind(kind)
                if not candidate.locked
            ]
            if not options:
                self.show_status(f"No unlocked {kind} track for this clip")
                return
            track = options[0]
        self.pause()
        self.push_undo(f"paste-{new_id()}")
        clip.id = new_id()
        clip.start = find_free_start(track, self.playhead, clip.duration)
        track.add_clip(clip)
        self.select_clip(clip.id)
        self.on_project_changed()
        self.timeline.ensure_visible(clip.start)
        self.show_status("Clip pasted at the playhead")

    def crossfade_with_next(self, clip_id: str | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to crossfade")
            return
        track, clip = found
        if track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        next_clip = None
        for other in track.clips:
            if other.id == clip.id or other.start <= clip.start + 1e-6:
                continue
            if next_clip is None or other.start < next_clip.start:
                next_clip = other
        if next_clip is None:
            self.show_status("No clip after this one on the track")
            return
        overlap = max(
            0.1, min(0.5, clip.duration * 0.5, next_clip.duration * 0.5)
        )
        self.pause()
        self.push_undo(f"crossfade-{clip.id}-{next_clip.id}")
        next_clip.start = max(0.0, clip.end - overlap)
        clip.filters["fade_out"] = overlap
        next_clip.filters["fade_in"] = overlap
        track.sort()
        self.select_clip(clip.id)
        self.on_project_changed()
        self.timeline.ensure_visible(next_clip.start)
        self.show_status(f"Crossfade added · {overlap:.2f} s")

    def ripple_delete_clip(self, clip_id: str | None = None) -> None:
        found = self.project.find_clip(clip_id or self.selected_clip_id or "")
        if found is None:
            self.show_status("Select a clip to ripple delete")
            return
        track, clip = found
        if track.locked:
            self.show_status(f"“{track.name}” is locked")
            return
        self.pause()
        self.push_undo(f"ripple-delete-{clip.id}")
        if clip in track.clips:
            track.clips.remove(clip)
        self._remove_linked_voiceover(clip)
        for other in track.clips:
            if other.start >= clip.end - 1e-6:
                other.start = max(0.0, other.start - clip.duration)
        track.sort()
        self.select_clip(None)
        self.on_project_changed()
        self.show_status("Clip ripple-deleted · later clips closed the gap")

    def jump_cut(self, direction: int) -> None:
        edges = {0.0, round(self.project.duration, 3)}
        edges.update(round(marker, 3) for marker in self.project.markers)
        for track in self.project.tracks:
            for clip in track.clips:
                edges.add(round(clip.start, 3))
                edges.add(round(clip.end, 3))
        ordered = sorted(edges)
        target = None
        if direction < 0:
            for edge in reversed(ordered):
                if edge < self.playhead - 1e-3:
                    target = edge
                    break
        else:
            for edge in ordered:
                if edge > self.playhead + 1e-3:
                    target = edge
                    break
        if target is None:
            self.show_status("No more cuts in that direction")
            return
        self.pause()
        self.set_playhead(target)
        self.timeline.ensure_visible(target)

    def select_clip(self, clip_id: str | None) -> None:
        found = self.project.find_clip(clip_id) if clip_id else None
        if found is None:
            self.selected_clip_id = None
            self.timeline.select(None)
            self.inspector.set_selection(self.project, None, None)
            return
        track, clip = found
        self.selected_clip_id = clip.id
        self.timeline.select(clip.id)
        self.inspector.set_selection(self.project, track, clip)

    def _on_timeline_selection(self, clip_id) -> None:
        self.select_clip(str(clip_id) if clip_id else None)

    # -- playback ----------------------------------------------------------
    def _preview_dimensions(self) -> tuple[int, int]:
        limit = PREVIEW_FAST_MAX_DIM if self.fast_preview else PREVIEW_MAX_DIM
        longest = max(2, self.project.width, self.project.height)
        scale = limit / float(longest)
        width = max(2, int(round(self.project.width * scale)))
        height = max(2, int(round(self.project.height * scale)))
        return width, height

    def set_fast_preview(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.fast_preview == enabled:
            return
        self.fast_preview = enabled
        self._close_renderer()
        self.request_preview()
        if enabled:
            self.show_status("Fast preview on · frames render at a lower resolution")
        else:
            self.show_status("Fast preview off · full preview resolution")

    def _ensure_renderer(self) -> None:
        width, height = self._preview_dimensions()
        if (
            self._renderer is None
            or self._renderer.project is not self.project
            or (self._renderer.width, self._renderer.height) != (width, height)
        ):
            if self._renderer is not None:
                self._renderer.close()
            self._renderer = FrameRenderer(self.project, width, height)

    def _close_renderer(self) -> None:
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None

    def request_preview(self) -> None:
        if self.playing or self._preview_timer.isActive():
            return
        self._preview_timer.start(25)

    def _render_preview(self) -> None:
        self._ensure_renderer()
        if self._renderer is None:
            return
        try:
            frame = self._renderer.render(self.playhead)
        except Exception as exc:
            self.show_status(f"Preview error: {exc}")
            return
        self.preview.set_frame(frame)
        self.preview.set_time(self.playhead, self.project.duration)
        if not self.playing:
            self.preview.set_empty_state(self.project.duration <= 0)

    def set_playhead(self, seconds: float) -> None:
        self._set_playhead_raw(seconds)
        self.request_preview()

    def _set_playhead_raw(self, seconds: float) -> None:
        duration = max(0.0, self.project.duration)
        self.playhead = clamp(float(seconds), 0.0, duration)
        self.timeline.set_playhead(self.playhead)
        self.preview.set_time(self.playhead, duration)

    def _on_timeline_seek(self, seconds: float) -> None:
        if self.playing:
            self.pause()
        self._set_playhead_raw(seconds)
        self.request_preview()
        self.timeline.ensure_visible(self.playhead)

    def _on_scrub_started(self) -> None:
        if self.playing:
            self.pause()

    def set_loop_playback(self, enabled: bool) -> None:
        self._loop = bool(enabled)
        if hasattr(self, "loop_action") and self.loop_action.isChecked() != self._loop:
            self.loop_action.setChecked(self._loop)
        self.show_status("Loop playback on" if self._loop else "Loop playback off")

    def toggle_play(self) -> None:
        if self.playing:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if self.project.duration <= 0.05:
            self.show_status("Add clips to the timeline before playing")
            return
        if self.playhead >= self.project.duration - 0.02:
            self._set_playhead_raw(0.0)
        self._preview_timer.stop()
        self._start_audio_preview()
        self.playing = True
        self._playing_from = self.playhead
        self._play_start = time.monotonic()
        self.preview.set_playing(True)
        self._play_timer.start()
        self._render_preview()

    def pause(self) -> None:
        if not self.playing:
            return
        self.playing = False
        self._play_timer.stop()
        self._stop_audio_preview()
        self.preview.set_playing(False)
        self.request_preview()

    # -- audio preview -----------------------------------------------------
    def _ensure_audio_player(self) -> QMediaPlayer | None:
        if self._audio_player is None:
            try:
                self._audio_sink = QAudioOutput(self)
                self._audio_sink.setVolume(1.0)
                self._audio_player = QMediaPlayer(self)
                self._audio_player.setAudioOutput(self._audio_sink)
            except Exception:
                self._audio_player = None
        return self._audio_player

    def _audio_signature_of(self) -> tuple:
        return (
            round(self.project.duration, 3),
            tuple(
                (
                    spec["path"],
                    round(spec["start"], 3),
                    round(spec["src_start"], 3),
                    round(spec["src_end"], 3),
                    round(spec["speed"], 3),
                    round(spec["volume"], 3),
                    round(spec["fade_in"], 3),
                    round(spec["fade_out"], 3),
                )
                for spec in collect_audio(self.project)
            ),
        )

    def _audio_mix_target(self, signature: tuple) -> Path:
        digest = hashlib.md5(repr(signature).encode("utf-8")).hexdigest()[:12]
        return Path(tempfile.gettempdir()) / f"codemans_audio_{digest}.wav"

    def _adopt_audio_mix(self, path: Path, signature: tuple) -> None:
        old = self._audio_path
        self._audio_path = Path(path)
        self._audio_signature = signature
        if old is not None and old != self._audio_path:
            try:
                old.unlink()
            except OSError:
                pass

    def _play_audio_file(self, player: QMediaPlayer, path: Path) -> None:
        player.setSource(QUrl.fromLocalFile(str(path)))
        player.setPosition(max(0, int(round(self.playhead * 1000))))
        player.play()

    def _queue_audio_mix(self, signature: tuple, target: Path) -> None:
        job = self._audio_job
        if job is not None and job.isRunning():
            if job.signature == signature:
                return
            job.cancel()
        job = AudioMixJob(
            self.project.to_dict(),
            str(target),
            signature,
            parent=self,
        )
        job.ready.connect(self._on_audio_mix_ready)
        job.failed.connect(self._on_audio_mix_failed)
        job.finished.connect(lambda: self._audio_mix_thread_done(job))
        self._audio_job = job
        self.show_status("Preparing audio preview…")
        job.start()

    def _on_audio_mix_ready(self, path: str) -> None:
        job = self.sender()
        if not isinstance(job, AudioMixJob) or job is not self._audio_job:
            return
        self._adopt_audio_mix(Path(path), job.signature)
        if self.playing:
            player = self._ensure_audio_player()
            if player is not None:
                self._play_audio_file(player, self._audio_path)
        elif self.status_label.text() == "Preparing audio preview…":
            self.show_status("Audio preview ready")

    def _on_audio_mix_failed(self, message: str) -> None:
        job = self.sender()
        if isinstance(job, AudioMixJob) and job is self._audio_job:
            if self.playing:
                self.show_status("Could not prepare the audio preview")

    def _audio_mix_thread_done(self, job: AudioMixJob) -> None:
        if self._audio_job is job:
            self._audio_job = None
        job.deleteLater()

    def _cancel_audio_mix(self) -> None:
        job = self._audio_job
        if job is not None and job.isRunning():
            job.cancel()

    def _start_audio_preview(self) -> None:
        player = self._ensure_audio_player()
        if player is None:
            return
        try:
            specs = collect_audio(self.project)
        except Exception:
            specs = []
        if not specs:
            self._audio_signature = None
            player.stop()
            return
        signature = self._audio_signature_of()
        if (
            signature == self._audio_signature
            and self._audio_path is not None
            and self._audio_path.exists()
        ):
            self._play_audio_file(player, self._audio_path)
            return
        target = self._audio_mix_target(signature)
        if target.exists():
            self._adopt_audio_mix(target, signature)
            self._play_audio_file(player, target)
            return
        player.stop()
        self._queue_audio_mix(signature, target)

    def _stop_audio_preview(self) -> None:
        if self._audio_player is not None:
            self._audio_player.stop()

    def _play_tick(self) -> None:
        if not self.playing:
            return
        duration = self.project.duration
        elapsed = time.monotonic() - self._play_start
        position = self._playing_from + elapsed
        if duration <= 0:
            self.pause()
            return
        if position >= duration - 0.001:
            if self._loop:
                self._playing_from = 0.0
                self._play_start = time.monotonic()
                self._set_playhead_raw(0.0)
                self._start_audio_preview()
                self._render_preview()
                return
            self.playing = False
            self._play_timer.stop()
            self._stop_audio_preview()
            self.preview.set_playing(False)
            self._set_playhead_raw(max(0.0, duration - 0.04))
            self.timeline.ensure_visible(self.playhead)
            self._render_preview()
            return
        self._set_playhead_raw(position)
        self.timeline.ensure_visible(position)
        self._render_preview()

    def seek_start(self) -> None:
        self.pause()
        self.set_playhead(0.0)
        self.timeline.ensure_visible(0.0)

    def seek_end(self) -> None:
        self.pause()
        end = max(0.0, self.project.duration - 0.04)
        self.set_playhead(end)
        self.timeline.ensure_visible(end)

    def step_frame(self, direction: int) -> None:
        self.pause()
        step = 1.0 / max(1.0, float(self.project.fps))
        self.set_playhead(self.playhead + direction * step)
        self.timeline.ensure_visible(self.playhead)

    # -- export ------------------------------------------------------------
    def add_marker(self, at: float | None = None) -> None:
        moment = self.playhead if at is None else float(at)
        moment = max(0.0, round(moment, 3))
        if any(abs(existing - moment) < 0.02 for existing in self.project.markers):
            self.show_status("A marker already sits at this moment")
            return
        self.push_undo(f"marker-{new_id()}")
        self.project.markers.append(moment)
        self.project.markers.sort()
        self.on_project_changed()
        self.show_status("Timeline marker added")

    def clear_markers(self) -> None:
        if not self.project.markers:
            self.show_status("There are no markers to clear")
            return
        self.push_undo(f"markers-clear-{new_id()}")
        self.project.markers.clear()
        self.on_project_changed()
        self.show_status("Timeline markers cleared")

    def export_frame(self) -> None:
        self.pause()
        stem = safe_filename(self.project.name)
        default = EXPORTS_DIR / (
            f"{stem} frame {int(round(self.playhead * 1000))}ms.png"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Save current frame", str(default), "PNG image (*.png)"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.lower() != ".png":
            target = target.with_suffix(".png")
        try:
            renderer = FrameRenderer(
                self.project, self.project.width, self.project.height
            )
            try:
                frame = renderer.render(self.playhead)
            finally:
                renderer.close()
            target.parent.mkdir(parents=True, exist_ok=True)
            frame.convert("RGB").save(target, "PNG")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(
                self, "Save frame", f"Could not save the frame:\n{exc}"
            )
            return
        self.show_status(f"Frame saved · {target.name}")

    def export_video(self) -> None:
        if self._export_job is not None:
            self.show_status("An export is already running")
            return
        if self.project.duration <= 0.05:
            QMessageBox.information(
                self, "Export video", "Add clips to the timeline before exporting."
            )
            return
        self.pause()
        dialog = ExportDialog(
            self.project, self, encoder_pref=self.acceleration_pref
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            path, width, height, fps, crf, encoder, fmt = dialog.result_settings()
        except Exception:
            return

        # Free the preview's decoded-image cache so the export thread gets full RAM.
        self._close_renderer()
        self.request_preview()
        self._write_autosave()

        self.export_progress.setValue(0)
        self.export_progress.show()
        self.export_cancel_button.setEnabled(True)
        self.export_cancel_button.show()
        self.export_button.setEnabled(False)
        self.show_status("Preparing export…")

        job = ExportJob(
            self.project.to_dict(),
            str(path),
            width,
            height,
            fps,
            crf,
            encoder,
            fmt,
            parent=self,
        )
        job.progress.connect(self.export_progress.setValue)
        job.status.connect(self.show_status)
        job.finished_ok.connect(self._export_succeeded)
        job.failed.connect(self._export_failed)
        job.finished.connect(lambda: self._export_thread_finished(job))
        self._export_job = job
        job.start()

    def _cancel_export(self) -> None:
        if self._export_job is not None:
            self._export_job.cancel()
            self.export_cancel_button.setEnabled(False)
            self.show_status("Cancelling export…")

    def _export_succeeded(self, path: str) -> None:
        self._last_export = Path(path)
        self.show_status(f"Export complete · {Path(path).name}")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Export complete")
        box.setTitle("Export complete")
        box.setText("Your export is ready.")
        box.setInformativeText(str(path))
        open_button = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))

    def _export_failed(self, message: str) -> None:
        if message.strip().lower() == "export cancelled.":
            self.show_status("Export cancelled")
            return
        self.show_status("Export failed")
        QMessageBox.critical(self, "Export failed", message)

    def _export_thread_finished(self, job: ExportJob) -> None:
        self.export_progress.hide()
        self.export_cancel_button.hide()
        self.export_button.setEnabled(True)
        if self._export_job is job:
            self._export_job = None
        job.deleteLater()

    # -- chrome ------------------------------------------------------------
    def _update_title(self) -> None:
        self.project_label.setText(self.project.name)
        marker = " *" if self._dirty else ""
        self.setWindowTitle(f"{self.project.name}{marker} — {APP_NAME}")

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.history.can_undo)
        self.redo_button.setEnabled(self.history.can_redo)

    def show_status(self, message: str) -> None:
        self.status_label.setText(message)

    # -- keyboard ----------------------------------------------------------
    def _is_text_input(self) -> bool:
        widget = QApplication.focusWidget()
        return isinstance(
            widget,
            (
                QLineEdit,
                QPlainTextEdit,
                QTextEdit,
                QAbstractSpinBox,
                QComboBox,
                QAbstractSlider,
            ),
        )

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt override
        if event.type() != QEvent.Type.KeyPress:
            return super().eventFilter(watched, event)
        app = QApplication.instance()
        if app.activePopupWidget() is not None or app.activeModalWidget() is not None:
            return False
        if not self.isActiveWindow():
            return False
        if self._handle_key(event):
            return True
        return super().eventFilter(watched, event)

    def _handle_key(self, event) -> bool:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        typing = self._is_text_input()

        if typing:
            if not ctrl:
                return False
            if key not in (Qt.Key.Key_S, Qt.Key.Key_E, Qt.Key.Key_O):
                return False
            if key == Qt.Key.Key_E and shift:
                return False

        if ctrl:
            if key == Qt.Key.Key_Z:
                self.redo() if shift else self.undo()
                return True
            if key == Qt.Key.Key_Y:
                self.redo()
                return True
            if key == Qt.Key.Key_S:
                self.save_project_as() if shift else self.save_project()
                return True
            if key == Qt.Key.Key_O:
                self.open_project()
                return True
            if key == Qt.Key.Key_N:
                self.new_project()
                return True
            if key == Qt.Key.Key_I:
                self.import_media()
                return True
            if key == Qt.Key.Key_E:
                if shift:
                    self.export_frame()
                else:
                    self.export_video()
                return True
            if key == Qt.Key.Key_C:
                self.copy_clip()
                return True
            if key == Qt.Key.Key_V:
                self.paste_clip()
                return True
            if key == Qt.Key.Key_T:
                self.add_text()
                return True
            if key == Qt.Key.Key_D:
                self.duplicate_clip()
                return True
            return False

        if key == Qt.Key.Key_Space:
            if event.isAutoRepeat():
                return True
            self.toggle_play()
            return True
        if key == Qt.Key.Key_S:
            if shift:
                self.split_all_at_playhead()
            else:
                self.split_clip()
            return True
        if key == Qt.Key.Key_M:
            self.add_marker()
            return True
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if shift:
                self.ripple_delete_clip()
            else:
                self.delete_clip()
            return True
        if key == Qt.Key.Key_Escape:
            self.select_clip(None)
            return True
        if key == Qt.Key.Key_Home:
            self.seek_start()
            return True
        if key == Qt.Key.Key_End:
            self.seek_end()
            return True
        if key == Qt.Key.Key_Up:
            self.jump_cut(-1)
            return True
        if key == Qt.Key.Key_Down:
            self.jump_cut(1)
            return True
        if key == Qt.Key.Key_Left:
            if shift:
                self.pause()
                self.set_playhead(self.playhead - 1.0)
                self.timeline.ensure_visible(self.playhead)
            else:
                self.step_frame(-1)
            return True
        if key == Qt.Key.Key_Right:
            if shift:
                self.pause()
                self.set_playhead(self.playhead + 1.0)
                self.timeline.ensure_visible(self.playhead)
            else:
                self.step_frame(1)
            return True
        return False

    # -- drag and drop -----------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and kind_for_path(url.toLocalFile()):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        paths = [
            url.toLocalFile()
            for url in event.mimeData().urls()
            if url.isLocalFile()
        ]
        if paths:
            self._handle_dropped_files(paths)
            event.acceptProposedAction()

    # -- close -------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._export_job is not None and self._export_job.isRunning():
            answer = QMessageBox.question(
                self,
                "Export in progress",
                "An export is still running. Cancel it and close?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._export_job.cancel()
            if not self._export_job.wait(10000):
                event.ignore()
                self.show_status("Still cancelling the export…")
                return
        if not self.maybe_save():
            event.ignore()
            return
        audio_job = self._audio_job
        if audio_job is not None and audio_job.isRunning():
            audio_job.cancel()
            audio_job.wait(5000)
        self._audio_job = None
        self._clear_autosave_file()
        self.pause()
        self._stop_voice_sample()
        if self._audio_player is not None:
            self._audio_player.stop()
            self._audio_player.setSource(QUrl())
        if self._voice_player is not None:
            self._voice_player.setSource(QUrl())
        if self._audio_path is not None:
            try:
                self._audio_path.unlink()
            except OSError:
                pass
        self._close_renderer()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        event.accept()