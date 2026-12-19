"""Song Maker-style music creator: click-to-place piano beats, drums and export."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from ..config import (
    APP_NAME,
    CACHE_DIR,
    EXPORTS_DIR,
    SONG_EXTENSION,
    SONG_FILTER,
    SONGS_DIR,
    TAGLINE,
    VERSION,
)
from ..media import NO_WINDOW, ffmpeg_path
from ..model import History
from ..music import (
    DEMOS,
    DRUM_LANES,
    INSTRUMENTS,
    LANE_LABELS,
    MELODY_ROWS,
    ROOTS,
    SCALES,
    Song,
    demo_song,
    drum_hit,
    export_song_wav,
    freq_for_midi,
    load_song as read_song,
    midi_for_row,
    note_name_for_row,
    random_song,
    save_song as store_song,
    write_note_preview,
    write_wav,
)
from .icons import app_icon, brand_mark, make_icon


LANE_COLORS = {
    "melody": "#ffc861",
    "bass": "#12d6c4",
    "kick": "#ff8f5f",
    "snare": "#ff6b9d",
    "hat": "#57d1ff",
    "clap": "#a98cff",
}

AMBER_SLIDER_QSS = (
    "QSlider::groove:horizontal { height: 4px; background: #262633; border-radius: 2px; }"
    "QSlider::sub-page:horizontal { background: #ffc861; border-radius: 2px; }"
    "QSlider::handle:horizontal { width: 13px; height: 13px; margin: -5px 0;"
    " border-radius: 7px; background: #ffffff; }"
    "QSlider::handle:horizontal:hover { background: #ffe6b0; }"
)

CHIP_QSS = (
    "QToolButton { padding: 6px 12px; border-radius: 8px; color: #c9c9da; }"
    "QToolButton:hover { background: #1d1d28; border: 1px solid #2d2d3c; }"
    "QToolButton:checked { background: #3a2c14; border: 1px solid #7a5a22;"
    " color: #ffc861; }"
    "QToolButton:checked:hover { background: #453417; }"
)


class MusicGrid(QWidget):
    """The click-to-place beat grid: melody, bass and drum lanes."""

    aboutToChange = Signal()
    changed = Signal()
    preview = Signal(str, int)
    playToggled = Signal()
    stopRequested = Signal()

    GUTTER = 66
    STEP_W = 24
    MEL_H = 20
    BASS_H = 24
    DRUM_H = 24
    GAP = 8
    HEADER_H = 16
    PAD = 8

    def __init__(self, song: Song, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.song = song
        self.playhead = -1
        self._hover: tuple[str, int, int] | None = None
        self._paint: tuple[str, int, bool] | None = None
        self._last_cell: tuple[str, int, int] | None = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._sync_size()

    # -- geometry ---------------------------------------------------------
    def _geom(self) -> dict[str, float]:
        melody_top = self.PAD + self.HEADER_H
        melody_bottom = melody_top + MELODY_ROWS * self.MEL_H
        bass_top = melody_bottom + self.GAP
        bass_bottom = bass_top + self.BASS_H
        drums_top = bass_bottom + self.GAP
        drums_bottom = drums_top + len(DRUM_LANES) * self.DRUM_H
        return {
            "top": float(self.PAD),
            "melody_top": float(melody_top),
            "melody_bottom": float(melody_bottom),
            "bass_top": float(bass_top),
            "bass_bottom": float(bass_bottom),
            "drums_top": float(drums_top),
            "drums_bottom": float(drums_bottom),
        }

    def _sync_size(self) -> None:
        width = self.GUTTER + self.song.steps * self.STEP_W + self.PAD
        height = int(self._geom()["drums_bottom"]) + self.PAD
        self.setFixedSize(width, height)
        self.updateGeometry()

    def step_x(self, step: int) -> int:
        return self.GUTTER + int(step) * self.STEP_W

    # -- state ------------------------------------------------------------
    def set_song(self, song: Song) -> None:
        self.song = song
        self.playhead = -1
        self._hover = None
        self._paint = None
        self._last_cell = None
        self._sync_size()
        self.update()

    def refresh(self) -> None:
        self._sync_size()
        self.update()

    def set_playhead(self, step: int) -> None:
        if step != self.playhead:
            self.playhead = step
            self.update()

    def _lane_dim(self, lane: str) -> bool:
        if lane == "melody":
            return self.song.mute_melody
        if lane == "bass":
            return self.song.mute_bass
        return self.song.mute_drums

    # -- hit testing ------------------------------------------------------
    def _hit(self, pos) -> tuple[str, int, int] | None:
        g = self._geom()
        x, y = pos.x(), pos.y()
        if x < self.GUTTER:
            return None
        step = int((x - self.GUTTER) // self.STEP_W)
        if not 0 <= step < self.song.steps:
            return None
        if g["melody_top"] <= y < g["melody_bottom"]:
            row = MELODY_ROWS - 1 - int((y - g["melody_top"]) // self.MEL_H)
            return "melody", step, max(0, min(MELODY_ROWS - 1, row))
        if g["bass_top"] <= y < g["bass_bottom"]:
            return "bass", step, 0
        if g["drums_top"] <= y < g["drums_bottom"]:
            index = int((y - g["drums_top"]) // self.DRUM_H)
            index = max(0, min(len(DRUM_LANES) - 1, index))
            return DRUM_LANES[index], step, 0
        return None

    def _gutter_hit(self, pos) -> tuple[str, int] | None:
        g = self._geom()
        if pos.x() >= self.GUTTER:
            return None
        y = pos.y()
        if g["melody_top"] <= y < g["melody_bottom"]:
            row = MELODY_ROWS - 1 - int((y - g["melody_top"]) // self.MEL_H)
            return "melody", max(0, min(MELODY_ROWS - 1, row))
        if g["bass_top"] <= y < g["bass_bottom"]:
            return "bass", 0
        if g["drums_top"] <= y < g["drums_bottom"]:
            index = int((y - g["drums_top"]) // self.DRUM_H)
            index = max(0, min(len(DRUM_LANES) - 1, index))
            return DRUM_LANES[index], 0
        return None

    def _cell_rect(self, lane: str, step: int, row: int) -> QRectF:
        g = self._geom()
        x = self.GUTTER + step * self.STEP_W
        if lane == "melody":
            y = g["melody_top"] + (MELODY_ROWS - 1 - row) * self.MEL_H
            return QRectF(x + 1, y + 1, self.STEP_W - 2, self.MEL_H - 2)
        if lane == "bass":
            return QRectF(x + 1, g["bass_top"] + 1, self.STEP_W - 2, self.BASS_H - 2)
        index = DRUM_LANES.index(lane)
        y = g["drums_top"] + index * self.DRUM_H
        return QRectF(x + 1, y + 1, self.STEP_W - 2, self.DRUM_H - 2)

    # -- editing ----------------------------------------------------------
    def _preview_cell(self, lane: str, row: int, step: int) -> None:
        if lane == "melody":
            midi = midi_for_row(self.song.root, self.song.octave, self.song.scale, row)
        elif lane == "bass":
            base = 12 * (self.song.octave + 1) + ROOTS.index(
                self.song.root if self.song.root in ROOTS else "C"
            )
            midi = base - 12 + (7 if step % 4 else 0)
        else:
            midi = 0
        self.preview.emit(lane, int(midi))

    def _apply(self, lane: str, step: int, row: int, on: bool) -> bool:
        if self.song.cell_active(lane, step, row) == on:
            return False
        self.aboutToChange.emit()
        if not self.song.set_cell(lane, step, row, on):
            return False
        if on:
            self._preview_cell(lane, row, step)
        self.changed.emit()
        self.update()
        return True

    # -- mouse ------------------------------------------------------------
    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt override
        pos = event.position()
        if event.button() == Qt.MouseButton.RightButton:
            hit = self._hit(pos)
            if hit is not None:
                self._paint = None
                self._apply(hit[0], hit[1], hit[2], False)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        gutter = self._gutter_hit(pos)
        if gutter is not None:
            self._preview_cell(gutter[0], gutter[1], 0)
            return
        hit = self._hit(pos)
        if hit is None:
            return
        lane, step, row = hit
        active = self.song.cell_active(lane, step, row)
        self._paint = (lane, row, not active)
        self._last_cell = hit
        self._apply(lane, step, row, not active)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 - Qt override
        pos = event.position()
        hit = self._hit(pos)
        if hit != self._hover:
            self._hover = hit
            self.update()
        if event.buttons() & Qt.MouseButton.LeftButton and self._paint is not None:
            if hit is None:
                self._last_cell = None
                return
            lane, step, row = hit
            paint_lane, paint_row, mode = self._paint
            if lane != paint_lane or (lane == "melody" and row != paint_row):
                return
            if (lane, step, row) != self._last_cell:
                self._last_cell = (lane, step, row)
                self._apply(lane, step, row, mode)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._paint = None
        self._last_cell = None
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() == Qt.Key.Key_Space:
            self.playToggled.emit()
            event.accept()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.stopRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    # -- painting ---------------------------------------------------------
    def _paint_active(self, painter: QPainter, rect: QRectF, lane: str) -> None:
        color = QColor(LANE_COLORS[lane])
        dim = self._lane_dim(lane)
        grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        top = QColor(color)
        top.setAlpha(110 if dim else 245)
        bottom = QColor(color)
        bottom.setAlpha(65 if dim else 195)
        grad.setColorAt(0.0, top)
        grad.setColorAt(1.0, bottom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(grad)
        painter.drawRoundedRect(rect, 4, 4)
        if not dim:
            painter.setPen(QPen(QColor(255, 255, 255, 55), 1))
            painter.drawLine(
                QPointF(rect.left() + 4, rect.top() + 1.6),
                QPointF(rect.right() - 4, rect.top() + 1.6),
            )
            painter.setPen(Qt.PenStyle.NoPen)

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        clip = event.rect()
        painter.fillRect(clip, QColor("#0f0f16"))

        g = self._geom()
        x0 = self.GUTTER
        steps = self.song.steps
        first = max(0, int((clip.left() - x0) // self.STEP_W))
        last = (
            min(steps - 1, int((clip.right() - x0) // self.STEP_W))
            if clip.right() >= x0
            else -1
        )

        melody_cells = {(int(s), int(r)) for s, r in self.song.melody}
        bass_cells = set(self.song.bass)
        drum_cells = {lane: set(getattr(self.song, lane)) for lane in DRUM_LANES}

        for bar in range(0, self.song.bars, 2):
            bx = x0 + bar * 8 * self.STEP_W
            if bx > clip.right() or bx + 8 * self.STEP_W < clip.left():
                continue
            painter.fillRect(
                QRectF(
                    bx,
                    g["melody_top"],
                    8 * self.STEP_W,
                    g["drums_bottom"] - g["melody_top"],
                ),
                QColor(255, 255, 255, 6),
            )

        painter.setPen(Qt.PenStyle.NoPen)
        for step in range(first, last + 1):
            x = x0 + step * self.STEP_W
            beat = step % 2 == 0
            idle = QColor("#1b1b27") if beat else QColor("#16161f")
            if clip.top() < g["melody_bottom"] and clip.bottom() > g["melody_top"]:
                for r in range(MELODY_ROWS):
                    y = g["melody_top"] + r * self.MEL_H
                    if y > clip.bottom() or y + self.MEL_H < clip.top():
                        continue
                    rect = QRectF(x + 1, y + 1, self.STEP_W - 2, self.MEL_H - 2)
                    if (step, MELODY_ROWS - 1 - r) in melody_cells:
                        self._paint_active(painter, rect, "melody")
                    else:
                        painter.setBrush(idle)
                        painter.drawRoundedRect(rect, 3, 3)
            if (
                g["bass_top"] <= clip.bottom()
                and g["bass_bottom"] >= clip.top()
            ):
                rect = QRectF(
                    x + 1,
                    g["bass_top"] + 1,
                    self.STEP_W - 2,
                    self.BASS_H - 2,
                )
                if step in bass_cells:
                    self._paint_active(painter, rect, "bass")
                else:
                    painter.setBrush(idle)
                    painter.drawRoundedRect(rect, 3, 3)
            if g["drums_top"] <= clip.bottom() and g["drums_bottom"] >= clip.top():
                for index, lane in enumerate(DRUM_LANES):
                    y = g["drums_top"] + index * self.DRUM_H
                    if y > clip.bottom() or y + self.DRUM_H < clip.top():
                        continue
                    rect = QRectF(x + 1, y + 1, self.STEP_W - 2, self.DRUM_H - 2)
                    if step in drum_cells[lane]:
                        self._paint_active(painter, rect, lane)
                    else:
                        painter.setBrush(idle)
                        painter.drawRoundedRect(rect, 3, 3)

        painter.setPen(QPen(QColor("#2b2b3d"), 1))
        for bar in range(1, self.song.bars):
            x = x0 + bar * 8 * self.STEP_W
            if clip.left() - 2 <= x <= clip.right() + 2:
                painter.drawLine(
                    QPointF(x, g["melody_top"]), QPointF(x, g["drums_bottom"])
                )
        painter.setPen(QPen(QColor("#232332"), 1))
        for y in (g["bass_top"] - self.GAP / 2, g["drums_top"] - self.GAP / 2):
            if clip.top() - 4 <= y <= clip.bottom() + 4:
                painter.drawLine(
                    QPointF(self.GUTTER, y), QPointF(self.width() - self.PAD, y)
                )

        self._paint_labels(painter, clip)

        if 0 <= self.playhead < steps:
            x = x0 + self.playhead * self.STEP_W
            if x + self.STEP_W >= clip.left() and x <= clip.right():
                painter.fillRect(
                    QRectF(
                        x,
                        g["melody_top"],
                        self.STEP_W,
                        g["drums_bottom"] - g["melody_top"],
                    ),
                    QColor(255, 255, 255, 18),
                )
                painter.setPen(QPen(QColor(255, 255, 255, 150), 1.4))
                painter.drawLine(
                    QPointF(x + self.STEP_W / 2, g["melody_top"]),
                    QPointF(x + self.STEP_W / 2, g["drums_bottom"]),
                )

        if self._hover is not None:
            lane, step, row = self._hover
            if 0 <= step < steps:
                x = x0 + step * self.STEP_W
                if x + self.STEP_W >= clip.left() and x <= clip.right():
                    painter.fillRect(
                        QRectF(
                            x,
                            g["melody_top"],
                            self.STEP_W,
                            g["drums_bottom"] - g["melody_top"],
                        ),
                        QColor(255, 255, 255, 8),
                    )
                    painter.setPen(QPen(QColor(LANE_COLORS[lane]), 1.4))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawRoundedRect(
                        self._cell_rect(lane, step, row).adjusted(0.5, 0.5, -0.5, -0.5),
                        4,
                        4,
                    )

        if self.song.count_notes() == 0:
            area = QRectF(
                self.GUTTER,
                g["melody_top"],
                min(640.0, self.width() - self.GUTTER - self.PAD),
                g["drums_bottom"] - g["melody_top"],
            )
            if area.intersects(QRectF(clip)):
                painter.setPen(QColor("#5c5c74"))
                painter.setFont(QFont("Segoe UI", 11))
                painter.drawText(
                    area,
                    Qt.AlignmentFlag.AlignCenter,
                    "Click the grid to place your first note",
                )
        painter.end()

    def _paint_labels(self, painter: QPainter, clip) -> None:
        g = self._geom()
        if clip.left() > self.GUTTER + 4:
            return
        root_pc = ROOTS.index(self.song.root if self.song.root in ROOTS else "C")
        painter.setFont(QFont("Segoe UI", 7))
        for r in range(MELODY_ROWS):
            y = g["melody_top"] + r * self.MEL_H
            if y > clip.bottom() or y + self.MEL_H < clip.top():
                continue
            row = MELODY_ROWS - 1 - r
            name = note_name_for_row(
                self.song.root, self.song.octave, self.song.scale, row
            )
            midi = midi_for_row(
                self.song.root, self.song.octave, self.song.scale, row
            )
            is_root = midi % 12 == root_pc
            painter.setPen(
                QColor("#e2c286") if is_root else QColor("#7d7d92")
            )
            painter.drawText(
                QRectF(self.PAD, y, self.GUTTER - self.PAD - 10, self.MEL_H),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                name,
            )

        painter.setFont(QFont("Segoe UI", 7, QFont.Weight.DemiBold))
        for lane, top, height in (
            ("bass", g["bass_top"], self.BASS_H),
            *[
                (lane, g["drums_top"] + i * self.DRUM_H, self.DRUM_H)
                for i, lane in enumerate(DRUM_LANES)
            ],
        ):
            if top > clip.bottom() or top + height < clip.top():
                continue
            color = QColor(LANE_COLORS[lane])
            if self._lane_dim(lane):
                color.setAlpha(90)
            painter.setPen(color)
            painter.drawText(
                QRectF(self.PAD, top, self.GUTTER - self.PAD - 10, height),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                LANE_LABELS[lane],
            )

        painter.setFont(QFont("Segoe UI", 7, QFont.Weight.DemiBold))
        painter.setPen(QColor("#5f5f74"))
        for bar in range(self.song.bars):
            x = self.GUTTER + bar * 8 * self.STEP_W
            if x + 40 < clip.left() or x > clip.right():
                continue
            painter.drawText(
                QRectF(x + 5, g["top"], 40, self.HEADER_H),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                str(bar + 1),
            )


class MusicEditorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.song = demo_song("Basic beat")
        self._song_path: Path | None = None
        self._dirty = False
        self._updating = False
        self._rendered_sig: str | None = None
        self._playhead_step = -1
        self._loop = True
        self.history = History(limit=120)
        self._last_song_dir = SONGS_DIR
        self._last_export_dir = EXPORTS_DIR
        self._temp_dir = CACHE_DIR / "music"
        self._audition_dir = self._temp_dir / "audition"
        for folder in (self._temp_dir, self._audition_dir):
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass

        self._player: QMediaPlayer | None = None
        self._sink: QAudioOutput | None = None
        self._preview_player: QMediaPlayer | None = None
        self._preview_sink: QAudioOutput | None = None

        self.setWindowTitle(f"{APP_NAME} — Music maker")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setMinimumSize(1120, 760)
        self.resize(1380, 900)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

        self._build_ui()
        self._connect_signals()
        self._sync_controls()
        self._update_history_buttons()
        self._update_note_label()
        self._update_title()
        self._install_shortcuts()
        self.show_status("Music maker ready · click the grid to add notes")
        QTimer.singleShot(0, self.grid.setFocus)

    # -- ui ------------------------------------------------------------------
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
        body_layout.addWidget(self._build_transport())

        grid_frame = QFrame()
        grid_frame.setObjectName("Panel")
        grid_layout = QVBoxLayout(grid_frame)
        grid_layout.setContentsMargins(12, 10, 12, 12)
        grid_layout.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(10)
        title = QLabel("BEAT GRID")
        title.setObjectName("PanelTitle")
        hint = QLabel(
            "Click to place notes · right-click erases · drag to paint · "
            "click the piano labels to audition"
        )
        hint.setObjectName("Muted")
        head.addWidget(title)
        head.addWidget(hint)
        head.addStretch(1)
        grid_layout.addLayout(head)

        self.grid = MusicGrid(self.song)
        self.grid_scroll = QScrollArea()
        self.grid_scroll.setWidgetResizable(False)
        self.grid_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.grid_scroll.setWidget(self.grid)
        self.grid_scroll.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.grid_scroll.setMinimumHeight(300)
        grid_layout.addWidget(self.grid_scroll, 1)
        body_layout.addWidget(grid_frame, 1)

        body_layout.addWidget(self._build_controls())
        root.addWidget(body, 1)
        self.setCentralWidget(central)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        self.status_label = QLabel("Ready")
        status.addWidget(self.status_label, 1)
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
        brand_sub = QLabel("MUSIC MAKER")
        brand_sub.setObjectName("BrandSub")
        brand.addWidget(brand_name)
        brand.addWidget(brand_sub)

        layout.addWidget(mark)
        layout.addLayout(brand)
        layout.addSpacing(14)

        self.name_edit = QLineEdit(self.song.name)
        self.name_edit.setFixedWidth(210)
        self.name_edit.setFixedHeight(28)
        self.name_edit.setMaxLength(60)
        self.name_edit.setToolTip("Song name")
        layout.addWidget(self.name_edit)
        layout.addStretch(1)

        self.undo_button = self._top_tool("undo", "Undo (Ctrl+Z)", self.undo)
        self.redo_button = self._top_tool("redo", "Redo (Ctrl+Shift+Z)", self.redo)
        layout.addWidget(self.undo_button)
        layout.addWidget(self.redo_button)
        layout.addSpacing(6)

        open_button = QPushButton("Open")
        open_button.setObjectName("Ghost")
        open_button.setIcon(make_icon("import", "#c9c9da"))
        open_button.setIconSize(QSize(15, 15))
        open_button.setToolTip("Open a song (Ctrl+O)")
        open_button.clicked.connect(self.open_song)
        layout.addWidget(open_button)

        save_button = QPushButton("Save")
        save_button.setObjectName("Ghost")
        save_button.setIcon(make_icon("copy", "#c9c9da"))
        save_button.setIconSize(QSize(15, 15))
        save_button.setToolTip("Save the song (Ctrl+S)")
        save_button.clicked.connect(self.save_song)
        layout.addWidget(save_button)

        demos_button = QToolButton()
        demos_button.setText("Demos")
        demos_button.setToolTip("Load a demo song")
        demos_button.setCursor(Qt.CursorShape.PointingHandCursor)
        demos_button.setStyleSheet(CHIP_QSS)
        demos_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        demos_button.setMenu(self._build_demos_menu(demos_button))
        layout.addWidget(demos_button)

        menu_button = QToolButton()
        menu_button.setText("···")
        menu_button.setObjectName("MenuDots")
        menu_button.setToolTip("Music menu")
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self._build_menu(menu_button))
        layout.addWidget(menu_button)

        export_button = QPushButton("Export audio")
        export_button.setObjectName("Primary")
        export_button.setIcon(make_icon("export", "#ffffff"))
        export_button.setIconSize(QSize(14, 14))
        export_button.setToolTip("Export the song as WAV or MP3 (Ctrl+E)")
        export_button.clicked.connect(self.export_song)
        layout.addWidget(export_button)
        return bar

    def _top_tool(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#c9c9da"))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _build_transport(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Panel")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(10)

        self.play_button = QToolButton()
        self.play_button.setObjectName("PlayButton")
        self.play_button.setFixedSize(40, 40)
        self.play_button.setIcon(make_icon("play", "#14141b"))
        self.play_button.setIconSize(QSize(16, 16))
        self.play_button.setToolTip("Play / stop (Space)")
        self.play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        layout.addWidget(self.play_button)

        self.loop_button = self._chip("Loop", "Repeat the song", True)
        self.metronome_button = self._chip("Click", "Metronome click on every beat", False)
        layout.addWidget(self.loop_button)
        layout.addWidget(self.metronome_button)
        layout.addSpacing(10)

        tempo = QLabel("TEMPO")
        tempo.setObjectName("SectionLabel")
        layout.addWidget(tempo)
        self.bpm_spin = QSpinBox()
        self.bpm_spin.setRange(40, 240)
        self.bpm_spin.setValue(self.song.bpm)
        self.bpm_spin.setSuffix(" BPM")
        self.bpm_spin.setFixedWidth(100)
        self.bpm_spin.setToolTip("Song tempo")
        layout.addWidget(self.bpm_spin)

        bars = QLabel("BARS")
        bars.setObjectName("SectionLabel")
        layout.addWidget(bars)
        self.bars_spin = QSpinBox()
        self.bars_spin.setRange(1, 16)
        self.bars_spin.setValue(self.song.bars)
        self.bars_spin.setFixedWidth(70)
        self.bars_spin.setToolTip("Song length in bars")
        layout.addWidget(self.bars_spin)
        layout.addStretch(1)

        self.note_label = QLabel("0 notes")
        self.note_label.setObjectName("Muted")
        layout.addWidget(self.note_label)

        volume = QLabel("VOLUME")
        volume.setObjectName("SectionLabel")
        layout.addWidget(volume)
        self.volume_slider = self._slider(90)
        self.volume_slider.setFixedWidth(110)
        self.volume_slider.setToolTip("Preview volume (exports use the mix levels)")
        layout.addWidget(self.volume_slider)
        self.volume_value = QLabel("90%")
        self.volume_value.setObjectName("ValueLabel")
        self.volume_value.setFixedWidth(38)
        self.volume_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        layout.addWidget(self.volume_value)
        return bar

    def _chip(self, text: str, tooltip: str, checked: bool) -> QToolButton:
        button = QToolButton()
        button.setText(text)
        button.setCheckable(True)
        button.setChecked(checked)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet(CHIP_QSS)
        return button

    def _slider(self, value: int) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 100)
        slider.setValue(value)
        slider.setStyleSheet(AMBER_SLIDER_QSS)
        return slider

    def _build_controls(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("Panel")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(16, 10, 16, 12)
        layout.setSpacing(30)
        layout.addWidget(self._build_sound_group())
        layout.addWidget(self._build_feel_group())
        layout.addWidget(self._build_mix_group(), 1)
        return panel

    def _group_title(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("PanelTitle")
        return label

    def _caption(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        return label

    def _build_sound_group(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._group_title("SOUND"))

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)

        grid.addWidget(self._caption("Key"), 0, 0)
        self.key_combo = QComboBox()
        self.key_combo.addItems(ROOTS)
        self.key_combo.setFixedWidth(62)
        grid.addWidget(self.key_combo, 0, 1)
        grid.addWidget(self._caption("Octave"), 0, 2)
        self.octave_spin = QSpinBox()
        self.octave_spin.setRange(1, 6)
        self.octave_spin.setToolTip("Base octave for the melody")
        self.octave_spin.setFixedWidth(60)
        grid.addWidget(self.octave_spin, 0, 3)

        grid.addWidget(self._caption("Scale"), 1, 0)
        self.scale_combo = QComboBox()
        self.scale_combo.addItems(list(SCALES))
        self.scale_combo.setMinimumWidth(150)
        grid.addWidget(self.scale_combo, 1, 1, 1, 3)

        grid.addWidget(self._caption("Instrument"), 2, 0)
        self.instrument_combo = QComboBox()
        self.instrument_combo.addItems(INSTRUMENTS)
        self.instrument_combo.setMinimumWidth(150)
        grid.addWidget(self.instrument_combo, 2, 1, 1, 3)
        grid.setColumnStretch(1, 1)
        layout.addLayout(grid)
        return box

    def _build_feel_group(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._group_title("FEEL"))

        self.swing_slider = self._slider(0)
        self.swing_value = self._value_label("0%")
        layout.addWidget(
            self._slider_row("Swing", self.swing_slider, self.swing_value)
        )

        self.reverb_slider = self._slider(15)
        self.reverb_value = self._value_label("15%")
        layout.addWidget(
            self._slider_row("Reverb", self.reverb_slider, self.reverb_value)
        )
        layout.addStretch(1)
        return box

    def _build_mix_group(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addWidget(self._group_title("MIX"))

        self.melody_slider = self._slider(90)
        self.melody_value = self._value_label("90%")
        self.melody_mute = self._mute_button("Mute the melody")
        layout.addWidget(
            self._slider_row(
                "Melody", self.melody_slider, self.melody_value, self.melody_mute
            )
        )

        self.bass_slider = self._slider(80)
        self.bass_value = self._value_label("80%")
        self.bass_mute = self._mute_button("Mute the bass")
        layout.addWidget(
            self._slider_row("Bass", self.bass_slider, self.bass_value, self.bass_mute)
        )

        self.drums_slider = self._slider(80)
        self.drums_value = self._value_label("80%")
        self.drums_mute = self._mute_button("Mute the drums")
        layout.addWidget(
            self._slider_row(
                "Drums", self.drums_slider, self.drums_value, self.drums_mute
            )
        )
        layout.addStretch(1)
        return box

    def _value_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("ValueLabel")
        label.setFixedWidth(38)
        label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        return label

    def _mute_button(self, tooltip: str) -> QToolButton:
        button = QToolButton()
        button.setText("M")
        button.setCheckable(True)
        button.setFixedSize(24, 22)
        button.setToolTip(tooltip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    def _slider_row(
        self,
        text: str,
        slider: QSlider,
        value_label: QLabel,
        mute: QToolButton | None = None,
    ) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        caption = self._caption(text)
        caption.setFixedWidth(56)
        layout.addWidget(caption)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label)
        if mute is not None:
            layout.addWidget(mute)
        return row

    def _build_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.addAction("New song", self.new_song)
        menu.addAction("Open song…\tCtrl+O", self.open_song)
        menu.addAction("Save song\tCtrl+S", self.save_song)
        menu.addAction("Save song as…", lambda: self.save_song(save_as=True))
        menu.addSeparator()
        menu.addAction("Randomize beat", self.randomize)
        menu.addMenu(self._build_demos_menu(menu))
        menu.addAction("Clear all notes", self.clear_song)
        menu.addSeparator()
        menu.addAction("Export audio…\tCtrl+E", self.export_song)
        menu.addAction(
            "Open songs folder",
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(SONGS_DIR))),
        )
        menu.addAction(
            "Open exports folder",
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(EXPORTS_DIR))),
        )
        menu.addSeparator()
        menu.addAction("Keyboard shortcuts", self._show_shortcuts)
        menu.addSeparator()
        menu.addAction("Switch to video editor", self.open_video_editor)
        menu.addAction("Switch to photo editor", self.open_photo_editor)
        menu.addSeparator()
        menu.addAction(f"About {APP_NAME}", self._about)
        return menu

    def _build_demos_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu("Demo songs", parent)
        for name in DEMOS:
            menu.addAction(
                name, lambda checked=False, n=name: self.load_demo(n)
            )
        return menu

    # -- signals -------------------------------------------------------------
    def _connect_signals(self) -> None:
        self.grid.aboutToChange.connect(lambda: self._push_undo("grid", 0.6))
        self.grid.changed.connect(self._on_grid_changed)
        self.grid.preview.connect(self._preview_note)
        self.grid.playToggled.connect(self.toggle_play)
        self.grid.stopRequested.connect(self.stop_playback)

        self.name_edit.textEdited.connect(self._on_name_edited)
        self.play_button.clicked.connect(self.toggle_play)
        self.loop_button.toggled.connect(self._on_loop_toggled)

        self.bpm_spin.valueChanged.connect(self._on_bpm_changed)
        self.bars_spin.valueChanged.connect(self._on_bars_changed)
        self.key_combo.currentTextChanged.connect(self._on_key_changed)
        self.scale_combo.currentTextChanged.connect(self._on_scale_changed)
        self.octave_spin.valueChanged.connect(self._on_octave_changed)
        self.instrument_combo.currentTextChanged.connect(self._on_instrument_changed)

        self.swing_slider.valueChanged.connect(self._on_swing_changed)
        self.reverb_slider.valueChanged.connect(self._on_reverb_changed)
        self.melody_slider.valueChanged.connect(
            lambda value: self._on_volume_changed("melody", value)
        )
        self.bass_slider.valueChanged.connect(
            lambda value: self._on_volume_changed("bass", value)
        )
        self.drums_slider.valueChanged.connect(
            lambda value: self._on_volume_changed("drums", value)
        )
        self.melody_mute.toggled.connect(
            lambda on: self._on_mute_changed("melody", on)
        )
        self.bass_mute.toggled.connect(lambda on: self._on_mute_changed("bass", on))
        self.drums_mute.toggled.connect(
            lambda on: self._on_mute_changed("drums", on)
        )
        self.volume_slider.valueChanged.connect(self._on_master_volume)

    def _install_shortcuts(self) -> None:
        bindings = (
            ("Ctrl+Z", self.undo),
            ("Ctrl+Shift+Z", self.redo),
            ("Ctrl+Y", self.redo),
            ("Ctrl+S", self.save_song),
            ("Ctrl+O", self.open_song),
            ("Ctrl+E", self.export_song),
        )
        for sequence, slot in bindings:
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(slot)

    # -- handlers ------------------------------------------------------------
    def _on_grid_changed(self) -> None:
        self._update_note_label()
        self._dirty = True
        self._update_title()

    def _on_name_edited(self, text: str) -> None:
        self.song.name = text.strip()[:60] or "Untitled song"
        self._dirty = True
        self._update_title()

    def _on_loop_toggled(self, on: bool) -> None:
        self._loop = bool(on)

    def _on_bpm_changed(self, value: int) -> None:
        if self._updating:
            return
        self._push_undo("bpm")
        self.song.bpm = max(40, int(value))
        self._dirty = True
        self._update_note_label()

    def _on_bars_changed(self, value: int) -> None:
        if self._updating:
            return
        self._push_undo()
        self.song.bars = max(1, int(value))
        self.song.trim()
        self.grid.refresh()
        self._dirty = True
        self._update_note_label()
        self._update_title()

    def _on_key_changed(self, text: str) -> None:
        if self._updating or not text:
            return
        self._push_undo()
        self.song.root = text
        self.grid.refresh()
        self._dirty = True

    def _on_scale_changed(self, text: str) -> None:
        if self._updating or not text:
            return
        self._push_undo()
        self.song.scale = text
        self.grid.refresh()
        self._dirty = True

    def _on_octave_changed(self, value: int) -> None:
        if self._updating:
            return
        self._push_undo()
        self.song.octave = int(value)
        self.grid.refresh()
        self._dirty = True

    def _on_instrument_changed(self, text: str) -> None:
        if self._updating or not text:
            return
        self._push_undo()
        self.song.instrument = text
        self._dirty = True

    def _on_swing_changed(self, value: int) -> None:
        if self._updating:
            return
        self._push_undo("swing")
        self.song.swing = value / 100.0
        self.swing_value.setText(f"{value}%")
        self._dirty = True

    def _on_reverb_changed(self, value: int) -> None:
        if self._updating:
            return
        self._push_undo("reverb")
        self.song.reverb = value / 100.0
        self.reverb_value.setText(f"{value}%")
        self._dirty = True

    def _on_volume_changed(self, lane: str, value: int) -> None:
        if self._updating:
            return
        self._push_undo(f"vol_{lane}")
        setattr(self.song, f"volume_{lane}", value / 100.0)
        label = {
            "melody": self.melody_value,
            "bass": self.bass_value,
            "drums": self.drums_value,
        }[lane]
        label.setText(f"{value}%")
        self._dirty = True

    def _on_mute_changed(self, lane: str, on: bool) -> None:
        if self._updating:
            return
        self._push_undo(f"mute_{lane}")
        setattr(self.song, f"mute_{lane}", bool(on))
        self.grid.update()
        self._dirty = True

    def _on_master_volume(self, value: int) -> None:
        self.volume_value.setText(f"{value}%")
        if self._sink is not None:
            self._sink.setVolume(value / 100.0)

    # -- history ---------------------------------------------------------
    def _push_undo(self, key: str | None = None, window: float = 0.9) -> None:
        if self._updating:
            return
        self.history.push(self.song.to_dict(), key, window)
        self._update_history_buttons()

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.history.can_undo)
        self.redo_button.setEnabled(self.history.can_redo)

    def undo(self) -> None:
        state = self.history.undo(self.song.to_dict())
        if state is None:
            return
        self._restore(state)

    def redo(self) -> None:
        state = self.history.redo(self.song.to_dict())
        if state is None:
            return
        self._restore(state)

    def _restore(self, state: dict) -> None:
        self.stop_playback()
        self.song = Song.from_dict(state)
        self.grid.set_song(self.song)
        self._sync_controls()
        self._update_note_label()
        self._dirty = True
        self._update_title()
        self._update_history_buttons()

    # -- control sync ------------------------------------------------------
    def _sync_controls(self) -> None:
        song = self.song
        self._updating = True
        try:
            self.name_edit.setText(song.name)
            self.key_combo.setCurrentText(song.root)
            self.scale_combo.setCurrentText(song.scale)
            self.octave_spin.setValue(song.octave)
            self.instrument_combo.setCurrentText(song.instrument)
            self.bpm_spin.setValue(song.bpm)
            self.bars_spin.setValue(song.bars)
            self.swing_slider.setValue(int(round(song.swing * 100)))
            self.reverb_slider.setValue(int(round(song.reverb * 100)))
            self.melody_slider.setValue(int(round(song.volume_melody * 100)))
            self.bass_slider.setValue(int(round(song.volume_bass * 100)))
            self.drums_slider.setValue(int(round(song.volume_drums * 100)))
            self.melody_mute.setChecked(song.mute_melody)
            self.bass_mute.setChecked(song.mute_bass)
            self.drums_mute.setChecked(song.mute_drums)
            self.swing_value.setText(f"{int(round(song.swing * 100))}%")
            self.reverb_value.setText(f"{int(round(song.reverb * 100))}%")
            self.melody_value.setText(f"{int(round(song.volume_melody * 100))}%")
            self.bass_value.setText(f"{int(round(song.volume_bass * 100))}%")
            self.drums_value.setText(f"{int(round(song.volume_drums * 100))}%")
        finally:
            self._updating = False

    def _update_note_label(self) -> None:
        count = self.song.count_notes()
        self.note_label.setText(
            f"{count} note{'s' if count != 1 else ''} · {self.song.bars} bars"
        )

    def _update_title(self) -> None:
        mark = " *" if self._dirty else ""
        self.setWindowTitle(f"{APP_NAME} — Music maker · {self.song.name}{mark}")

    def show_status(self, message: str) -> None:
        self.status_label.setText(message)

    # -- song files --------------------------------------------------------
    def _safe_name(self) -> str:
        name = "".join(
            ch for ch in self.song.name if ch not in '\\/:*?"<>|'
        ).strip()
        return (name or "song")[:60]

    def _adopt_song(
        self, song: Song, path: Path | None, reset_history: bool
    ) -> None:
        self.stop_playback()
        self.song = song
        self._song_path = path
        self.grid.set_song(song)
        self._sync_controls()
        self._update_note_label()
        self._rendered_sig = None
        if reset_history:
            self.history.clear()
        self._update_history_buttons()
        self._update_title()

    def new_song(self) -> None:
        if not self.maybe_save():
            return
        self._adopt_song(Song(), None, True)
        self._dirty = False
        self._update_title()
        self.show_status("New song · click the grid to add notes")

    def open_song(self) -> None:
        if not self.maybe_save():
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Open song", str(self._last_song_dir), SONG_FILTER
        )
        if not path:
            return
        self._last_song_dir = Path(path).parent
        self._load_song_path(Path(path))

    def _load_song_path(self, path: Path) -> bool:
        try:
            song = read_song(path)
        except Exception as exc:  # noqa: BLE001 - bad files are user input
            QMessageBox.warning(
                self,
                "Could not open song",
                f"{path.name} couldn't be read.\n\n{exc}",
            )
            return False
        self._adopt_song(song, path, True)
        self._dirty = False
        self._update_title()
        self.show_status(f"Opened {path.name}")
        return True

    def save_song(self, save_as: bool = False) -> bool:
        path = self._song_path
        if path is None or save_as:
            default = path or (
                SONGS_DIR / f"{self._safe_name()}{SONG_EXTENSION}"
            )
            chosen, _ = QFileDialog.getSaveFileName(
                self, "Save song", str(default), SONG_FILTER
            )
            if not chosen:
                return False
            path = Path(chosen)
            if path.suffix.lower() != SONG_EXTENSION:
                path = path.with_suffix(SONG_EXTENSION)
            self._last_song_dir = path.parent
        try:
            store_song(self.song, path)
        except OSError as exc:
            QMessageBox.warning(self, "Could not save song", str(exc))
            return False
        self._song_path = path
        self._dirty = False
        self._update_title()
        self.show_status(f"Saved {path.name}")
        return True

    def maybe_save(self) -> bool:
        if not self._dirty or self.song.count_notes() == 0:
            return True
        choice = QMessageBox.question(
            self,
            "Unsaved song",
            f"Save changes to “{self.song.name}” before closing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Cancel:
            return False
        if choice == QMessageBox.StandardButton.Save:
            return self.save_song()
        return True

    def load_demo(self, name: str) -> None:
        self._push_undo()
        self._adopt_song(demo_song(name), None, False)
        self._dirty = True
        self._update_title()
        self.show_status(f"Loaded demo · {name}")

    def randomize(self) -> None:
        self._push_undo()
        self._adopt_song(random_song(), None, False)
        self._dirty = True
        self._update_title()
        self.show_status("Cooked up a random beat · Ctrl+Z to undo")

    def clear_song(self) -> None:
        if self.song.count_notes() == 0:
            return
        self._push_undo()
        self.song.clear()
        self.grid.refresh()
        self._update_note_label()
        self._dirty = True
        self._update_title()
        self.show_status("Cleared all notes")

    # -- drag and drop -----------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        for url in event.mimeData().urls():
            if url.toLocalFile().lower().endswith(SONG_EXTENSION):
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(SONG_EXTENSION):
                self._load_song_path(Path(path))
                event.acceptProposedAction()
                return
        event.ignore()

    # -- playback ----------------------------------------------------------
    def _ensure_player(self) -> QMediaPlayer | None:
        if self._player is None:
            try:
                self._sink = QAudioOutput(self)
                self._sink.setVolume(self.volume_slider.value() / 100.0)
                self._player = QMediaPlayer(self)
                self._player.setAudioOutput(self._sink)
                self._player.mediaStatusChanged.connect(self._on_media_status)
            except Exception:
                self._player = None
                self._sink = None
        return self._player

    def _ensure_preview_player(self) -> QMediaPlayer | None:
        if self._preview_player is None:
            try:
                self._preview_sink = QAudioOutput(self)
                self._preview_sink.setVolume(0.75)
                self._preview_player = QMediaPlayer(self)
                self._preview_player.setAudioOutput(self._preview_sink)
            except Exception:
                self._preview_player = None
                self._preview_sink = None
        return self._preview_player

    def _render_signature(self) -> str:
        raw = json.dumps(self.song.to_dict(), sort_keys=True) + (
            f"|click={int(self.metronome_button.isChecked())}"
        )
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _render_preview(self) -> str | None:
        signature = self._render_signature()
        path = self._temp_dir / "preview.wav"
        if self._rendered_sig == signature and path.exists():
            return str(path)
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.show_status("Rendering your song…")
        error: Exception | None = None
        try:
            export_song_wav(
                self.song, path, metronome=self.metronome_button.isChecked()
            )
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.warning(self, "Could not render song", str(error))
            return None
        self._rendered_sig = signature
        return str(path)

    def toggle_play(self) -> None:
        player = self._ensure_player()
        if player is None:
            self.show_status("Audio playback isn't available on this system")
            return
        if player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.stop_playback()
            return
        if self.song.count_notes() == 0:
            self.show_status("Place a few notes first — then press play")
            return
        path = self._render_preview()
        if path is None:
            return
        self._timer.stop()
        player.stop()
        player.setSource(QUrl.fromLocalFile(path))
        player.setPosition(0)
        if self._sink is not None:
            self._sink.setVolume(self.volume_slider.value() / 100.0)
        self._playhead_step = -1
        player.play()
        self._timer.start()
        self.play_button.setIcon(make_icon("pause", "#14141b"))
        self.play_button.setToolTip("Stop (Space)")
        self.show_status(f"Playing “{self.song.name}” · {self.song.bpm} BPM")

    def stop_playback(self) -> None:
        self._timer.stop()
        if self._player is not None:
            self._player.stop()
        self._playhead_step = -1
        self.grid.set_playhead(-1)
        self.play_button.setIcon(make_icon("play", "#14141b"))
        self.play_button.setToolTip("Play / stop (Space)")

    def _on_media_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            if self.loop_button.isChecked() and self.song.count_notes() > 0:
                if self._player is not None:
                    self._player.setPosition(0)
                    self._player.play()
            else:
                self.stop_playback()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.stop_playback()
            self.show_status("Playback failed — export the WAV to check the song")

    def _tick(self) -> None:
        player = self._player
        if player is None:
            return
        if player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
            return
        position = player.position() / 1000.0
        duration = self.song.duration()
        if position >= duration and self.loop_button.isChecked():
            player.setPosition(0)
            position = 0.0
        step_s = max(0.05, self.song.step_seconds())
        step = int(position / step_s)
        step = max(0, min(self.song.steps - 1, step))
        if step != self._playhead_step:
            self._playhead_step = step
            self.grid.set_playhead(step)
            self._follow(step)

    def _follow(self, step: int) -> None:
        x = self.grid.step_x(step)
        viewport = self.grid_scroll.viewport().width()
        bar = self.grid_scroll.horizontalScrollBar()
        offset = bar.value()
        if x < offset + 8 or x + MusicGrid.STEP_W > offset + viewport - 8:
            bar.setValue(max(0, x - viewport // 2))

    def _preview_note(self, lane: str, midi: int) -> None:
        player = self._ensure_preview_player()
        if player is None:
            return
        if lane in DRUM_LANES:
            path = self._audition_dir / f"drum_{lane}.wav"
            if not path.exists():
                try:
                    write_wav(path, drum_hit(lane) * 0.9)
                except OSError:
                    return
        else:
            if midi <= 0:
                return
            instrument = self.song.instrument if lane == "melody" else "Piano"
            path = self._audition_dir / f"{instrument.lower()}_{int(midi)}.wav"
            if not path.exists():
                try:
                    write_note_preview(
                        instrument,
                        freq_for_midi(int(midi)),
                        path,
                        seconds=0.8 if lane == "melody" else 0.55,
                    )
                except OSError:
                    return
        player.stop()
        player.setSource(QUrl.fromLocalFile(str(path)))
        player.play()

    # -- export --------------------------------------------------------------
    def export_song(self) -> None:
        if self.song.count_notes() == 0:
            self.show_status("Add a few notes before exporting")
            return
        self.stop_playback()
        suffix = ".wav"
        default = self._last_export_dir / f"{self._safe_name()}{suffix}"
        chosen, selected = QFileDialog.getSaveFileName(
            self,
            "Export song",
            str(default),
            "WAV audio (*.wav);;MP3 audio (*.mp3)",
        )
        if not chosen:
            return
        path = Path(chosen)
        self._last_export_dir = path.parent
        want_mp3 = selected.startswith("MP3") or path.suffix.lower() == ".mp3"
        if want_mp3:
            if ffmpeg_path() is None:
                QMessageBox.information(
                    self,
                    "MP3 unavailable",
                    "FFmpeg wasn't found, so the song will be saved as WAV instead.",
                )
                want_mp3 = False
                path = path.with_suffix(".wav")
            else:
                path = path.with_suffix(".mp3")
        else:
            path = path.with_suffix(".wav")

        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        self.show_status("Rendering audio…")
        error: Exception | None = None
        try:
            if want_mp3:
                temp_wav = self._temp_dir / "export_song.wav"
                export_song_wav(
                    self.song, temp_wav, metronome=self.metronome_button.isChecked()
                )
                if not self._convert_to_mp3(temp_wav, path):
                    raise RuntimeError("FFmpeg could not encode the MP3 file.")
            else:
                export_song_wav(
                    self.song, path, metronome=self.metronome_button.isChecked()
                )
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            error = exc
        finally:
            QApplication.restoreOverrideCursor()
        if error is not None:
            QMessageBox.warning(self, "Export failed", str(error))
            self.show_status("Export failed")
            return
        self.show_status(f"Exported {path.name}")

    def _convert_to_mp3(self, wav_path: Path, mp3_path: Path) -> bool:
        ffmpeg = ffmpeg_path()
        if not ffmpeg:
            return False
        try:
            proc = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(wav_path),
                    "-codec:a",
                    "libmp3lame",
                    "-q:a",
                    "2",
                    str(mp3_path),
                ],
                capture_output=True,
                creationflags=NO_WINDOW,
            )
        except OSError:
            return False
        return proc.returncode == 0 and mp3_path.exists()

    # -- other editors -------------------------------------------------------
    def open_video_editor(self) -> None:
        from ..main_window import MainWindow

        self.stop_playback()
        window = MainWindow()
        screen = self.screen() or QApplication.primaryScreen()
        if screen is not None:
            available = screen.availableGeometry()
            width = min(1480, max(1180, available.width() - 80))
            height = min(920, max(760, available.height() - 80))
            window.resize(width, height)
            window.move(available.center() - window.rect().center())
        window.show()
        self._video_window = window

    def open_photo_editor(self) -> None:
        from .photo_window import PhotoEditorWindow

        self.stop_playback()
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

    # -- misc ----------------------------------------------------------------
    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.key() == Qt.Key.Key_Space:
            self.toggle_play()
            return
        if event.key() == Qt.Key.Key_Escape:
            self.stop_playback()
            return
        super().keyPressEvent(event)

    def _show_shortcuts(self) -> None:
        rows = [
            ("Play / stop", "Space"),
            ("Stop and rewind", "Esc"),
            ("Undo / redo", "Ctrl + Z / Ctrl + Shift + Z"),
            ("Save song", "Ctrl + S"),
            ("Open song", "Ctrl + O"),
            ("Export audio", "Ctrl + E"),
            ("Erase a cell", "Right-click"),
            ("Paint a run of notes", "Click and drag"),
        ]
        body = "".join(
            f"<tr><td style='padding:3px 18px 3px 0'>{name}</td>"
            f"<td style='padding:3px 0;color:#ffc861'><b>{key}</b></td></tr>"
            for name, key in rows
        )
        QMessageBox.information(self, "Keyboard shortcuts", f"<table>{body}</table>")

    def _about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<b>{APP_NAME} — Music maker</b> v{VERSION}<br><br>"
            "A Song Maker-style beat studio built with Python and NumPy. "
            "Click the grid to place piano notes, bass and drums, audition "
            "instruments, then export WAV or MP3 — all offline.<br><br>"
            "Songs save as <code>.cmsong</code> in Documents / Codeman's Editor / "
            "songs.<br><br>"
            f"<span style='color:#ffc861'>{TAGLINE}</span>",
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if not self.maybe_save():
            event.ignore()
            return
        self.stop_playback()
        if self._preview_player is not None:
            self._preview_player.stop()
        super().closeEvent(event)