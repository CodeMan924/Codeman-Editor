"""CapCut-style timeline: lanes, clips, playhead, trimming and drag & drop."""
from __future__ import annotations

import math
import random
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollBar,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import (
    CLIP_COLORS,
    COLOR_ACCENT,
    COLOR_SNAP,
    MIME_MEDIA,
    MIN_CLIP_DURATION,
    TIMELINE_HEADER_WIDTH,
    TIMELINE_MIN_SPAN,
    TIMELINE_RULER_HEIGHT,
    TRACK_GAP,
    TRACK_HEIGHTS,
)
from ..model import Clip, Project, Track, clip_max_duration
from ..utils import clamp, fmt_clock, fmt_duration, ruler_label
from .icons import make_icon

HEADER_W = TIMELINE_HEADER_WIDTH
RULER_H = TIMELINE_RULER_HEIGHT


class TimelineCanvas(QWidget):
    playheadChanged = Signal(float)
    scrubStarted = Signal()
    selectionChanged = Signal(object)
    editStarted = Signal(str)
    changed = Signal()
    editCommitted = Signal()
    zoomWheel = Signal(int, int)
    geometryChanged = Signal()
    mediaDropped = Signal(str, float, str)
    filesDropped = Signal(list)
    contextSplit = Signal(str, float)
    contextDelete = Signal(str)
    contextDuplicate = Signal(str)
    contextCopy = Signal(str)
    contextCrossfade = Signal(str)
    contextRippleDelete = Signal(str)
    contextPaste = Signal()
    contextAddText = Signal(float)
    contextAddMarker = Signal(float)

    def __init__(self, thumb_provider=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project: Project | None = None
        self.thumb_provider = thumb_provider
        self.pps = 45.0
        self.h_offset = 0.0
        self.v_offset = 0.0
        self.playhead = 0.0
        self.selected_id: str | None = None
        self.hbar: QScrollBar | None = None
        self.vbar: QScrollBar | None = None

        self._drag: dict | None = None
        self._scrub = False
        self._snap_time: float | None = None
        self._drop_time: float | None = None
        self._drop_track_id: str | None = None
        self._header_buttons: list[tuple[QRectF, str, str]] = []
        self._rows_cache: list[tuple[Track, float, float]] = []
        self._thumb_cache: dict[tuple[str, int], QPixmap | None] = {}
        self._wave_cache: dict[str, list[float]] = {}

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setMinimumHeight(190)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    # -- geometry ----------------------------------------------------------
    def attach_scrollbars(self, hbar: QScrollBar, vbar: QScrollBar) -> None:
        self.hbar = hbar
        self.vbar = vbar

    def set_h_offset(self, value: int) -> None:
        self.h_offset = float(value)
        self.update()

    def set_v_offset(self, value: int) -> None:
        self.v_offset = float(value)
        self.update()

    def set_project(self, project: Project) -> None:
        self.project = project
        self.selected_id = None
        self._drag = None
        self._scrub = False
        self._snap_time = None
        self._drop_time = None
        self._drop_track_id = None
        self._thumb_cache.clear()
        self._wave_cache.clear()
        self.update()

    def set_playhead(self, seconds: float) -> None:
        self.playhead = max(0.0, float(seconds))
        self.update()

    def select(self, clip_id: str | None) -> None:
        if self.selected_id != clip_id:
            self.selected_id = clip_id
            self.update()

    def time_to_x(self, seconds: float) -> float:
        return HEADER_W + seconds * self.pps - self.h_offset

    def x_to_time(self, x: float) -> float:
        return max(0.0, (x - HEADER_W + self.h_offset) / self.pps)

    def content_height(self) -> int:
        base = RULER_H + 8 + 20
        if self.project is None:
            return base
        for track in self.project.display_tracks():
            base += TRACK_HEIGHTS.get(track.kind, 50) + TRACK_GAP
        return base

    def _rows(self) -> list[tuple[Track, float, float]]:
        rows: list[tuple[Track, float, float]] = []
        if self.project is None:
            return rows
        y = RULER_H + 8 - self.v_offset
        for track in self.project.display_tracks():
            height = TRACK_HEIGHTS.get(track.kind, 50)
            rows.append((track, y, height))
            y += height + TRACK_GAP
        return rows

    def _row_rect(self, track: Track) -> QRectF | None:
        for row_track, y, height in self._rows():
            if row_track.id == track.id:
                return QRectF(HEADER_W, y, max(1, self.width() - HEADER_W), height)
        return None

    def _clip_rect(self, track: Track, clip: Clip) -> QRectF | None:
        for row_track, y, height in self._rows():
            if row_track.id != track.id:
                continue
            x1 = self.time_to_x(clip.start)
            x2 = self.time_to_x(clip.end)
            return QRectF(x1, y + 4, max(2.0, x2 - x1), height - 8)
        return None

    def _track_at_y(self, y: float) -> Track | None:
        for track, row_y, height in self._rows():
            if row_y <= y <= row_y + height:
                return track
        return None

    def _clip_at(self, pos: QPointF) -> tuple[Track, Clip] | None:
        for track, y, height in self._rows():
            if not (y <= pos.y() <= y + height):
                continue
            for clip in reversed(track.clips):
                x1 = self.time_to_x(clip.start)
                x2 = self.time_to_x(clip.end)
                if x1 <= pos.x() <= x2:
                    return track, clip
        return None

    # -- painting ----------------------------------------------------------
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        width = self.width()
        height = self.height()
        painter.fillRect(self.rect(), QColor("#0b0b10"))
        self._header_buttons = []

        rows = self._rows()
        content_rect = QRectF(HEADER_W, RULER_H, max(0, width - HEADER_W), max(0, height - RULER_H))

        painter.save()
        painter.setClipRect(content_rect)
        for index, (track, row_y, row_h) in enumerate(rows):
            if row_y + row_h < RULER_H or row_y > height:
                continue
            lane_color = QColor("#111118") if index % 2 == 0 else QColor("#0e0e15")
            painter.fillRect(QRectF(HEADER_W, row_y, width - HEADER_W, row_h), lane_color)
            painter.setPen(QPen(QColor("#191925"), 1))
            painter.drawLine(
                QPointF(HEADER_W, row_y + row_h + 0.5),
                QPointF(width, row_y + row_h + 0.5),
            )
            for clip in track.clips:
                self._paint_clip(painter, track, clip, row_y, row_h)

        if self.project is not None and self.project.duration <= 0.001:
            painter.setPen(QColor("#55556b"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(
                QRectF(HEADER_W, RULER_H, width - HEADER_W, height - RULER_H),
                Qt.AlignmentFlag.AlignCenter,
                "Drag media here to start editing",
            )

        if self._snap_time is not None:
            x = self.time_to_x(self._snap_time)
            painter.setPen(QPen(QColor(COLOR_SNAP), 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(x, RULER_H), QPointF(x, height))

        if self._drop_time is not None:
            x = self.time_to_x(self._drop_time)
            painter.setPen(QPen(QColor(COLOR_ACCENT), 2))
            painter.drawLine(QPointF(x, RULER_H), QPointF(x, height))
            if self._drop_track_id:
                track = self.project.track(self._drop_track_id) if self.project else None
                row = self._row_rect(track) if track else None
                if row is not None:
                    painter.setPen(QPen(QColor(COLOR_ACCENT), 1))
                    painter.setBrush(QColor(123, 97, 255, 24))
                    painter.drawRoundedRect(row.adjusted(1, 1, -1, -1), 6, 6)
                    painter.setBrush(Qt.BrushStyle.NoBrush)

        playhead_x = self.time_to_x(self.playhead)
        if playhead_x >= HEADER_W:
            painter.setPen(QPen(QColor("#ffffff"), 1.4))
            painter.drawLine(QPointF(playhead_x, RULER_H), QPointF(playhead_x, height))
        painter.restore()

        self._paint_ruler(painter, width)
        self._paint_header(painter, rows, height)

        if HEADER_W <= playhead_x <= width:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ffffff"))
            painter.drawRoundedRect(
                QRectF(playhead_x - 4.5, 2, 9, 13), 2.5, 2.5
            )
            path = QPainterPath()
            path.moveTo(playhead_x - 4, 15)
            path.lineTo(playhead_x + 4, 15)
            path.lineTo(playhead_x, 21)
            path.closeSubpath()
            painter.drawPath(path)
            painter.setBrush(Qt.BrushStyle.NoBrush)

        painter.end()

    def _paint_clip(
        self,
        painter: QPainter,
        track: Track,
        clip: Clip,
        row_y: float,
        row_h: float,
    ) -> None:
        x1 = self.time_to_x(clip.start)
        x2 = self.time_to_x(clip.end)
        if x2 < HEADER_W or x1 > self.width():
            return
        rect = QRectF(x1, row_y + 4, max(2.0, x2 - x1), row_h - 8)
        path = QPainterPath()
        path.addRoundedRect(rect, 6, 6)

        painter.save()
        painter.setClipPath(path)
        base, top = CLIP_COLORS.get(clip.kind, CLIP_COLORS["video"])
        gradient = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
        gradient.setColorAt(0.0, QColor(top))
        gradient.setColorAt(1.0, QColor(base))
        painter.fillRect(rect, gradient)

        if clip.kind in ("video", "image") and clip.media_id:
            pixmap = self._thumb_pixmap(clip.media_id, int(rect.height()))
            if pixmap is not None and not pixmap.isNull():
                tile_w = max(1, pixmap.width())
                x = rect.left()
                if x < HEADER_W:
                    x += math.ceil((HEADER_W - x) / tile_w) * tile_w
                limit = min(rect.right(), float(self.width()))
                painter.setOpacity(0.94)
                while x < limit:
                    painter.drawPixmap(int(x), int(rect.top()), pixmap)
                    x += tile_w
                painter.setOpacity(1.0)
        elif clip.kind == "audio":
            values = self._wave_values(clip)
            step = max(2.0, rect.width() / 96.0)
            start_index = max(0, int((max(rect.left(), HEADER_W) - rect.left()) / step))
            x = rect.left() + start_index * step
            index = start_index
            mid = rect.center().y()
            painter.setPen(QPen(QColor(130, 235, 205, 130), 1.2))
            limit = min(rect.right(), float(self.width()))
            while x < limit and index < len(values):
                amplitude = values[index] * rect.height() * 0.33
                painter.drawLine(QPointF(x, mid - amplitude), QPointF(x, mid + amplitude))
                x += step
                index += 1

        overlay = QLinearGradient(rect.left(), rect.top(), rect.left(), rect.bottom())
        overlay.setColorAt(0.0, QColor(6, 6, 12, 0))
        overlay.setColorAt(0.65, QColor(6, 6, 12, 40))
        overlay.setColorAt(1.0, QColor(6, 6, 12, 165))
        painter.fillRect(rect, overlay)

        if rect.width() > 34:
            label = self._clip_label(clip)
            font = QFont("Segoe UI", 8)
            painter.setFont(font)
            metrics = QFontMetrics(font)
            text_left = max(rect.left() + 7, HEADER_W + 7)
            text_width = int(rect.right() - text_left - 6)
            if text_width > 12:
                elided = metrics.elidedText(label, Qt.TextElideMode.ElideRight, text_width)
                baseline_rect = QRectF(text_left, rect.bottom() - 16, text_width, 12)
                painter.setPen(QColor(0, 0, 0, 190))
                painter.drawText(
                    baseline_rect.translated(0, 1),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided,
                )
                painter.setPen(QColor("#f2f2fa"))
                painter.drawText(
                    baseline_rect,
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    elided,
                )
        painter.restore()

        selected = clip.id == self.selected_id
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(
            QPen(QColor("#a894ff") if selected else QColor(255, 255, 255, 34), 2 if selected else 1)
        )
        painter.drawRoundedRect(rect, 6, 6)

        if selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#f4f1ff"))
            handle_h = min(22.0, rect.height() * 0.45)
            center_y = rect.center().y() - handle_h / 2
            painter.drawRoundedRect(QRectF(rect.left() + 1.5, center_y, 3.5, handle_h), 2, 2)
            painter.drawRoundedRect(
                QRectF(rect.right() - 5.0, center_y, 3.5, handle_h), 2, 2
            )
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def _clip_label(self, clip: Clip) -> str:
        if clip.kind == "text" and clip.text:
            first = next((line for line in clip.text.text.split("\n") if line.strip()), "Text")
            return first
        if self.project:
            media = self.project.media.get(clip.media_id or "")
            if media:
                return media.name
        return clip.name or clip.kind.title()

    def _wave_values(self, clip: Clip) -> list[float]:
        cached = self._wave_cache.get(clip.id)
        if cached is not None:
            return cached
        rng = random.Random(clip.id)
        values = []
        for index in range(96):
            base = abs(math.sin(index * 0.35 + 0.8)) * 0.65
            values.append(0.18 + base * rng.uniform(0.55, 1.0))
        self._wave_cache[clip.id] = values
        return values

    def _thumb_pixmap(self, media_id: str, height: int) -> QPixmap | None:
        key = (media_id, height)
        if key not in self._thumb_cache:
            pixmap = None
            if self.thumb_provider is not None:
                try:
                    pixmap = self.thumb_provider(media_id, height)
                except Exception:
                    pixmap = None
            self._thumb_cache[key] = pixmap
        return self._thumb_cache[key]

    def _paint_ruler(self, painter: QPainter, width: int) -> None:
        painter.fillRect(QRectF(HEADER_W, 0, width - HEADER_W, RULER_H), QColor("#101017"))
        painter.setPen(QPen(QColor("#1f1f2c"), 1))
        painter.drawLine(QPointF(0, RULER_H - 0.5), QPointF(width, RULER_H - 0.5))

        if self.project is None:
            return
        step = self._tick_step()
        minor = step / 5.0
        start_t = self.x_to_time(HEADER_W)
        end_t = self.x_to_time(width)
        painter.setFont(QFont("Segoe UI", 8))
        painter.setPen(QColor("#77778d"))

        t = math.floor(start_t / step) * step
        while t <= end_t + step:
            x = self.time_to_x(t)
            if HEADER_W - 1 <= x <= width:
                painter.setPen(QPen(QColor("#363646"), 1))
                painter.drawLine(QPointF(x, RULER_H - 9), QPointF(x, RULER_H - 1))
                painter.setPen(QColor("#8a8aa0"))
                painter.drawText(QPointF(x + 4, 11), ruler_label(t, step))
            t += step

        marker_color = QColor("#f5b84a")
        for marker in self.project.markers:
            x = self.time_to_x(marker)
            if x < HEADER_W - 2 or x > width:
                continue
            painter.setPen(QPen(marker_color, 1.2))
            painter.drawLine(QPointF(x, 7), QPointF(x, RULER_H - 1))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(marker_color)
            path = QPainterPath()
            path.moveTo(x - 4, 1.5)
            path.lineTo(x + 4, 1.5)
            path.lineTo(x, 8)
            path.closeSubpath()
            painter.drawPath(path)
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_header(
        self, painter: QPainter, rows: list[tuple[Track, float, float]], height: int
    ) -> None:
        painter.fillRect(QRectF(0, 0, HEADER_W, height), QColor("#0e0e14"))
        painter.fillRect(QRectF(0, 0, HEADER_W, RULER_H), QColor("#101017"))
        painter.setPen(QPen(QColor("#20202e"), 1))
        painter.drawLine(QPointF(HEADER_W - 0.5, 0), QPointF(HEADER_W - 0.5, height))
        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.Bold))
        painter.setPen(QColor("#6f6f87"))
        painter.drawText(QPointF(12, 17), "TRACKS")

        dot_colors = {
            "video": QColor("#7b61ff"),
            "text": QColor("#c58bff"),
            "audio": QColor("#38c7ad"),
        }
        for track, y, row_h in rows:
            if y + row_h < RULER_H or y > height:
                continue
            card = QRectF(4, y, HEADER_W - 10, row_h)
            painter.setPen(QPen(QColor("#1d1d29"), 1))
            painter.setBrush(QColor("#13131b"))
            painter.drawRoundedRect(card, 8, 8)
            painter.setBrush(dot_colors.get(track.kind, QColor("#7b61ff")))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(QPointF(14, y + row_h / 2), 3.2, 3.2)

            name_font = QFont("Segoe UI", 9)
            name_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(name_font)
            painter.setPen(QColor("#e7e7f2") if not track.locked else QColor("#7b7b92"))
            metrics = QFontMetrics(name_font)
            name = metrics.elidedText(track.name, Qt.TextElideMode.ElideRight, HEADER_W - 60)
            painter.drawText(
                QRectF(22, y + 5, HEADER_W - 34, 16),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                name,
            )
            info_font = QFont("Segoe UI", 7)
            painter.setFont(info_font)
            painter.setPen(QColor("#76768c"))
            painter.drawText(
                QRectF(22, y + 21, HEADER_W - 34, 11),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                f"{track.kind.upper()} · {len(track.clips)}",
            )

            specs: list[tuple[str, str, bool]] = []
            if track.kind in ("video", "audio"):
                specs.append(("M", "mute", track.muted))
            if track.kind in ("video", "text"):
                specs.append(("H", "hide", track.hidden))
            specs.append(("L", "lock", track.locked))
            button_x = HEADER_W - 8
            button_y = y + row_h - 20
            for letter, action, active in reversed(specs):
                rect = QRectF(button_x - 17, button_y, 17, 16)
                button_x -= 20
                painter.setPen(QPen(QColor("#343449"), 1) if not active else Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#3d3272") if active else QColor("#1b1b26"))
                painter.drawRoundedRect(rect, 4, 4)
                painter.setPen(QColor("#d9d2ff") if active else QColor("#8b8ba1"))
                painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter)
                self._header_buttons.append((rect, track.id, action))
            painter.setBrush(Qt.BrushStyle.NoBrush)

    def _tick_step(self) -> float:
        target = 92.0
        raw = target / max(self.pps, 0.1)
        for candidate in (0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200):
            if candidate >= raw:
                return float(candidate)
        return 1800.0

    # -- interaction -------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.project is None:
            return
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return

        if pos.x() < HEADER_W:
            for rect, track_id, action in self._header_buttons:
                if rect.contains(pos):
                    self._toggle_track(track_id, action)
                    return
            return

        if pos.y() < RULER_H:
            marker = self._marker_at(pos)
            if marker is not None:
                self.playhead = marker
                self.playheadChanged.emit(marker)
                self.update()
                return
            self._start_scrub(pos)
            return

        hit = self._clip_at(pos)
        if hit:
            track, clip = hit
            self._select(clip.id)
            self.setFocus()
            if track.locked:
                return
            rect = self._clip_rect(track, clip)
            mode = "move"
            if rect is not None and rect.width() > 18:
                if pos.x() - rect.left() <= 7:
                    mode = "trim_left"
                elif rect.right() - pos.x() <= 7:
                    mode = "trim_right"
            self._drag = {
                "mode": mode,
                "clip": clip,
                "track": track,
                "press_x": pos.x(),
                "press_y": pos.y(),
                "start": clip.start,
                "duration": clip.duration,
                "source_in": clip.source_in,
                "speed": clip.speed,
                "started": False,
            }
        else:
            self._select(None)
            self._start_scrub(pos)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self.project is None:
            return
        pos = event.position()
        if self._scrub:
            self._apply_scrub(pos.x())
            return
        if self._drag is not None:
            self._update_drag(pos)
            return

        cursor = Qt.CursorShape.ArrowCursor
        if pos.x() >= HEADER_W and pos.y() >= RULER_H:
            hit = self._clip_at(pos)
            if hit:
                track, clip = hit
                rect = self._clip_rect(track, clip)
                cursor = Qt.CursorShape.OpenHandCursor
                if rect is not None and rect.width() > 18:
                    if pos.x() - rect.left() <= 7 or rect.right() - pos.x() <= 7:
                        cursor = Qt.CursorShape.SizeHorCursor
        self.setCursor(cursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._scrub:
            self._scrub = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            return
        if self._drag is not None:
            drag = self._drag
            if drag.get("started"):
                drag["track"].sort()
                self.changed.emit()
                self.editCommitted.emit()
            self._drag = None
            self._snap_time = None
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if not self._scrub and self._drag is None:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoomWheel.emit(event.angleDelta().y(), int(event.position().x()))
            event.accept()
            return
        delta = event.angleDelta().y() or event.angleDelta().x()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            if self.hbar is not None:
                self.hbar.setValue(self.hbar.value() - delta)
        else:
            if self.vbar is not None:
                self.vbar.setValue(self.vbar.value() - delta)
        event.accept()

    def _start_scrub(self, pos: QPointF) -> None:
        self._scrub = True
        self.scrubStarted.emit()
        self.setCursor(Qt.CursorShape.SizeHorCursor)
        self._apply_scrub(pos.x())

    def _marker_at(self, pos: QPointF) -> float | None:
        if self.project is None:
            return None
        for marker in self.project.markers:
            if abs(self.time_to_x(marker) - pos.x()) <= 6.0:
                return marker
        return None

    def _apply_scrub(self, x: float) -> None:
        if self.project is None:
            return
        target = clamp(self.x_to_time(x), 0.0, max(0.0, self.project.duration))
        self.playhead = target
        self.update()
        self.playheadChanged.emit(target)

    def _select(self, clip_id: str | None) -> None:
        if self.selected_id != clip_id:
            self.selected_id = clip_id
            self.update()
            self.selectionChanged.emit(clip_id)

    def _toggle_track(self, track_id: str, action: str) -> None:
        if self.project is None:
            return
        track = self.project.track(track_id)
        if track is None:
            return
        self.editStarted.emit(f"track-{action}-{track.id}")
        if action == "mute":
            track.muted = not track.muted
        elif action == "hide":
            track.hidden = not track.hidden
        else:
            track.locked = not track.locked
        self.changed.emit()
        self.update()

    # -- dragging ----------------------------------------------------------
    def _snap_candidates(self, exclude_id: str) -> list[float]:
        values = [0.0, self.playhead]
        if self.project is not None:
            values.extend(self.project.markers)
            for track in self.project.tracks:
                for clip in track.clips:
                    if clip.id == exclude_id:
                        continue
                    values.append(clip.start)
                    values.append(clip.end)
        return values

    def _update_drag(self, pos: QPointF) -> None:
        if self.project is None or self._drag is None:
            return
        drag = self._drag
        clip: Clip = drag["clip"]
        track: Track = drag["track"]
        dx = pos.x() - drag["press_x"]
        dy = pos.y() - drag["press_y"]
        if not drag["started"]:
            if abs(dx) < 3 and abs(dy) < 3:
                return
            drag["started"] = True
            self.editStarted.emit(f"timeline-{drag['mode']}-{clip.id}")

        threshold = 7.0 / self.pps
        candidates = self._snap_candidates(clip.id)

        if drag["mode"] == "move":
            raw_start = max(0.0, drag["start"] + dx / self.pps)
            best_diff = None
            best_line = None
            for edge in (raw_start, raw_start + drag["duration"]):
                for candidate in candidates:
                    diff = candidate - edge
                    if abs(diff) <= threshold and (
                        best_diff is None or abs(diff) < abs(best_diff)
                    ):
                        best_diff = diff
                        best_line = candidate
            new_start = raw_start
            if best_diff is not None:
                new_start = max(0.0, raw_start + best_diff)
                self._snap_time = best_line
            else:
                self._snap_time = None
            clip.start = new_start

            target = self._track_at_y(pos.y())
            if (
                target is not None
                and target.id != track.id
                and target.kind == track.kind
                and not target.locked
            ):
                if clip in track.clips:
                    track.clips.remove(clip)
                target.add_clip(clip)
                drag["track"] = target
                track = target
            track.sort()
        elif drag["mode"] == "trim_left":
            raw_start = drag["start"] + dx / self.pps
            snapped = raw_start
            self._snap_time = None
            for candidate in candidates:
                if abs(candidate - raw_start) <= threshold:
                    snapped = candidate
                    self._snap_time = candidate
                    break
            media = self.project.media.get(clip.media_id or "")
            if clip.kind in ("video", "audio") and media and media.duration > 0:
                min_start = max(
                    0.0, drag["start"] - drag["source_in"] / max(drag["speed"], 0.01)
                )
            else:
                min_start = 0.0
            max_start = drag["start"] + drag["duration"] - MIN_CLIP_DURATION
            new_start = clamp(snapped, min_start, max_start)
            clip.start = new_start
            clip.duration = drag["start"] + drag["duration"] - new_start
            clip.source_in = max(
                0.0, drag["source_in"] + (new_start - drag["start"]) * drag["speed"]
            )
            track.sort()
        else:  # trim_right
            raw_end = drag["start"] + drag["duration"] + dx / self.pps
            snapped = raw_end
            self._snap_time = None
            for candidate in candidates:
                if abs(candidate - raw_end) <= threshold:
                    snapped = candidate
                    self._snap_time = candidate
                    break
            max_duration = clip_max_duration(self.project, clip)
            max_end = drag["start"] + min(36000.0, max_duration)
            new_end = clamp(
                snapped, drag["start"] + MIN_CLIP_DURATION, max_end
            )
            clip.duration = new_end - drag["start"]
            track.sort()

        self.changed.emit()
        self.update()

    # -- context menu ------------------------------------------------------
    def _show_context_menu(self, event) -> None:
        if self.project is None:
            return
        pos = event.position()
        hit = self._clip_at(pos)
        menu = QMenu(self)
        if hit:
            track, clip = hit
            self._select(clip.id)
            can_split = clip.start + 0.02 < self.playhead < clip.end - 0.02
            split_action = menu.addAction("Split at playhead")
            split_action.setEnabled(can_split)
            duplicate_action = menu.addAction("Duplicate")
            copy_action = menu.addAction("Copy")
            menu.addSeparator()
            crossfade_action = menu.addAction("Crossfade with next clip (0.5 s)")
            crossfade_action.setEnabled(
                any(
                    other.start > clip.start + 1e-6
                    for other in track.clips
                    if other.id != clip.id
                )
            )
            menu.addSeparator()
            delete_action = menu.addAction("Delete")
            ripple_action = menu.addAction("Ripple delete")
            chosen = menu.exec(event.globalPosition().toPoint())
            if chosen is split_action and can_split:
                self.contextSplit.emit(clip.id, self.playhead)
            elif chosen is duplicate_action:
                self.contextDuplicate.emit(clip.id)
            elif chosen is copy_action:
                self.contextCopy.emit(clip.id)
            elif chosen is crossfade_action:
                self.contextCrossfade.emit(clip.id)
            elif chosen is delete_action:
                self.contextDelete.emit(clip.id)
            elif chosen is ripple_action:
                self.contextRippleDelete.emit(clip.id)
        else:
            time = self.x_to_time(pos.x())
            paste_action = menu.addAction("Paste at playhead")
            menu.addSeparator()
            add_action = menu.addAction("Add text here")
            marker_action = menu.addAction("Add marker here")
            chosen = menu.exec(event.globalPosition().toPoint())
            if chosen is add_action:
                self.contextAddText.emit(time)
            elif chosen is marker_action:
                self.contextAddMarker.emit(time)
            elif chosen is paste_action:
                self.contextPaste.emit()

    # -- drag & drop -------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        mime = event.mimeData()
        if mime.hasFormat(MIME_MEDIA) or mime.hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        mime = event.mimeData()
        if mime.hasFormat(MIME_MEDIA):
            pos = event.position()
            self._drop_time = self.x_to_time(pos.x())
            track = self._track_at_y(pos.y())
            self._drop_track_id = track.id if track else None
            self.update()
            event.acceptProposedAction()
        elif mime.hasUrls():
            event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._drop_time = None
        self._drop_track_id = None
        self.update()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        mime = event.mimeData()
        if mime.hasFormat(MIME_MEDIA):
            media_id = bytes(mime.data(MIME_MEDIA)).decode("utf-8", "replace")
            pos = event.position()
            time = self.x_to_time(pos.x())
            track = self._track_at_y(pos.y())
            self._drop_time = None
            self._drop_track_id = None
            self.update()
            self.mediaDropped.emit(media_id, time, track.id if track else "")
            event.acceptProposedAction()
        elif mime.hasUrls():
            paths = [url.toLocalFile() for url in mime.urls() if url.isLocalFile()]
            if paths:
                self.filesDropped.emit(paths)
            event.acceptProposedAction()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self.geometryChanged.emit()


class TimelinePanel(QFrame):
    splitRequested = Signal()
    deleteRequested = Signal()
    addVideoTrackRequested = Signal()
    addAudioTrackRequested = Signal()
    addTextRequested = Signal()

    def __init__(self, thumb_provider=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self.project: Project | None = None
        self._updating_zoom = False

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 8)
        root.setSpacing(6)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(4, 0, 4, 0)
        toolbar.setSpacing(6)
        title = QLabel("TIMELINE")
        title.setObjectName("PanelTitle")
        toolbar.addWidget(title)
        toolbar.addSpacing(8)

        split_button = self._tool("split", "Split clip at playhead (S)", self.splitRequested.emit, "Split")
        delete_button = self._tool("delete", "Delete selected clip (Del)", self.deleteRequested.emit)
        toolbar.addWidget(split_button)
        toolbar.addWidget(delete_button)
        toolbar.addSpacing(4)
        toolbar.addWidget(
            self._tool("video_track", "Add a video track", self.addVideoTrackRequested.emit)
        )
        toolbar.addWidget(
            self._tool("audio_track", "Add an audio track", self.addAudioTrackRequested.emit)
        )
        text_button = self._tool("text", "Add text at playhead (Ctrl+T)", self.addTextRequested.emit, "Text")
        toolbar.addWidget(text_button)
        toolbar.addStretch(1)

        zoom_label = QLabel("Zoom")
        zoom_label.setObjectName("Muted")
        toolbar.addWidget(zoom_label)
        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(5, 400)
        self.zoom_slider.setValue(45)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.setToolTip("Timeline zoom")
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider)
        toolbar.addWidget(self.zoom_slider)
        toolbar.addWidget(self._tool("fit", "Fit timeline to window", self._fit))
        self.duration_label = QLabel("00:00.00")
        self.duration_label.setObjectName("TimecodeDim")
        toolbar.addWidget(self.duration_label)
        root.addLayout(toolbar)

        self.canvas = TimelineCanvas(thumb_provider)
        self.hbar = QScrollBar(Qt.Orientation.Horizontal)
        self.vbar = QScrollBar(Qt.Orientation.Vertical)
        self.hbar.setSingleStep(24)
        self.canvas.attach_scrollbars(self.hbar, self.vbar)
        self.hbar.valueChanged.connect(self.canvas.set_h_offset)
        self.vbar.valueChanged.connect(self.canvas.set_v_offset)
        self.canvas.geometryChanged.connect(self._update_ranges)
        self.canvas.changed.connect(self._on_canvas_changed)
        self.canvas.zoomWheel.connect(self._on_zoom_wheel)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(0)
        grid.setVerticalSpacing(0)
        grid.addWidget(self.canvas, 0, 0)
        grid.addWidget(self.vbar, 0, 1)
        grid.addWidget(self.hbar, 1, 0)
        grid.setColumnStretch(0, 1)
        grid.setRowStretch(0, 1)
        root.addLayout(grid, 1)

    def _tool(self, icon_name: str, tooltip: str, slot, text: str | None = None) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#d2d2e0"))
        button.setIconSize(QSize(16, 16))
        button.setToolTip(tooltip)
        if text:
            button.setText(text)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.clicked.connect(slot)
        return button

    def set_project(self, project: Project) -> None:
        self.project = project
        self.canvas.set_project(project)
        self.hbar.setValue(0)
        self.vbar.setValue(0)
        self.canvas.set_playhead(0.0)
        self._update_duration()
        self._update_ranges()

    def refresh(self) -> None:
        self.canvas.update()
        self._update_duration()
        self._update_ranges()

    def set_playhead(self, seconds: float) -> None:
        self.canvas.set_playhead(seconds)

    def select(self, clip_id: str | None) -> None:
        self.canvas.select(clip_id)

    def ensure_visible(self, seconds: float) -> None:
        if self.canvas.width() <= 0:
            return
        x = HEADER_W + seconds * self.canvas.pps - self.hbar.value()
        view_w = self.canvas.width()
        if x < HEADER_W + 20 or x > view_w - 26:
            target = HEADER_W + seconds * self.canvas.pps - max(120.0, view_w * 0.35)
            self.hbar.setValue(int(max(0.0, target)))

    def _update_duration(self) -> None:
        duration = self.project.duration if self.project else 0.0
        self.duration_label.setText(fmt_clock(duration))

    def _update_ranges(self) -> None:
        view_w = self.canvas.width()
        view_h = self.canvas.height()
        if view_w <= 10 or view_h <= 10:
            return
        duration = self.project.duration if self.project else 0.0
        seconds = max(TIMELINE_MIN_SPAN, duration + 10.0)
        content_width = HEADER_W + seconds * self.canvas.pps
        self.hbar.setRange(0, int(max(0, content_width - view_w)))
        self.hbar.setPageStep(max(1, view_w - HEADER_W))
        content_height = self.canvas.content_height()
        self.vbar.setRange(0, int(max(0, content_height - view_h)))
        self.vbar.setPageStep(max(1, view_h))
        self.vbar.setVisible(content_height > view_h + 2)

    def _on_canvas_changed(self) -> None:
        self._update_duration()
        self._update_ranges()

    def _apply_pps(self, value: float) -> None:
        value = clamp(value, 5.0, 400.0)
        self.canvas.pps = value
        self._updating_zoom = True
        try:
            self.zoom_slider.setValue(int(round(value)))
        finally:
            self._updating_zoom = False
        self._update_ranges()
        self.canvas.update()

    def _on_zoom_slider(self, value: int) -> None:
        if self._updating_zoom:
            return
        self.canvas.pps = float(value)
        self._update_ranges()
        self.canvas.update()

    def _on_zoom_wheel(self, delta: int, mouse_x: int) -> None:
        old_pps = self.canvas.pps
        factor = 1.15 ** (delta / 120.0)
        new_pps = clamp(old_pps * factor, 5.0, 400.0)
        if abs(new_pps - old_pps) < 0.01:
            return
        anchor_time = max(0.0, (mouse_x - HEADER_W + self.hbar.value()) / old_pps)
        self._apply_pps(new_pps)
        self.hbar.setValue(int(max(0.0, HEADER_W + anchor_time * new_pps - mouse_x)))

    def _fit(self) -> None:
        if self.project is None:
            return
        available = max(220, self.canvas.width() - HEADER_W - 30)
        span = max(self.project.duration + 3.0, 8.0)
        pps = clamp(available / span, 5.0, 400.0)
        self._apply_pps(pps)
        self.hbar.setValue(0)