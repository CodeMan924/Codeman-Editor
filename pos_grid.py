"""Reusable Pos-grid editor: columns are time, rows run along the motion axis."""
from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..animations import (
    DIRECTION_LEFT_RIGHT,
    DIRECTION_RIGHT_LEFT,
    Animation,
)


class PosGridWidget(QWidget):
    aboutToChange = Signal()
    changed = Signal()

    PAD = 6
    HEADER = 15
    GUTTER = 34

    def __init__(
        self,
        animation: Animation,
        values: list[int] | None = None,
        cell: int = 20,
        accent: str = "#ff7a9c",
        parent: QWidget | None = None,
        direction: str | None = None,
    ) -> None:
        super().__init__(parent)
        self.animation = animation
        self.direction = direction or animation.direction
        self.cell = max(12, int(cell))
        self.accent = accent
        self._values: list[int] = list(values) if values else []
        self._hover: tuple[int, int] | None = None
        self._painting = False
        self._last_col = -1
        self.playhead: float | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._fit()

    # -- state ------------------------------------------------------------
    def _fit(self) -> None:
        cols = self.animation.cols
        rows = self.animation.rows
        values = list(self._values[:cols])
        while len(values) < cols:
            values.append(-1)
        self._values = [
            value if 0 <= int(value) < rows else -1 for value in values
        ]
        width = self.GUTTER + cols * self.cell + self.PAD
        height = self.HEADER + rows * self.cell + self.PAD
        self.setFixedSize(width, height)
        self.updateGeometry()

    def set_animation(
        self, animation: Animation, values: list[int] | None = None
    ) -> None:
        self.animation = animation
        self.direction = animation.direction
        self._values = list(values) if values else []
        self._hover = None
        self._fit()
        self.update()

    def set_direction(self, direction: str) -> None:
        if direction != self.direction:
            self.direction = direction
            self.update()

    def axis_labels(self) -> tuple[str, str, str]:
        if self.direction == DIRECTION_LEFT_RIGHT:
            return "LEFT", "MID", "RIGHT"
        if self.direction == DIRECTION_RIGHT_LEFT:
            return "RIGHT", "MID", "LEFT"
        return "UP", "MID", "DN"

    def set_values(self, values: list[int] | None) -> None:
        self._values = list(values) if values else []
        self._fit()
        self.update()

    def values(self) -> list[int]:
        return list(self._values)

    def set_playhead(self, progress: float | None) -> None:
        if progress is None:
            if self.playhead is not None:
                self.playhead = None
                self.update()
            return
        progress = max(0.0, min(1.0, float(progress)))
        if self.playhead is None or abs(self.playhead - progress) > 0.003:
            self.playhead = progress
            self.update()

    def clear(self) -> None:
        if any(value >= 0 for value in self._values):
            self.aboutToChange.emit()
            self._values = [-1] * self.animation.cols
            self.update()
            self.changed.emit()

    def reverse(self) -> None:
        self.aboutToChange.emit()
        self._values = list(reversed(self._values))
        self.update()
        self.changed.emit()

    def mirror(self) -> None:
        rows = self.animation.rows
        self.aboutToChange.emit()
        self._values = [
            -1 if value < 0 else rows - 1 - value for value in self._values
        ]
        self.update()
        self.changed.emit()

    def randomize(self) -> None:
        rows = self.animation.rows
        values = [-1] * self.animation.cols
        columns = sorted(random.sample(range(max(2, self.animation.cols)), 5))
        for column in columns:
            values[column] = random.randrange(rows)
        for column in range(self.animation.cols - 3, self.animation.cols):
            values[column] = (rows - 1) // 2
        self.aboutToChange.emit()
        self._values = values
        self.update()
        self.changed.emit()

    # -- geometry ---------------------------------------------------------
    def _grid_left(self) -> float:
        return float(self.GUTTER)

    def _grid_top(self) -> float:
        return float(self.HEADER)

    def _cell_rect(self, column: int, row: int) -> QRectF:
        return QRectF(
            self.GUTTER + column * self.cell + 2,
            self.HEADER + row * self.cell + 2,
            self.cell - 4,
            self.cell - 4,
        )

    def _point(self, column: float, value: float) -> QPointF:
        center = (self.animation.rows - 1) / 2.0
        x = self.GUTTER + (column + 0.5) * self.cell
        y = self.HEADER + (center + 0.5) * self.cell - value * center * self.cell
        return QPointF(x, y)

    def _hit(self, pos: QPointF) -> tuple[int, int] | None:
        x, y = pos.x(), pos.y()
        if x < self.GUTTER or y < self.HEADER:
            return None
        column = int((x - self.GUTTER) // self.cell)
        row = int((y - self.HEADER) // self.cell)
        if 0 <= column < self.animation.cols and 0 <= row < self.animation.rows:
            return column, row
        return None

    # -- painting ---------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#0e0e15"))
        painter.drawRoundedRect(outer, 8, 8)

        cols = self.animation.cols
        rows = self.animation.rows
        left = self.GUTTER
        top = self.HEADER
        grid_w = cols * self.cell
        grid_h = rows * self.cell
        center = (rows - 1) / 2.0

        band = QColor(255, 255, 255, 6)
        for column in range(cols):
            if column % 2 == 0:
                painter.fillRect(
                    QRectF(left + column * self.cell, top, self.cell, grid_h), band
                )
        painter.setPen(QPen(QColor(255, 255, 255, 12), 1))
        for column in range(cols + 1):
            x = left + column * self.cell
            painter.drawLine(QPointF(x, top), QPointF(x, top + grid_h))
        for row in range(rows + 1):
            y = top + row * self.cell
            painter.drawLine(QPointF(left, y), QPointF(left + grid_w, y))

        painter.setPen(QPen(QColor(255, 255, 255, 44), 1, Qt.PenStyle.DashLine))
        center_y = top + (center + 0.5) * self.cell
        painter.drawLine(QPointF(left, center_y), QPointF(left + grid_w, center_y))

        painter.setFont(QFont("Segoe UI", 6))
        painter.setPen(QColor("#66667c"))
        top_label, mid_label, bottom_label = self.axis_labels()
        painter.drawText(
            QRectF(0, top - 1, self.GUTTER - 5, self.cell),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            top_label,
        )
        painter.drawText(
            QRectF(0, center_y - self.cell / 2, self.GUTTER - 5, self.cell),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            mid_label,
        )
        painter.drawText(
            QRectF(0, top + grid_h - self.cell, self.GUTTER - 5, self.cell),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            bottom_label,
        )

        painter.setPen(QColor("#5c5c72"))
        for column in (0, cols // 2, cols - 1):
            x = left + column * self.cell
            label = f"{round(column / max(1, cols - 1) * 100)}%"
            painter.drawText(
                QRectF(x - 8, 0, self.cell + 16, self.HEADER),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                label if column != cols - 1 else f"{label} ",
            )

        for column in range(cols):
            for row in range(rows):
                rect = self._cell_rect(column, row)
                filled = self._values[column] == row
                hovered = self._hover == (column, row)
                if filled:
                    color = QColor(self.accent)
                    color.setAlpha(210)
                    painter.setBrush(color)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawRoundedRect(rect, 4, 4)
                elif hovered:
                    color = QColor(self.accent)
                    color.setAlpha(28)
                    painter.setBrush(color)
                    painter.setPen(QPen(QColor(self.accent), 1))
                    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
                else:
                    painter.setBrush(QColor(255, 255, 255, 12))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawRoundedRect(rect, 4, 4)

        values = self.animation.column_values(self._values)
        path = QPolygonF(
            [self._point(float(column), values[column]) for column in range(cols)]
        )
        line = QColor(self.accent)
        line.setAlpha(190)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(line, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if cols >= 2:
            painter.drawPolyline(path)
        dot = QColor(self.accent)
        painter.setPen(QPen(QColor(12, 12, 20), 1))
        painter.setBrush(dot)
        for column, row in enumerate(self._values):
            if row >= 0:
                painter.drawEllipse(self._point(float(column), values[column]), 2.6, 2.6)

        if all(value < 0 for value in self._values) and self.cell >= 16:
            painter.setPen(QColor(255, 255, 255, 90))
            painter.setFont(QFont("Segoe UI", 7))
            painter.drawText(
                QRectF(left + 6, top + 4, grid_w - 12, grid_h - 8),
                Qt.AlignmentFlag.AlignCenter,
                "Click cells to map the motion",
            )

        if self.playhead is not None:
            x = self.GUTTER + self.playhead * grid_w
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(255, 255, 255, 150), 1))
            painter.drawLine(QPointF(x, top), QPointF(x, top + grid_h))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x - 4, self.HEADER - 6),
                        QPointF(x + 4, self.HEADER - 6),
                        QPointF(x, self.HEADER - 1),
                    ]
                )
            )

        border = QColor(self.accent)
        border.setAlpha(70)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(border, 1))
        painter.drawRoundedRect(outer.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        painter.end()

    # -- interaction ------------------------------------------------------
    def _set_cell(self, column: int, row: int) -> None:
        if not (0 <= column < self.animation.cols):
            return
        if self._values[column] == row:
            return
        self.aboutToChange.emit()
        self._values[column] = row
        self.update()
        self.changed.emit()

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        hit = self._hit(event.position())
        if hit is None:
            return super().mousePressEvent(event)
        column, row = hit
        if event.button() == Qt.MouseButton.LeftButton:
            self._painting = True
            self._last_col = column
            self._set_cell(column, row)
        elif event.button() == Qt.MouseButton.RightButton:
            if self._values[column] >= 0:
                self.aboutToChange.emit()
                self._values[column] = -1
                self.update()
                self.changed.emit()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        hit = self._hit(event.position())
        if hit != self._hover:
            self._hover = hit
            self.update()
        if not self._painting or hit is None:
            return super().mouseMoveEvent(event)
        column, row = hit
        if event.buttons() & Qt.MouseButton.LeftButton and column != self._last_col:
            step = 1 if column > self._last_col else -1
            for current in range(self._last_col + step, column + step, step):
                self._set_cell(current, row)
            self._last_col = column

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._painting = False
        self._last_col = -1
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._hover = None
        self.update()
        super().leaveEvent(event)