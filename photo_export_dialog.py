"""Save-image dialog for the photo editor."""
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
from ..utils import safe_filename


FORMATS = [
    ("PNG — lossless", "png"),
    ("JPEG — smaller file", "jpeg"),
]

QUALITIES = [
    ("High — best quality", 95),
    ("Balanced — recommended", 88),
    ("Small file — fast upload", 80),
]

LONG_EDGES = [
    ("2160 px long edge", 2160),
    ("1440 px long edge", 1440),
    ("1080 px long edge", 1080),
    ("720 px long edge", 720),
]


class PhotoExportDialog(QDialog):
    def __init__(
        self,
        name: str,
        width: int,
        height: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        self.setWindowTitle("Save image")
        self.setModal(True)
        self.setMinimumWidth(540)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(16)

        title = QLabel("Save image")
        title.setStyleSheet("font-size: 20px; font-weight: 800; color: #f4f4fb;")
        root.addWidget(title)

        subtitle = QLabel(f"{self._width} × {self._height} px · edits baked at full resolution")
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
        self.path_edit = QLineEdit(
            str(EXPORTS_DIR / f"{safe_filename(name)}_edited.png")
        )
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

        self.quality_combo = QComboBox()
        for label, quality in QUALITIES:
            self.quality_combo.addItem(label, quality)
        self.quality_combo.setCurrentIndex(1)
        self.quality_combo.setEnabled(False)
        form.addRow("Quality", self.quality_combo)

        self.size_combo = QComboBox()
        self.size_combo.addItem(
            f"Original — {self._width} × {self._height}", None
        )
        longest = max(self._width, self._height)
        for label, edge in LONG_EDGES:
            if edge < longest:
                self.size_combo.addItem(label, edge)
        form.addRow("Size", self.size_combo)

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
        self.save_button = QPushButton("Save image")
        self.save_button.setObjectName("Primary")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._try_accept)
        buttons.addWidget(cancel)
        buttons.addWidget(self.save_button)
        root.addLayout(buttons)

        self.format_combo.currentIndexChanged.connect(self._on_format)
        self.size_combo.currentIndexChanged.connect(self._update_summary)
        self._update_summary()

    # -- helpers -----------------------------------------------------------
    def _format(self) -> str:
        return str(self.format_combo.currentData())

    def _target_size(self) -> tuple[int, int, int | None]:
        edge = self.size_combo.currentData()
        if not edge:
            return self._width, self._height, None
        scale = float(edge) / float(max(self._width, self._height))
        return (
            max(1, int(round(self._width * scale))),
            max(1, int(round(self._height * scale))),
            int(edge),
        )

    def _update_summary(self) -> None:
        width, height, _ = self._target_size()
        if self._format() == "jpeg":
            quality = int(self.quality_combo.currentData())
            extra = f"JPEG · quality {quality}"
        else:
            extra = "PNG · lossless"
        self.summary.setText(f"{width} × {height} px · {extra}")

    def _on_format(self) -> None:
        is_jpeg = self._format() == "jpeg"
        self.quality_combo.setEnabled(is_jpeg)
        path = Path(self.path_edit.text().strip())
        if path.suffix.lower() in (".png", ".jpg", ".jpeg"):
            suffix = ".jpg" if is_jpeg else ".png"
            self.path_edit.setText(str(path.with_suffix(suffix)))
        self._update_summary()

    def _browse(self) -> None:
        current = self.path_edit.text().strip() or str(EXPORTS_DIR)
        suffix = ".jpg" if self._format() == "jpeg" else ".png"
        pattern = "JPEG image (*.jpg *.jpeg)" if suffix == ".jpg" else "PNG image (*.png)"
        path, _ = QFileDialog.getSaveFileName(self, "Save image", current, pattern)
        if path:
            target = Path(path)
            if target.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                path += suffix
            self.path_edit.setText(path)

    def _try_accept(self) -> None:
        path = self.path_edit.text().strip()
        if not path:
            QMessageBox.warning(self, "Save image", "Choose where the image should be saved.")
            return
        target = Path(path)
        suffix = ".jpg" if self._format() == "jpeg" else ".png"
        if target.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            target = target.with_name(target.name + suffix)
        elif (suffix == ".jpg" and target.suffix.lower() == ".png") or (
            suffix == ".png" and target.suffix.lower() in (".jpg", ".jpeg")
        ):
            target = target.with_suffix(suffix)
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
            QMessageBox.warning(self, "Save image", f"Could not create the folder:\n{exc}")
            return
        self._output_path = target
        self.accept()

    def result_settings(self) -> tuple[Path, str, int, int | None]:
        _, _, edge = self._target_size()
        return (
            self._output_path,
            self._format(),
            int(self.quality_combo.currentData()),
            edge,
        )