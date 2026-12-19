"""Vector icons painted at runtime so the editor has no external assets."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
)
from PySide6.QtWidgets import QLabel


def _new_painter(size: int) -> tuple[QPixmap, QPainter]:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    return pixmap, painter


def _stroke(painter: QPainter, color: str, size: int, width: float = 0.085) -> None:
    pen = QPen(QColor(color))
    pen.setWidthF(size * width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _fill(painter: QPainter, color: str) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))


def _triangle(painter: QPainter, points: list[tuple[float, float]], size: int) -> None:
    painter.drawPolygon(QPolygonF([QPointF(x * size, y * size) for x, y in points]))


def _draw_undo(painter: QPainter, size: int, color: str) -> None:
    _stroke(painter, color, size, 0.09)
    path = QPainterPath()
    path.moveTo(size * 0.78, size * 0.72)
    path.cubicTo(size * 0.76, size * 0.40, size * 0.40, size * 0.30, size * 0.26, size * 0.52)
    painter.drawPath(path)
    painter.drawLine(
        QPointF(size * 0.26, size * 0.52), QPointF(size * 0.43, size * 0.47)
    )
    painter.drawLine(
        QPointF(size * 0.26, size * 0.52), QPointF(size * 0.34, size * 0.64)
    )


def make_pixmap(name: str, color: str = "#E9E9F2", size: int = 48) -> QPixmap:
    pixmap, painter = _new_painter(size)
    s = float(size)

    if name == "play":
        _fill(painter, color)
        _triangle(painter, [(0.35, 0.20), (0.80, 0.50), (0.35, 0.80)], size)
    elif name == "pause":
        _fill(painter, color)
        painter.drawRoundedRect(QRectF(s * 0.28, s * 0.20, s * 0.16, s * 0.60), s * 0.035, s * 0.035)
        painter.drawRoundedRect(QRectF(s * 0.56, s * 0.20, s * 0.16, s * 0.60), s * 0.035, s * 0.035)
    elif name == "start":
        _fill(painter, color)
        painter.drawRect(QRectF(s * 0.20, s * 0.22, s * 0.10, s * 0.56))
        _triangle(painter, [(0.80, 0.22), (0.80, 0.78), (0.38, 0.50)], size)
    elif name == "end":
        _fill(painter, color)
        painter.drawRect(QRectF(s * 0.70, s * 0.22, s * 0.10, s * 0.56))
        _triangle(painter, [(0.20, 0.22), (0.20, 0.78), (0.62, 0.50)], size)
    elif name == "step_back":
        _stroke(painter, color, size, 0.1)
        painter.drawPolyline(
            [QPointF(s * 0.62, s * 0.24), QPointF(s * 0.36, s * 0.50), QPointF(s * 0.62, s * 0.76)]
        )
        painter.drawLine(QPointF(s * 0.74, s * 0.30), QPointF(s * 0.74, s * 0.70))
    elif name == "step_forward":
        _stroke(painter, color, size, 0.1)
        painter.drawPolyline(
            [QPointF(s * 0.38, s * 0.24), QPointF(s * 0.64, s * 0.50), QPointF(s * 0.38, s * 0.76)]
        )
        painter.drawLine(QPointF(s * 0.26, s * 0.30), QPointF(s * 0.26, s * 0.70))
    elif name == "plus":
        _stroke(painter, color, size, 0.1)
        painter.drawLine(QPointF(s * 0.5, s * 0.22), QPointF(s * 0.5, s * 0.78))
        painter.drawLine(QPointF(s * 0.22, s * 0.5), QPointF(s * 0.78, s * 0.5))
    elif name == "import":
        _stroke(painter, color, size, 0.08)
        painter.drawLine(QPointF(s * 0.5, s * 0.16), QPointF(s * 0.5, s * 0.55))
        painter.drawLine(QPointF(s * 0.36, s * 0.40), QPointF(s * 0.5, s * 0.55))
        painter.drawLine(QPointF(s * 0.64, s * 0.40), QPointF(s * 0.5, s * 0.55))
        painter.drawPolyline(
            [QPointF(s * 0.24, s * 0.62), QPointF(s * 0.24, s * 0.82),
             QPointF(s * 0.76, s * 0.82), QPointF(s * 0.76, s * 0.62)]
        )
    elif name == "export":
        _stroke(painter, color, size, 0.08)
        painter.drawLine(QPointF(s * 0.5, s * 0.70), QPointF(s * 0.5, s * 0.22))
        painter.drawLine(QPointF(s * 0.36, s * 0.36), QPointF(s * 0.5, s * 0.22))
        painter.drawLine(QPointF(s * 0.64, s * 0.36), QPointF(s * 0.5, s * 0.22))
        painter.drawPolyline(
            [QPointF(s * 0.24, s * 0.72), QPointF(s * 0.24, s * 0.86),
             QPointF(s * 0.76, s * 0.86), QPointF(s * 0.76, s * 0.72)]
        )
    elif name == "text":
        _fill(painter, color)
        font = QFont("Segoe UI", int(size * 0.54), QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, s, s * 0.98), Qt.AlignmentFlag.AlignCenter, "T")
    elif name == "copy":
        _stroke(painter, color, size, 0.075)
        painter.drawRoundedRect(QRectF(s * 0.16, s * 0.32, s * 0.44, s * 0.52), s * 0.06, s * 0.06)
        painter.drawRoundedRect(QRectF(s * 0.40, s * 0.16, s * 0.44, s * 0.52), s * 0.06, s * 0.06)
    elif name == "split":
        _fill(painter, color)
        painter.drawRoundedRect(QRectF(s * 0.13, s * 0.30, s * 0.30, s * 0.40), s * 0.05, s * 0.05)
        painter.drawRoundedRect(QRectF(s * 0.57, s * 0.30, s * 0.30, s * 0.40), s * 0.05, s * 0.05)
        painter.setPen(QPen(QColor(color), s * 0.045, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(s * 0.5, s * 0.18), QPointF(s * 0.5, s * 0.82))
    elif name == "delete":
        _stroke(painter, color, size, 0.075)
        painter.drawLine(QPointF(s * 0.24, s * 0.30), QPointF(s * 0.76, s * 0.30))
        painter.drawLine(QPointF(s * 0.40, s * 0.20), QPointF(s * 0.60, s * 0.20))
        painter.drawRoundedRect(QRectF(s * 0.31, s * 0.34, s * 0.38, s * 0.46), s * 0.07, s * 0.07)
        painter.drawLine(QPointF(s * 0.44, s * 0.46), QPointF(s * 0.44, s * 0.68))
        painter.drawLine(QPointF(s * 0.56, s * 0.46), QPointF(s * 0.56, s * 0.68))
    elif name == "undo":
        _draw_undo(painter, size, color)
    elif name == "redo":
        painter.save()
        painter.translate(s, 0)
        painter.scale(-1, 1)
        _draw_undo(painter, size, color)
        painter.restore()
    elif name == "video_track":
        _stroke(painter, color, size, 0.07)
        painter.drawRoundedRect(QRectF(s * 0.14, s * 0.24, s * 0.72, s * 0.52), s * 0.05, s * 0.05)
        _fill(painter, color)
        _triangle(painter, [(0.42, 0.38), (0.64, 0.50), (0.42, 0.62)], size)
    elif name == "audio_track":
        _stroke(painter, color, size, 0.09)
        painter.drawLine(QPointF(s * 0.32, s * 0.40), QPointF(s * 0.32, s * 0.60))
        painter.drawLine(QPointF(s * 0.50, s * 0.26), QPointF(s * 0.50, s * 0.74))
        painter.drawLine(QPointF(s * 0.68, s * 0.34), QPointF(s * 0.68, s * 0.66))
    elif name == "fit":
        _stroke(painter, color, size, 0.07)
        for x1, y1, x2, y2, x3, y3 in (
            (0.18, 0.36, 0.18, 0.18, 0.36, 0.18),
            (0.64, 0.18, 0.82, 0.18, 0.82, 0.36),
            (0.82, 0.64, 0.82, 0.82, 0.64, 0.82),
            (0.36, 0.82, 0.18, 0.82, 0.18, 0.64),
        ):
            painter.drawPolyline(
                [QPointF(x1 * s, y1 * s), QPointF(x2 * s, y2 * s), QPointF(x3 * s, y3 * s)]
            )
    elif name in ("rotate_left", "rotate_right"):
        _stroke(painter, color, size, 0.085)
        rect = QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56)
        if name == "rotate_left":
            painter.drawArc(rect, 40 * 16, 250 * 16)
        else:
            painter.drawArc(rect, 150 * 16, 250 * 16)
        _fill(painter, color)
        if name == "rotate_left":
            _triangle(painter, [(0.16, 0.40), (0.44, 0.46), (0.26, 0.66)], size)
        else:
            _triangle(painter, [(0.84, 0.40), (0.56, 0.46), (0.74, 0.66)], size)
    elif name == "flip_h":
        _stroke(painter, color, size, 0.07)
        painter.drawLine(QPointF(s * 0.5, s * 0.18), QPointF(s * 0.5, s * 0.82))
        _fill(painter, color)
        _triangle(painter, [(0.16, 0.50), (0.38, 0.32), (0.38, 0.68)], size)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        _stroke(painter, color, size, 0.05)
        painter.drawPolygon(
            QPolygonF(
                [QPointF(s * 0.62, 0.32 * s), QPointF(s * 0.84, 0.34 * s),
                 QPointF(s * 0.84, 0.66 * s), QPointF(s * 0.62, 0.68 * s)]
            )
        )
    elif name == "flip_v":
        _stroke(painter, color, size, 0.07)
        painter.drawLine(QPointF(s * 0.18, s * 0.5), QPointF(s * 0.82, s * 0.5))
        _fill(painter, color)
        _triangle(painter, [(0.50, 0.16), (0.32, 0.38), (0.68, 0.38)], size)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        _stroke(painter, color, size, 0.05)
        painter.drawPolygon(
            QPolygonF(
                [QPointF(s * 0.32, 0.62 * s), QPointF(s * 0.34, 0.84 * s),
                 QPointF(s * 0.66, 0.84 * s), QPointF(s * 0.68, 0.62 * s)]
            )
        )
    else:
        _fill(painter, color)
        painter.drawEllipse(QRectF(s * 0.35, s * 0.35, s * 0.30, s * 0.30))

    painter.end()
    return pixmap


def make_icon(name: str, color: str = "#E9E9F2") -> QIcon:
    return QIcon(make_pixmap(name, color, 64))


def app_pixmap(size: int = 64) -> QPixmap:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0.0, QColor("#8b74ff"))
    gradient.setColorAt(1.0, QColor("#5540d8"))
    painter.setBrush(gradient)
    painter.setPen(Qt.PenStyle.NoPen)
    radius = size / 4.0
    painter.drawRoundedRect(0, 0, size, size, radius, radius)
    painter.setPen(QColor("#ffffff"))
    font = QFont("Segoe UI")
    font.setPointSizeF(30.0 * size / 64.0)
    font.setWeight(QFont.Weight.Black)
    painter.setFont(font)
    painter.drawText(QRect(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "C")
    painter.end()
    return pixmap


def app_icon() -> QIcon:
    return QIcon(app_pixmap(64))


def brand_mark(size: int = 32) -> QLabel:
    """The in-app logo, painted identically to the window/taskbar icon."""
    ratio = 1.0
    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        ratio = max(1.0, float(screen.devicePixelRatio()))
    pixmap = app_pixmap(int(round(size * ratio)))
    pixmap.setDevicePixelRatio(ratio)
    label = QLabel()
    label.setFixedSize(size, size)
    label.setPixmap(pixmap)
    label.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    return label