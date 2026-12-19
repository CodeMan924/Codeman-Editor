"""Preview monitor with CapCut-style transport controls."""
from __future__ import annotations

from PIL import Image
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..utils import fmt_clock
from .icons import make_icon
from .qt_utils import pil_to_pixmap


class PreviewCanvas(QWidget):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = None
        self._empty = True
        self.setMinimumSize(320, 180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to play or pause")

    def set_frame(self, image: Image.Image) -> None:
        try:
            self._pixmap = pil_to_pixmap(image)
        except Exception:
            return
        self.update()

    def set_empty_state(self, empty: bool) -> None:
        if self._empty != empty:
            self._empty = empty
            self.update()

    def clear(self) -> None:
        self._pixmap = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#050508"))

        if self._pixmap is not None:
            scaled = self._pixmap.scaled(
                self.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                (self.width() - scaled.width()) // 2,
                (self.height() - scaled.height()) // 2,
                scaled,
            )

        if self._empty:
            hint_font = QFont("Segoe UI", 11)
            painter.setFont(hint_font)
            painter.setPen(QColor("#6f6f85"))
            painter.drawText(
                self.rect().adjusted(0, 12, 0, 0),
                Qt.AlignmentFlag.AlignCenter,
                "Your preview appears here\nImport media to begin",
            )

        painter.end()


class PreviewPanel(QWidget):
    playPause = Signal()
    jumpStart = Signal()
    jumpEnd = Signal()
    stepBack = Signal()
    stepForward = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._play_icon = make_icon("play", "#16161d")
        self._pause_icon = make_icon("pause", "#16161d")

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.canvas = PreviewCanvas()
        self.canvas.clicked.connect(self.playPause.emit)
        root.addWidget(self.canvas, 1)

        controls = QHBoxLayout()
        controls.setContentsMargins(4, 0, 4, 0)
        controls.setSpacing(6)

        self.current_label = QLabel("00:00.00")
        self.current_label.setObjectName("Timecode")
        self.total_label = QLabel("/ 00:00.00")
        self.total_label.setObjectName("TimecodeDim")
        controls.addWidget(self.current_label)
        controls.addWidget(self.total_label)
        controls.addStretch(1)

        start_button = self._transport_button("start", "Jump to start (Home)", self.jumpStart.emit)
        back_button = self._transport_button("step_back", "Previous frame (Left)", self.stepBack.emit)

        self.play_button = QToolButton()
        self.play_button.setObjectName("PlayButton")
        self.play_button.setFixedSize(38, 38)
        self.play_button.setIconSize(QSize(18, 18))
        self.play_button.setIcon(self._play_icon)
        self.play_button.setToolTip("Play (Space)")
        self.play_button.clicked.connect(self.playPause.emit)

        forward_button = self._transport_button("step_forward", "Next frame (Right)", self.stepForward.emit)
        end_button = self._transport_button("end", "Jump to end (End)", self.jumpEnd.emit)

        for widget in (start_button, back_button, self.play_button, forward_button, end_button):
            controls.addWidget(widget)
        controls.addStretch(1)

        self.info_label = QLabel("1920 × 1080 · 30 fps")
        self.info_label.setObjectName("Muted")
        controls.addWidget(self.info_label)
        root.addLayout(controls)

    def _transport_button(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#d6d6e4"))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(30, 30)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def set_playing(self, playing: bool) -> None:
        self.play_button.setIcon(self._pause_icon if playing else self._play_icon)
        self.play_button.setToolTip("Pause (Space)" if playing else "Play (Space)")

    def set_time(self, current: float, total: float) -> None:
        self.current_label.setText(fmt_clock(current))
        self.total_label.setText(f"/ {fmt_clock(total)}")

    def set_project_info(self, width: int, height: int, fps: float) -> None:
        self.info_label.setText(f"{width} × {height} · {fps:g} fps")

    def set_empty_state(self, empty: bool) -> None:
        self.canvas.set_empty_state(empty)

    def set_frame(self, image: Image.Image) -> None:
        self.canvas.set_frame(image)

    def clear(self) -> None:
        self.canvas.clear()