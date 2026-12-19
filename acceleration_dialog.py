"""CPU/GPU chooser shown once at application startup."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import gpu
from ..config import APP_NAME, CPU_GPU_DOCS_URL
from .icons import brand_mark

_ACCEL_QSS = """
QPushButton#AccelOption {
    background: #1a1a24;
    border: 1px solid #2b2b3a;
    border-radius: 10px;
    color: #e9e9f2;
    font-size: 12px;
    text-align: left;
    padding: 10px 16px;
}
QPushButton#AccelOption:hover {
    background: #20202c;
    border-color: #8b74ff;
}
QPushButton#AccelGpu {
    background: #251f49;
    border: 1px solid #5b45c9;
    border-radius: 10px;
    color: #e9e9f2;
    font-size: 12px;
    text-align: left;
    padding: 10px 16px;
}
QPushButton#AccelGpu:hover {
    background: #2d2558;
    border-color: #9d8cff;
}
QProgressBar#AccelProgress {
    background: #22222e;
    border: none;
    border-radius: 3px;
    max-height: 6px;
}
QProgressBar#AccelProgress::chunk {
    background: #8b74ff;
    border-radius: 3px;
}
"""


class AccelerationDialog(QDialog):
    """Shows a setup screen, then asks the user to pick CPU or GPU."""

    choiceMade = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.choice: str | None = None
        self.setWindowTitle(f"{APP_NAME} — CPU or GPU")
        self.setModal(True)
        self.setFixedSize(520, 442)
        self.setStyleSheet(_ACCEL_QSS)

        self._pages = QStackedWidget()
        self._pages.addWidget(self._build_loading_page())
        self._pages.addWidget(self._build_choice_page())

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.addWidget(self._pages)

        self._pages.setCurrentIndex(0)

    def _build_loading_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addStretch(1)

        mark = brand_mark(56)
        layout.addWidget(mark, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addSpacing(18)

        title = QLabel("Preparing the editor…")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet("font-size: 19px; font-weight: 800; color: #f4f4fb;")
        layout.addWidget(title)
        layout.addSpacing(8)

        subtitle = QLabel(
            "Checking your hardware and loading everything needed.\n"
            "This only takes a moment."
        )
        subtitle.setObjectName("Muted")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)
        layout.addSpacing(22)

        progress = QProgressBar()
        progress.setObjectName("AccelProgress")
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        progress.setFixedHeight(6)
        progress.setFixedWidth(300)
        layout.addWidget(progress, 0, Qt.AlignmentFlag.AlignHCenter)

        layout.addStretch(1)
        return page

    def _build_choice_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        title = QLabel("Use CPU or GPU?")
        title.setStyleSheet("font-size: 20px; font-weight: 800; color: #f4f4fb;")
        layout.addWidget(title)
        layout.addSpacing(4)

        subtitle = QLabel("Choose how this session should process your photos and videos.")
        subtitle.setObjectName("Muted")
        layout.addWidget(subtitle)
        layout.addSpacing(18)

        self.cpu_button = QPushButton(
            "Use CPU\nCompatible with every device — no setup; slower for long or 4K edits"
        )
        self.cpu_button.setObjectName("AccelOption")
        self.cpu_button.setMinimumHeight(64)
        self.cpu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cpu_button.clicked.connect(lambda: self._pick("cpu"))
        layout.addWidget(self.cpu_button)
        layout.addSpacing(10)

        self.gpu_button = QPushButton(
            "Use GPU\nMuch faster — needs a compatible graphics card and current driver"
        )
        self.gpu_button.setObjectName("AccelGpu")
        self.gpu_button.setMinimumHeight(64)
        self.gpu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gpu_button.clicked.connect(lambda: self._pick("gpu"))
        layout.addWidget(self.gpu_button)

        self.gpu_note = QLabel()
        self.gpu_note.setObjectName("Muted")
        self.gpu_note.setWordWrap(True)
        self.gpu_note.setStyleSheet("font-size: 10px; color: #8d8da2;")
        self.gpu_note.hide()
        layout.addWidget(self.gpu_note)
        layout.addStretch(1)

        docs = QLabel(
            "If you're unsure which one to use, you can view the CPU/GPU documentation at "
            f"<a style='color:#9d8cff' href='{CPU_GPU_DOCS_URL}'>{CPU_GPU_DOCS_URL}</a>"
        )
        docs.setObjectName("Muted")
        docs.setWordWrap(True)
        docs.setOpenExternalLinks(True)
        docs.setTextFormat(Qt.TextFormat.RichText)
        docs.setAlignment(Qt.AlignmentFlag.AlignCenter)
        docs.setStyleSheet("font-size: 10px; color: #7d7d92;")
        layout.addWidget(docs)
        return page

    def begin_loading(self) -> None:
        self._pages.setCurrentIndex(0)

    def show_choice(self) -> None:
        listed = gpu.listed_encoders()
        hardware = [label for name, label in gpu.ENCODERS if name in listed]
        if not hardware:
            self.gpu_note.setText(
                "No hardware encoder was detected on this PC — GPU mode will "
                "fall back to the CPU automatically."
            )
            self.gpu_note.show()
        self._pages.setCurrentIndex(1)
        self.cpu_button.setFocus()

    def _pick(self, mode: str) -> None:
        self.choice = mode
        self.choiceMade.emit(mode)
        self.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._pages.currentIndex() == 1:
            if event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                target = (
                    self.gpu_button
                    if self.cpu_button.hasFocus()
                    else self.cpu_button
                )
                target.setFocus()
                return
        super().keyPressEvent(event)