from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import EXPORTS_DIR
from ..gpu import status_text as gpu_status_text
from ..model import Project
from ..utils import fmt_duration, safe_filename


RESOLUTIONS = [
    ("4K UHD — 3840 × 2160", (3840, 2160)),
    ("1080p — 1920 × 1080", (1920, 1080)),
    ("720p — 1280 × 720", (1280, 720)),
    ("480p — 854 × 480", (854, 480)),
    ("Vertical — 1080 × 1920", (1080, 1920)),
]

QUALITIES = [
    ("High — best quality", 18),
    ("Balanced — recommended", 23),
    ("Small file — fast upload", 28),
]

FORMATS = [
    ("MP4 — H.264 video + AAC audio", "mp4"),
    ("Animated GIF — silent, loops forever", "gif"),
]


class ExportDialog(QDialog):
    """Collects export settings before handing off to the export thread."""

    def __init__(
        self,
        project: Project,
        parent: QWidget | None = None,
        encoder_pref: str = "auto",
    ) -> None:
        super().__init__(parent)
        self.project = project
        self._encoder_pref = encoder_pref
        self.setWindowTitle("Export video")
        self.setModal(True)
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)

        title = QLabel("Export video")
        title.setStyleSheet("font-size: 20px; font-weight: 800; color: #f4f4fb;")
        root.addWidget(title)

        subtitle = QLabel(
            f"{fmt_duration(project.duration)} · {project.width} × {project.height} · {project.fps} fps"
        )
        subtitle.setObjectName("Muted")
        root.addWidget(subtitle)

        line = QFrame()
        line.setObjectName("Divider")
        line.setFixedHeight(1)
        root.addWidget(line)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(12)

        path_row = QWidget()
        path_layout = QHBoxLayout(path_row)
        path_layout.setContentsMargins(0, 0, 0, 0)
        path_layout.setSpacing(8)
        self.path_edit = QLineEdit(str(EXPORTS_DIR / f"{safe_filename(project.name)}.mp4"))
        self.path_edit.setClearButtonEnabled(True)
        self.path_edit.setCursorPosition(0)
        self.path_edit.setToolTip(self.path_edit.text())
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse)
        path_layout.addWidget(self.path_edit, 1)
        path_layout.addWidget(browse)
        form.addRow("Save to", path_row)

        self.format_combo = QComboBox()
        for label, fmt in FORMATS:
            self.format_combo.addItem(label, fmt)
        form.addRow("Format", self.format_combo)

        self.size_combo = QComboBox()
        current = f"Project — {project.width} × {project.height}"
        self.size_combo.addItem(current, (project.width, project.height))
        seen = {(project.width, project.height)}
        for label, size in RESOLUTIONS:
            if size not in seen:
                self.size_combo.addItem(label, size)
                seen.add(size)
        form.addRow("Resolution", self.size_combo)

        self.fps_combo = QComboBox()
        self.fps_combo.addItem(f"Project — {project.fps} fps", project.fps)
        seen_fps = {project.fps}
        for rate in (24, 30, 60):
            if rate not in seen_fps:
                self.fps_combo.addItem(f"{rate} fps", rate)
                seen_fps.add(rate)
        form.addRow("Frame rate", self.fps_combo)

        self.quality_combo = QComboBox()
        for label, crf in QUALITIES:
            self.quality_combo.addItem(label, crf)
        self.quality_combo.setCurrentIndex(1)
        form.addRow("Quality", self.quality_combo)

        self.encoder_combo = QComboBox()
        self.encoder_combo.addItem("Auto — GPU if available", "auto")
        self.encoder_combo.addItem("CPU — libx264 (most compatible)", "cpu")
        preferred = self.encoder_combo.findData(encoder_pref)
        if preferred >= 0:
            self.encoder_combo.setCurrentIndex(preferred)
        form.addRow("Encoder", self.encoder_combo)

        hint = QLabel(
            "CPU mode selected — export uses software encoding (libx264)."
            if encoder_pref == "cpu"
            else gpu_status_text()
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        self.hint = hint
        form.addRow("", hint)

        self.summary = QLabel()
        self.summary.setObjectName("Muted")
        self.summary.setWordWrap(True)
        form.addRow("", self.summary)

        root.addLayout(form)
        root.addStretch(1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        self.export_button = QPushButton("Export video")
        self.export_button.setObjectName("Primary")
        self.export_button.setDefault(True)
        self.export_button.clicked.connect(self._try_accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.export_button)
        root.addLayout(buttons)

        self.size_combo.currentIndexChanged.connect(self._update_summary)
        self.fps_combo.currentIndexChanged.connect(self._update_summary)
        self.format_combo.currentIndexChanged.connect(self._on_format)
        self._update_summary()

    def _format(self) -> str:
        return str(self.format_combo.currentData())

    def _on_format(self) -> None:
        is_gif = self._format() == "gif"
        self.quality_combo.setEnabled(not is_gif)
        self.encoder_combo.setEnabled(not is_gif)
        if is_gif:
            self.hint.setText(
                "GIF is silent, ignores the encoder, and uses a generated "
                "256-colour palette. Great for short loops and stickers."
            )
        elif self._encoder_pref == "cpu":
            self.hint.setText(
                "CPU mode selected — export uses software encoding (libx264)."
            )
        else:
            self.hint.setText(gpu_status_text())
        path = Path(self.path_edit.text().strip())
        if path.suffix.lower() in (".mp4", ".gif"):
            self.path_edit.setText(str(path.with_suffix(".gif" if is_gif else ".mp4")))
        self._update_summary()

    def _settings(self) -> tuple[int, int, float, int]:
        width, height = self.size_combo.currentData()
        fps = float(self.fps_combo.currentData())
        crf = int(self.quality_combo.currentData())
        return int(width), int(height), fps, crf

    def _update_summary(self) -> None:
        width, height, fps, _ = self._settings()
        frames = max(1, int(round(self.project.duration * fps)))
        if self._format() == "gif":
            detail = "animated GIF · silent · loops forever"
        else:
            detail = "H.264 MP4 with AAC audio"
        self.summary.setText(
            f"{width} × {height} · {fps:g} fps · {frames} frames · {detail}"
        )

    def _browse(self) -> None:
        current = self.path_edit.text().strip() or str(EXPORTS_DIR)
        if self._format() == "gif":
            pattern = "GIF image (*.gif)"
        else:
            pattern = "MP4 video (*.mp4)"
        path, _ = QFileDialog.getSaveFileName(self, "Export video", current, pattern)
        if path:
            suffix = ".gif" if self._format() == "gif" else ".mp4"
            if Path(path).suffix.lower() not in (".mp4", ".gif"):
                path += suffix
            self.path_edit.setText(path)

    def _try_accept(self) -> None:
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "Export video", "Choose where the video should be saved.")
            return
        suffix = ".gif" if self._format() == "gif" else ".mp4"
        target = Path(path)
        if target.suffix.lower() not in (".mp4", ".gif"):
            target = target.with_name(target.name + suffix)
            self.path_edit.setText(str(target))
        elif target.suffix.lower() != suffix:
            target = target.with_suffix(suffix)
            self.path_edit.setText(str(target))
        if target.exists():
            answer = QMessageBox.question(
                self,
                "Replace existing file?",
                f"{target.name} already exists.\n\nDo you want to replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Export video", f"Could not create the folder:\n{exc}")
            return
        self._output_path = target
        self.accept()

    def result_settings(self) -> tuple[Path, int, int, float, int, str, str]:
        width, height, fps, crf = self._settings()
        encoder = str(self.encoder_combo.currentData())
        return self._output_path, width, height, fps, crf, encoder, self._format()