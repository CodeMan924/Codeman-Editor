"""Startup chooser: pick the photo editor or the video editor."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME, TAGLINE
from .icons import app_icon, brand_mark


def _paint_photo_art(painter: QPainter, area: QRectF, accent: str) -> None:
    painter.save()
    sky = QLinearGradient(area.topLeft(), area.bottomLeft())
    sky.setColorAt(0.0, QColor("#ff9e71"))
    sky.setColorAt(0.55, QColor("#cf7f93"))
    sky.setColorAt(1.0, QColor("#5d8fb3"))
    path = QPainterPath()
    path.addRoundedRect(area, 9, 9)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(sky)
    painter.drawPath(path)
    painter.setClipPath(path)

    painter.setBrush(QColor("#ffe193"))
    painter.drawEllipse(
        QPointF(area.left() + area.width() * 0.68, area.top() + area.height() * 0.34),
        area.height() * 0.13,
        area.height() * 0.13,
    )
    painter.setBrush(QColor("#3b4f74"))
    ridge = QPolygonF(
        [
            QPointF(area.left(), area.bottom()),
            QPointF(area.left() + area.width() * 0.30, area.top() + area.height() * 0.42),
            QPointF(area.left() + area.width() * 0.52, area.bottom()),
        ]
    )
    painter.drawPolygon(ridge)
    painter.setBrush(QColor("#273a5c"))
    ridge2 = QPolygonF(
        [
            QPointF(area.left() + area.width() * 0.28, area.bottom()),
            QPointF(area.left() + area.width() * 0.58, area.top() + area.height() * 0.50),
            QPointF(area.left() + area.width() * 0.86, area.bottom()),
        ]
    )
    painter.drawPolygon(ridge2)

    painter.setClipping(False)
    painter.setPen(QPen(QColor(255, 255, 255, 40), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)

    badge = QRectF(
        area.right() - 88,
        area.bottom() - 30,
        70,
        20,
    )
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(12, 12, 18, 200))
    painter.drawRoundedRect(badge, 9, 9)
    painter.setPen(QColor(accent))
    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "PHOTO")
    painter.restore()


def _paint_video_art(painter: QPainter, area: QRectF, accent: str) -> None:
    painter.save()
    path = QPainterPath()
    path.addRoundedRect(area, 9, 9)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#101018"))
    painter.drawPath(path)
    painter.setClipPath(path)

    screen = QRectF(
        area.left() + 14,
        area.top() + 12,
        area.width() - 28,
        area.height() - 38,
    )
    screen_grad = QLinearGradient(screen.topLeft(), screen.bottomRight())
    screen_grad.setColorAt(0.0, QColor("#23203d"))
    screen_grad.setColorAt(1.0, QColor("#123238"))
    painter.setBrush(screen_grad)
    painter.drawRoundedRect(screen, 7, 7)

    center = screen.center()
    radius = min(screen.width(), screen.height()) * 0.24
    painter.setBrush(QColor(255, 255, 255, 235))
    painter.drawEllipse(center, radius, radius)
    painter.setBrush(QColor("#17171f"))
    triangle = QPolygonF(
        [
            QPointF(center.x() - radius * 0.28, center.y() - radius * 0.42),
            QPointF(center.x() - radius * 0.28, center.y() + radius * 0.42),
            QPointF(center.x() + radius * 0.46, center.y()),
        ]
    )
    painter.drawPolygon(triangle)

    bar_y = area.bottom() - 18
    bar_h = 6.0
    painter.setBrush(QColor(accent))
    painter.drawRoundedRect(
        QRectF(area.left() + 14, bar_y, area.width() * 0.38, bar_h), 3, 3
    )
    painter.setBrush(QColor("#12d6c4"))
    painter.drawRoundedRect(
        QRectF(area.left() + 18 + area.width() * 0.40, bar_y, area.width() * 0.24, bar_h),
        3,
        3,
    )
    painter.setBrush(QColor("#33334a"))
    painter.drawRoundedRect(
        QRectF(area.left() + 18 + area.width() * 0.66, bar_y, area.width() * 0.20, bar_h),
        3,
        3,
    )

    painter.setClipping(False)
    painter.setPen(QPen(QColor(255, 255, 255, 34), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)

    badge = QRectF(area.right() - 88, area.top() + 10, 70, 20)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(12, 12, 18, 200))
    painter.drawRoundedRect(badge, 9, 9)
    painter.setPen(QColor("#c8bdff"))
    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "VIDEO")
    painter.restore()


def _paint_music_art(painter: QPainter, area: QRectF, accent: str) -> None:
    painter.save()
    path = QPainterPath()
    path.addRoundedRect(area, 9, 9)
    backdrop = QLinearGradient(area.topLeft(), area.bottomRight())
    backdrop.setColorAt(0.0, QColor("#221d33"))
    backdrop.setColorAt(1.0, QColor("#33260f"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(backdrop)
    painter.drawPath(path)
    painter.setClipPath(path)

    columns, rows = 7, 3
    left = area.left() + 16
    top = area.top() + 18
    cell_w = (area.width() - 32) / columns
    cell_h = 15.0
    lit = {
        (0, 2), (1, 0), (1, 2), (2, 1), (3, 2),
        (4, 0), (5, 1), (5, 2), (6, 1),
    }
    for column in range(columns):
        for row in range(rows):
            center = QPointF(
                left + column * cell_w + cell_w / 2,
                top + row * cell_h + cell_h / 2,
            )
            if (column, row) in lit:
                painter.setBrush(QColor(accent))
                radius = 3.4
            else:
                painter.setBrush(QColor(255, 255, 255, 46))
                radius = 2.2
            painter.drawEllipse(center, radius, radius)

    keys_top = area.bottom() - 36
    keys_left = area.left() + 16
    keys_width = area.width() - 32
    white_w = keys_width / 10
    for index in range(10):
        painter.setBrush(QColor("#f2f0ea"))
        painter.drawRoundedRect(
            QRectF(keys_left + index * white_w + 1, keys_top, white_w - 2, 22), 2.5, 2.5
        )
    black_w = white_w * 0.62
    for index in (0, 1, 3, 4, 5, 7, 8):
        x = keys_left + (index + 1) * white_w - black_w / 2
        painter.setBrush(QColor("#15131c"))
        painter.drawRoundedRect(QRectF(x, keys_top, black_w, 13), 2, 2)

    painter.setClipping(False)
    painter.setPen(QPen(QColor(255, 255, 255, 34), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)

    badge = QRectF(area.right() - 88, area.top() + 10, 70, 20)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(12, 12, 18, 200))
    painter.drawRoundedRect(badge, 9, 9)
    painter.setPen(QColor(accent))
    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "MUSIC")
    painter.restore()


def _cubic_point(
    p0: QPointF, c1: QPointF, c2: QPointF, p1: QPointF, t: float
) -> QPointF:
    u = 1.0 - t
    return QPointF(
        u * u * u * p0.x()
        + 3 * u * u * t * c1.x()
        + 3 * u * t * t * c2.x()
        + t * t * t * p1.x(),
        u * u * u * p0.y()
        + 3 * u * u * t * c1.y()
        + 3 * u * t * t * c2.y()
        + t * t * t * p1.y(),
    )


def _paint_authors_art(painter: QPainter, area: QRectF, accent: str) -> None:
    painter.save()
    path = QPainterPath()
    path.addRoundedRect(area, 9, 9)
    backdrop = QLinearGradient(area.topLeft(), area.bottomRight())
    backdrop.setColorAt(0.0, QColor("#1b1524"))
    backdrop.setColorAt(1.0, QColor("#361120"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(backdrop)
    painter.drawPath(path)
    painter.setClipPath(path)

    painter.setPen(QPen(QColor(255, 255, 255, 12), 1))
    for index in range(1, 5):
        x = area.left() + area.width() * index / 5
        painter.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
    for index in range(1, 3):
        y = area.top() + area.height() * index / 3
        painter.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))

    guide = QColor(255, 255, 255, 46)
    painter.setPen(QPen(guide, 1, Qt.PenStyle.DashLine))
    painter.drawLine(
        QPointF(area.right() - area.width() * 0.3, area.top()),
        QPointF(area.right() - area.width() * 0.3, area.bottom()),
    )

    p0 = QPointF(area.left() + 18, area.bottom() - 24)
    c1 = QPointF(area.left() + area.width() * 0.36, area.bottom() - 8)
    c2 = QPointF(area.right() - area.width() * 0.42, area.top() + 6)
    p1 = QPointF(area.right() - 34, area.top() + 30)

    curve = QPainterPath(p0)
    curve.cubicTo(c1, c2, p1)
    painter.setPen(QPen(QColor(accent), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(curve)

    for step in (0.0, 0.34, 0.68, 1.0):
        point = _cubic_point(p0, c1, c2, p1, step)
        halo = QColor(accent)
        halo.setAlpha(70)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(point, 5.2, 5.2)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(point, 2.3, 2.3)

    card = QRectF(p1.x() - 23, p1.y() - 16, 46, 30)
    card_grad = QLinearGradient(card.topLeft(), card.bottomRight())
    card_grad.setColorAt(0.0, QColor("#8b74ff"))
    card_grad.setColorAt(1.0, QColor(accent))
    painter.setPen(QPen(QColor(255, 255, 255, 70), 1))
    painter.setBrush(card_grad)
    painter.drawRoundedRect(card, 6, 6)
    painter.setPen(QColor("#ffffff"))
    painter.setFont(QFont("Segoe UI", 11, QFont.Weight.Bold))
    painter.drawText(card, Qt.AlignmentFlag.AlignCenter, "Aa")

    painter.setClipping(False)
    painter.setPen(QPen(QColor(255, 255, 255, 34), 1))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)

    badge = QRectF(area.right() - 88, area.top() + 10, 70, 20)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(12, 12, 18, 200))
    painter.drawRoundedRect(badge, 9, 9)
    painter.setPen(QColor(accent))
    painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "MOTION")
    painter.restore()


class ModeCard(QPushButton):
    chosen = Signal(str)

    def __init__(
        self,
        mode: str,
        title: str,
        subtitle: str,
        chip: str,
        accent: str,
        art,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self.title = title
        self.subtitle = subtitle
        self.chip = chip
        self.accent = accent
        self._art = art
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(252, 248)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(f"Open {title}")
        self.clicked.connect(lambda: self.chosen.emit(self.mode))

    def enterEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def focusInEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.update()
        super().focusInEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.update()
        super().focusOutEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1.0, 1.0, -1.0, -1.0)
        active = self._hover or self.hasFocus() or self.isDown()

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#12121a"))
        painter.drawRoundedRect(rect, 16, 16)
        if active:
            tint = QColor(self.accent)
            tint.setAlpha(30)
            painter.setBrush(tint)
            painter.drawRoundedRect(rect, 16, 16)

        border = QColor(self.accent) if active else QColor("#262636")
        if active:
            border.setAlpha(210)
        pen = QPen(border, 1.4 if active else 1.0)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect, 16, 16)

        self._art(
            painter,
            QRectF(rect.left() + 22, rect.top() + 20, rect.width() - 44, 104),
            self.accent,
        )

        painter.setPen(QColor("#f5f5fc"))
        painter.setFont(QFont("Segoe UI", 14, QFont.Weight.Bold))
        painter.drawText(
            QRectF(rect.left() + 24, rect.top() + 140, rect.width() - 48, 24),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            self.title,
        )

        painter.setPen(QColor("#9a9ab2"))
        painter.setFont(QFont("Segoe UI", 9))
        metrics = QFontMetrics(painter.font())
        subtitle = metrics.elidedText(
            self.subtitle, Qt.TextElideMode.ElideRight, int(rect.width() - 48)
        )
        painter.drawText(
            QRectF(rect.left() + 24, rect.top() + 166, rect.width() - 48, 18),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            subtitle,
        )

        chip_rect = QRectF(rect.left() + 24, rect.bottom() - 44, rect.width() - 48, 22)
        chip_color = QColor(self.accent)
        chip_color.setAlpha(28)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(chip_color)
        painter.drawRoundedRect(chip_rect, 11, 11)
        painter.setPen(QColor(self.accent))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.drawText(chip_rect, Qt.AlignmentFlag.AlignCenter, self.chip)

        if self.hasFocus():
            focus = QColor(self.accent)
            focus.setAlpha(150)
            painter.setPen(QPen(focus, 1.0, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect.adjusted(4, 4, -4, -4), 12, 12)
        painter.end()


class LaunchDialog(QDialog):
    """Asks which studio to open. ``mode`` is photo, video, music or authors."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.mode: str | None = None
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())
        self.setModal(True)
        self.setFixedSize(1134, 486)

        root = QVBoxLayout(self)
        root.setContentsMargins(36, 30, 36, 24)
        root.setSpacing(0)

        mark = brand_mark(42)

        title = QLabel(APP_NAME)
        title.setStyleSheet("font-size: 24px; font-weight: 800; color: #f6f6fc;")
        sub = QLabel("What are we making today?")
        sub.setObjectName("Muted")
        sub.setStyleSheet("font-size: 12px; color: #9a9ab2;")

        header_text = QVBoxLayout()
        header_text.setSpacing(2)
        header_text.addWidget(title)
        header_text.addWidget(sub)

        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(mark)
        header.addLayout(header_text)
        header.addStretch(1)
        tagline = QLabel(TAGLINE.upper())
        tagline.setObjectName("BrandSub")
        tagline.setStyleSheet("font-size: 9px; color: #6f6f85; letter-spacing: 2px;")
        header.addWidget(tagline)
        root.addLayout(header)
        root.addSpacing(26)

        cards = QHBoxLayout()
        cards.setSpacing(18)
        photo_card = ModeCard(
            "photo",
            "Photo editor",
            "Filters, crop, text overlays, PNG/JPG",
            "PRESETS · CROP · TEXT · PNG/JPG",
            "#12d6c4",
            _paint_photo_art,
        )
        video_card = ModeCard(
            "video",
            "Video editor",
            "Trim, split, tracks, text, MP4 export",
            "TRIM · SPLIT · TRACKS · MP4",
            "#8b74ff",
            _paint_video_art,
        )
        music_card = ModeCard(
            "music",
            "Music creator",
            "Piano, drums and beats to WAV/MP3",
            "PIANO · DRUMS · BEATS · WAV",
            "#ffc861",
            _paint_music_art,
        )
        authors_card = ModeCard(
            "authors",
            "Editor Authors",
            "Intros & endings, install to videos",
            "POS GRID · ROLES · CMANIM",
            "#ff7a9c",
            _paint_authors_art,
        )
        photo_card.chosen.connect(self._choose)
        video_card.chosen.connect(self._choose)
        music_card.chosen.connect(self._choose)
        authors_card.chosen.connect(self._choose)
        cards.addWidget(photo_card)
        cards.addWidget(video_card)
        cards.addWidget(music_card)
        cards.addWidget(authors_card)
        root.addLayout(cards)
        root.addSpacing(18)

        hint = QLabel(
            "All studios share the same media, projects, exports and animations "
            "folders. You can switch anytime from the ··· menu."
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 10px; color: #6f6f85;")
        root.addWidget(hint)
        root.addStretch(1)

        photo_card.setFocus()
        self._photo_card = photo_card
        self._video_card = video_card
        self._music_card = music_card
        self._authors_card = authors_card
        self._cards = [photo_card, video_card, music_card, authors_card]

    def _choose(self, mode: str) -> None:
        self.mode = mode
        self.accept()

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            current = next(
                (index for index, card in enumerate(self._cards) if card.hasFocus()),
                0,
            )
            step = 1 if event.key() == Qt.Key.Key_Right else -1
            self._cards[(current + step) % len(self._cards)].setFocus()
            return
        super().keyPressEvent(event)