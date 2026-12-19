"""CapCut-style photo studio: filters, adjustments, crop, text and export."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QPainter,
    QPainterPath,
    QPixmap,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import APP_NAME, EXPORTS_DIR, TAGLINE, VERSION
from ..model import History, TextStyle
from ..photo import (
    ASPECTS,
    IMAGE_EXTS,
    PRESETS,
    PhotoState,
    PhotoText,
    cropped_size,
    framed_size,
    load_photo,
    oriented_size,
    preset_thumbnail,
    render_photo,
    save_photo,
)
from ..render import FONT_FAMILIES
from ..utils import clamp
from .icons import app_icon, brand_mark, make_icon
from .photo_export_dialog import PhotoExportDialog
from .qt_utils import pil_to_pixmap


IMAGE_FILTER = (
    "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff *.jp2 *.heic);;"
    "All files (*.*)"
)

ASPECT_LABELS = [
    ("Original aspect", "original"),
    ("Square · 1:1", "1:1"),
    ("Portrait · 4:5", "4:5"),
    ("Portrait · 2:3", "2:3"),
    ("Portrait · 3:4", "3:4"),
    ("Landscape · 3:2", "3:2"),
    ("Landscape · 4:3", "4:3"),
    ("Landscape · 5:4", "5:4"),
    ("Landscape · 16:9", "16:9"),
    ("Vertical · 9:16", "9:16"),
    ("Cinema · 21:9", "21:9"),
]


def _pct(value: float) -> str:
    return f"{int(round(value * 100))}%"


def _signed_pct(value: float) -> str:
    return f"{int(round(value * 100)):+d}%"


def _ev(value: float) -> str:
    return f"{value:+.2f} EV"


def _style_color_button(button: QPushButton, color: str) -> None:
    rgb = QColor(color)
    luminance = (0.299 * rgb.red() + 0.587 * rgb.green() + 0.114 * rgb.blue()) / 255.0
    text_color = "#101014" if luminance > 0.6 else "#ffffff"
    button.setStyleSheet(
        f"background: {color}; color: {text_color}; border: 1px solid #3a3a4b;"
        "border-radius: 6px; font-weight: 600;"
    )


class PhotoCanvas(QWidget):
    zoomChanged = Signal(float)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap: QPixmap | None = None
        self._empty = True
        self._zoom = 1.0
        self.setMinimumSize(420, 280)
        self.setToolTip("Scroll to zoom · double-click to fit")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_image(self, image: Image.Image) -> None:
        try:
            self._pixmap = pil_to_pixmap(image)
        except Exception:
            return
        self._empty = False
        self.update()

    def clear(self) -> None:
        self._pixmap = None
        self._empty = True
        self.update()

    @property
    def zoom(self) -> float:
        return self._zoom

    def set_zoom(self, zoom: float) -> None:
        zoom = clamp(float(zoom), 0.25, 4.0)
        if abs(zoom - self._zoom) < 1e-4:
            return
        self._zoom = zoom
        self.update()
        self.zoomChanged.emit(zoom)

    def wheelEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._pixmap is None:
            return
        steps = event.angleDelta().y() / 120.0
        if steps:
            self.set_zoom(self._zoom * (1.0 + 0.12 * steps))
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt override
        self.set_zoom(1.0)
        event.accept()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.fillRect(self.rect(), QColor("#050508"))

        if self._pixmap is not None:
            margin = 26
            avail_w = max(1, self.width() - margin * 2)
            avail_h = max(1, self.height() - margin * 2)
            fit = min(
                avail_w / max(1, self._pixmap.width()),
                avail_h / max(1, self._pixmap.height()),
            )
            scale = fit * self._zoom
            target = QSize(
                max(1, int(round(self._pixmap.width() * scale))),
                max(1, int(round(self._pixmap.height() * scale))),
            )
            scaled = self._pixmap.scaled(
                target,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2

            shadow = QColor(0, 0, 0, 90)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawRoundedRect(x - 6, y + 6, scaled.width() + 12, scaled.height() + 10, 6, 6)
            painter.drawPixmap(x, y, scaled)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QColor("#2c2c3b"))
            painter.drawRect(x - 1, y - 1, scaled.width() + 1, scaled.height() + 1)

        if self._empty:
            painter.setPen(QColor("#6f6f85"))
            font = self.font()
            font.setPointSize(11)
            painter.setFont(font)
            painter.drawText(
                self.rect().adjusted(0, 10, 0, 0),
                Qt.AlignmentFlag.AlignCenter,
                "Open a photo to start\nDrag an image anywhere onto this window",
            )
        painter.end()


class HistogramWidget(QWidget):
    """Compact live RGB histogram fed from the rendered preview."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._channels: list[list[int]] | None = None
        self.setFixedHeight(72)
        self.setMinimumWidth(180)
        self.setToolTip("RGB histogram of the current preview")

    def set_image(self, image: Image.Image) -> None:
        small = image.convert("RGB")
        small.thumbnail((320, 320), Image.LANCZOS)
        raw = small.histogram()
        self._channels = [raw[0:256], raw[256:512], raw[512:768]]
        self.update()

    def clear(self) -> None:
        if self._channels is None:
            return
        self._channels = None
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(1, 1, -1, -1)
        painter.fillRect(rect, QColor("#08080d"))
        painter.setPen(QColor("#262635"))
        painter.drawRect(rect)
        for share in (0.25, 0.5, 0.75):
            x = rect.left() + int(rect.width() * share)
            painter.setPen(QColor("#17171f"))
            painter.drawLine(x, rect.top() + 3, x, rect.bottom() - 3)

        painter.setPen(QColor("#55556b"))
        font = painter.font()
        font.setPointSize(7)
        painter.setFont(font)
        painter.drawText(rect.adjusted(7, 4, -6, 0), Qt.AlignmentFlag.AlignLeft, "RGB HISTOGRAM")

        if self._channels is not None:
            peak = max(1, max(max(channel) for channel in self._channels))
            plot = rect.adjusted(4, 16, -4, -4)
            colors = ("#ff6b7a", "#6ee7a0", "#6fa8ff")
            for channel, color in zip(self._channels, colors):
                path = QPainterPath()
                path.moveTo(plot.left(), plot.bottom())
                for index, count in enumerate(channel):
                    x = plot.left() + plot.width() * index / 255.0
                    y = plot.bottom() - plot.height() * (count / peak) ** 0.55
                    path.lineTo(x, y)
                path.lineTo(plot.right(), plot.bottom())
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(color))
                painter.setOpacity(0.16)
                painter.drawPath(path)
                painter.setOpacity(0.85)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QColor(color))
                painter.drawPath(path)
            painter.setOpacity(1.0)
        else:
            painter.setPen(QColor("#6f6f85"))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "No photo")
        painter.end()


class PhotoInspector(QWidget):
    editStarted = Signal(str)
    changed = Signal()
    structureChanged = Signal()
    addTextRequested = Signal()
    deleteTextRequested = Signal()
    duplicateTextRequested = Signal()
    textSelected = Signal(int)
    openRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.state: PhotoState | None = None
        self.selected_text = -1
        self._full_size = (0, 0)
        self._updating = False
        self._text_edit: QPlainTextEdit | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 0)
        root.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel("INSPECTOR")
        title.setObjectName("PanelTitle")
        self.kind_label = QLabel("PHOTO")
        self.kind_label.setObjectName("Muted")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.kind_label)
        root.addLayout(header)

        self.name_label = QLabel("No photo open")
        self.name_label.setStyleSheet("font-size: 13px; font-weight: 700; color: #f4f4fb;")
        root.addWidget(self.name_label)

        self.sub_label = QLabel("Open an image to begin")
        self.sub_label.setObjectName("Muted")
        self.sub_label.setWordWrap(True)
        root.addWidget(self.sub_label)
        root.addSpacing(4)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 4, 14)
        self.content_layout.setSpacing(10)
        self.content_layout.addStretch(1)
        self.scroll.setWidget(content)
        root.addWidget(self.scroll, 1)

    # -- scaffolding -------------------------------------------------------
    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            child = item.layout()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif child is not None:
                self._clear_layout(child)

    def _group(self, title: str) -> QVBoxLayout:
        box = QGroupBox(title)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(10, 16, 10, 10)
        layout.setSpacing(7)
        self.content_layout.insertWidget(self.content_layout.count() - 1, box)
        return layout

    def _caption(self, layout: QVBoxLayout, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        layout.addWidget(label)

    def _slider(
        self,
        layout: QVBoxLayout,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        fmt,
        key: str,
        apply,
        mark_preset: bool = True,
    ) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(72)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)
        if maximum > minimum:
            slider.setValue(int(round((value - minimum) / (maximum - minimum) * 1000)))
        readout = QLabel(fmt(value))
        readout.setObjectName("ValueLabel")
        readout.setFixedWidth(46)
        readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def handle(raw: int) -> None:
            if self._updating or self.state is None:
                return
            new_value = minimum + (maximum - minimum) * (raw / 1000.0)
            self.editStarted.emit(key)
            apply(new_value)
            if mark_preset:
                self.state.preset = ""
            readout.setText(fmt(new_value))
            self.changed.emit()

        slider.valueChanged.connect(handle)
        row.addWidget(name)
        row.addWidget(slider, 1)
        row.addWidget(readout)
        layout.addWidget(wrap)

    def _spin(
        self,
        layout: QVBoxLayout,
        label: str,
        value: int,
        minimum: int,
        maximum: int,
        suffix: str,
        key: str,
        apply,
    ) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(72)
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        spin.setValue(value)

        def handle(new_value: int) -> None:
            if self._updating or self.state is None:
                return
            self.editStarted.emit(key)
            apply(new_value)
            self.changed.emit()

        spin.valueChanged.connect(handle)
        row.addWidget(name)
        row.addWidget(spin, 1)
        layout.addWidget(wrap)

    def _combo(
        self,
        layout: QVBoxLayout,
        label: str,
        items: list[tuple[str, object]],
        current,
        key: str,
        apply,
        structure: bool = False,
    ) -> QComboBox:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(72)
        combo = QComboBox()
        for text, data in items:
            combo.addItem(text, data)
        index = combo.findData(current)
        if index >= 0:
            combo.setCurrentIndex(index)

        def handle(new_index: int) -> None:
            if self._updating or self.state is None:
                return
            self.editStarted.emit(key)
            apply(combo.itemData(new_index))
            if structure:
                self.structureChanged.emit()
            else:
                self.changed.emit()

        combo.currentIndexChanged.connect(handle)
        row.addWidget(name)
        row.addWidget(combo, 1)
        layout.addWidget(wrap)
        return combo

    def _color_row(self, layout: QVBoxLayout, label: str, color: str, key: str, apply) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(72)
        button = QPushButton(color.upper())
        button.setFixedHeight(24)
        _style_color_button(button, color)

        def pick() -> None:
            nonlocal color
            chosen = QColorDialog.getColor(QColor(color), self, "Pick a color")
            if not chosen.isValid():
                return
            hex_color = chosen.name(QColor.NameFormat.HexRgb).upper()
            color = hex_color
            self.editStarted.emit(key)
            apply(hex_color)
            _style_color_button(button, hex_color)
            button.setText(hex_color)
            self.changed.emit()

        button.clicked.connect(pick)
        row.addWidget(name)
        row.addWidget(button, 1)
        layout.addWidget(wrap)

    def _quiet_button(self, layout: QVBoxLayout, text: str, slot) -> None:
        button = QPushButton(text)
        button.setObjectName("Ghost")
        button.setFixedHeight(26)
        button.clicked.connect(slot)
        layout.addWidget(button)

    def focus_text_editor(self) -> None:
        if self._text_edit is not None:
            self._text_edit.setFocus()
            cursor = self._text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self._text_edit.setTextCursor(cursor)

    # -- public --------------------------------------------------------------
    def show_state(
        self, state: PhotoState, full_size: tuple[int, int], selected_text: int
    ) -> None:
        self._updating = True
        try:
            self.state = state
            self._full_size = full_size
            self.selected_text = selected_text
            self._text_edit = None
            self._clear_layout(self.content_layout)
            self.content_layout.addStretch(1)
            if not state.source:
                self.name_label.setText("No photo open")
                self.sub_label.setText("Open an image to begin")
                self._build_empty()
                return
            width, height = full_size
            self.name_label.setText(state.name or "Untitled photo")
            self.name_label.setToolTip(state.name)
            count = len(state.texts)
            self.sub_label.setText(
                f"{width} × {height} px · {count} text layer{'s' if count != 1 else ''}"
            )
            self._build_adjust()
            self._build_light()
            self._build_finish()
            self._build_transform()
            self._build_frame()
            self._build_text()
        finally:
            self._updating = False

    def refresh_header(self, state: PhotoState, full_size: tuple[int, int]) -> None:
        if state.source:
            width, height = full_size
            count = len(state.texts)
            self.sub_label.setText(
                f"{width} × {height} px · {count} text layer{'s' if count != 1 else ''}"
            )

    # -- sections --------------------------------------------------------------
    def _build_empty(self) -> None:
        layout = self._group("GET STARTED")
        self._caption(
            layout,
            "Open a photo or drop one anywhere on this window. "
            "All edits are non-destructive until you save.",
        )
        button = QPushButton("Open photo…")
        button.setObjectName("Primary")
        button.setIcon(make_icon("import", "#ffffff"))
        button.clicked.connect(self.openRequested.emit)
        layout.addWidget(button)

    def _build_adjust(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("ADJUST")
        self._slider(
            layout, "Brightness", state.brightness, 0.0, 2.0, _pct, "brightness",
            lambda v: setattr(state, "brightness", v),
        )
        self._slider(
            layout, "Contrast", state.contrast, 0.0, 2.0, _pct, "contrast",
            lambda v: setattr(state, "contrast", v),
        )
        self._slider(
            layout, "Saturation", state.saturation, 0.0, 2.0, _pct, "saturation",
            lambda v: setattr(state, "saturation", v),
        )
        self._slider(
            layout, "Warmth", state.warmth, -1.0, 1.0, _signed_pct, "warmth",
            lambda v: setattr(state, "warmth", v),
        )
        self._slider(
            layout, "Sharpness", state.sharpness, 0.0, 2.0, _pct, "sharpness",
            lambda v: setattr(state, "sharpness", v),
        )
        self._slider(
            layout, "Vignette", state.vignette, 0.0, 1.0, _pct, "vignette",
            lambda v: setattr(state, "vignette", v),
        )
        grayscale = QCheckBox("Black & white")
        grayscale.setChecked(state.grayscale)
        grayscale.toggled.connect(
            lambda checked: None
            if self._updating
            else (
                self.editStarted.emit("grayscale"),
                setattr(state, "grayscale", checked),
                setattr(state, "preset", ""),
                self.changed.emit(),
            )
        )
        layout.addWidget(grayscale)
        for attr, label, key, tip in (
            (
                "auto_levels",
                "Auto levels",
                "auto-levels",
                "Stretch contrast to the darkest and brightest pixels",
            ),
            (
                "auto_balance",
                "Auto white balance",
                "auto-balance",
                "Neutralize colour casts in one pass",
            ),
        ):
            toggle = QCheckBox(label)
            toggle.setChecked(bool(getattr(state, attr)))
            toggle.setToolTip(tip)
            toggle.toggled.connect(
                lambda checked, a=attr, k=key: None
                if self._updating
                else (
                    self.editStarted.emit(k),
                    setattr(state, a, checked),
                    setattr(state, "preset", ""),
                    self.changed.emit(),
                )
            )
            layout.addWidget(toggle)
        self._quiet_button(layout, "Reset adjustments", self._reset_adjustments)

    def _build_light(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("LIGHT")
        self._caption(
            layout,
            "Recover highlights and shadows, or shift the overall exposure.",
        )
        self._slider(
            layout, "Exposure", state.exposure, -2.0, 2.0, _ev, "exposure",
            lambda v: setattr(state, "exposure", v),
        )
        self._slider(
            layout, "Highlights", state.highlights, -1.0, 1.0, _signed_pct, "highlights",
            lambda v: setattr(state, "highlights", v),
        )
        self._slider(
            layout, "Shadows", state.shadows, -1.0, 1.0, _signed_pct, "shadows",
            lambda v: setattr(state, "shadows", v),
        )
        self._slider(
            layout, "Tint", state.tint, -1.0, 1.0, _signed_pct, "tint",
            lambda v: setattr(state, "tint", v),
        )

    def _build_finish(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("FINISH")
        self._caption(
            layout,
            "Add midtone punch, soften the blacks, or lay film grain over the photo.",
        )
        self._slider(
            layout, "Clarity", state.clarity, 0.0, 1.0, _pct, "clarity",
            lambda v: setattr(state, "clarity", v),
        )
        self._slider(
            layout, "Fade", state.fade, 0.0, 1.0, _pct, "fade",
            lambda v: setattr(state, "fade", v),
        )
        self._slider(
            layout, "Grain", state.grain, 0.0, 1.0, _pct, "grain",
            lambda v: setattr(state, "grain", v),
        )

    def _build_frame(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("FRAME")
        self._caption(
            layout,
            "Add a clean border around the photo. Width is relative to the short edge.",
        )
        self._slider(
            layout, "Width", state.frame, 0.0, 0.15,
            lambda v: f"{v * 100:.0f}%", "frame",
            lambda v: setattr(state, "frame", v),
            mark_preset=False,
        )
        self._color_row(
            layout, "Color", state.frame_color, "frame-color",
            lambda v: setattr(state, "frame_color", v),
        )
        self._quiet_button(layout, "Reset frame", self._reset_frame)

    def _reset_frame(self) -> None:
        if self.state is None:
            return
        self.editStarted.emit("reset-frame")
        self.state.reset_frame()
        self.structureChanged.emit()

    def _build_transform(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("TRANSFORM")

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        for icon_name, tooltip, key, action in (
            ("rotate_left", "Rotate left 90°", "rotate-left", -90),
            ("rotate_right", "Rotate right 90°", "rotate-right", 90),
            ("flip_h", "Flip horizontally", "flip-h", None),
            ("flip_v", "Flip vertically", "flip-v", None),
        ):
            button = QToolButton()
            button.setIcon(make_icon(icon_name, "#d6d6e4"))
            button.setIconSize(QSize(18, 18))
            button.setFixedSize(34, 30)
            button.setToolTip(tooltip)
            if action is None:
                if key == "flip-h":
                    button.clicked.connect(lambda: self._flip("flip_h", "flip-h"))
                else:
                    button.clicked.connect(lambda: self._flip("flip_v", "flip-v"))
            else:
                button.clicked.connect(
                    lambda _=False, step=action, k=key: self._rotate(step, k)
                )
            buttons.addWidget(button)
        buttons.addStretch(1)
        layout.addLayout(buttons)

        self._combo(
            layout,
            "Aspect",
            ASPECT_LABELS,
            state.aspect,
            "aspect",
            lambda value: setattr(state, "aspect", value),
            structure=True,
        )
        self._caption(
            layout,
            "Crop focus — slides the crop window when a fixed aspect is chosen.",
        )
        self._slider(
            layout, "Crop X", state.crop_x, 0.0, 1.0, _pct, "crop-x",
            lambda v: setattr(state, "crop_x", v),
            mark_preset=False,
        )
        self._slider(
            layout, "Crop Y", state.crop_y, 0.0, 1.0, _pct, "crop-y",
            lambda v: setattr(state, "crop_y", v),
            mark_preset=False,
        )
        self._quiet_button(layout, "Reset transform", self._reset_transform)

    def _rotate(self, step: int, key: str) -> None:
        if self.state is None:
            return
        self.editStarted.emit(key)
        self.state.rotation = (self.state.rotation + step) % 360
        self.structureChanged.emit()

    def _flip(self, attr: str, key: str) -> None:
        if self.state is None:
            return
        self.editStarted.emit(key)
        setattr(self.state, attr, not getattr(self.state, attr))
        self.structureChanged.emit()

    def _reset_adjustments(self) -> None:
        if self.state is None:
            return
        self.editStarted.emit("reset-adjust")
        self.state.reset_adjustments()
        self.structureChanged.emit()

    def _reset_transform(self) -> None:
        if self.state is None:
            return
        self.editStarted.emit("reset-transform")
        self.state.reset_transform()
        self.structureChanged.emit()

    def _build_text(self) -> None:
        state = self.state
        assert state is not None
        layout = self._group("TEXT")

        top = QHBoxLayout()
        top.setSpacing(6)
        if state.texts:
            combo = QComboBox()
            for index in range(len(state.texts)):
                combo.addItem(f"Text {index + 1}", index)
            if 0 <= self.selected_text < len(state.texts):
                combo.setCurrentIndex(self.selected_text)
            combo.currentIndexChanged.connect(
                lambda index: None
                if self._updating
                else self.textSelected.emit(int(index))
            )
            top.addWidget(combo, 1)

            add = QToolButton()
            add.setIcon(make_icon("plus", "#d6d6e4"))
            add.setIconSize(QSize(15, 15))
            add.setFixedSize(28, 26)
            add.setToolTip("Add another text layer")
            add.clicked.connect(self.addTextRequested.emit)
            top.addWidget(add)

            duplicate = QToolButton()
            duplicate.setIcon(make_icon("copy", "#d6d6e4"))
            duplicate.setIconSize(QSize(15, 15))
            duplicate.setFixedSize(28, 26)
            duplicate.setToolTip("Duplicate this text layer (Ctrl+D)")
            duplicate.clicked.connect(self.duplicateTextRequested.emit)
            top.addWidget(duplicate)

            remove = QToolButton()
            remove.setIcon(make_icon("delete", "#d6d6e4"))
            remove.setIconSize(QSize(15, 15))
            remove.setFixedSize(28, 26)
            remove.setToolTip("Delete this text layer")
            remove.clicked.connect(self.deleteTextRequested.emit)
            top.addWidget(remove)
        else:
            self._caption(
                layout,
                "No text yet. Add a caption, title or watermark — "
                "it is baked into the saved image.",
            )
        layout.addLayout(top)

        if not state.texts:
            add_button = QPushButton("Add text")
            add_button.setObjectName("Ghost")
            add_button.setIcon(make_icon("text", "#c9c9da"))
            add_button.setIconSize(QSize(15, 15))
            add_button.clicked.connect(self.addTextRequested.emit)
            layout.addWidget(add_button)
            return

        if not (0 <= self.selected_text < len(state.texts)):
            return
        item = state.texts[self.selected_text]
        style = item.style
        key = f"text-{self.selected_text}"

        editor = QPlainTextEdit()
        editor.setPlainText(style.text)
        editor.setPlaceholderText("Your text here")
        editor.setFixedHeight(62)
        editor.setTabChangesFocus(True)
        editor.textChanged.connect(
            lambda: None
            if self._updating
            else (
                self.editStarted.emit(f"{key}-content"),
                setattr(style, "text", editor.toPlainText()),
                self.changed.emit(),
            )
        )
        layout.addWidget(editor)
        self._text_edit = editor

        font_row = QWidget()
        font_layout = QHBoxLayout(font_row)
        font_layout.setContentsMargins(0, 0, 0, 0)
        font_layout.setSpacing(6)
        font_caption = QLabel("Font")
        font_caption.setObjectName("SectionLabel")
        font_caption.setFixedWidth(72)
        font_combo = QComboBox()
        for family in FONT_FAMILIES:
            font_combo.addItem(family, family)
        index = font_combo.findData(style.font)
        if index >= 0:
            font_combo.setCurrentIndex(index)
        font_combo.currentIndexChanged.connect(
            lambda i: None
            if self._updating
            else (
                self.editStarted.emit(f"{key}-font"),
                setattr(style, "font", font_combo.itemData(i)),
                self.changed.emit(),
            )
        )
        font_layout.addWidget(font_caption)
        font_layout.addWidget(font_combo, 1)

        for attr, label in (("bold", "B"), ("italic", "I")):
            toggle = QToolButton()
            toggle.setText(label)
            toggle.setCheckable(True)
            toggle.setChecked(bool(getattr(style, attr)))
            toggle.setFixedSize(26, 26)
            toggle.setToolTip("Bold" if attr == "bold" else "Italic")
            font_weight = "font-weight:800;" if attr == "bold" else "font-style:italic;"
            toggle.setStyleSheet(f"QToolButton{{{font_weight}font-size:12px;}}")
            toggle.toggled.connect(
                lambda checked, a=attr: None
                if self._updating
                else (
                    self.editStarted.emit(f"{key}-{a}"),
                    setattr(style, a, checked),
                    self.changed.emit(),
                )
            )
            font_layout.addWidget(toggle)
        layout.addWidget(font_row)

        self._spin(
            layout, "Size", style.size, 8, 600, " px", f"{key}-size",
            lambda v: setattr(style, "size", v),
        )
        self._color_row(
            layout, "Color", style.color, f"{key}-color",
            lambda v: setattr(style, "color", v),
        )
        self._combo(
            layout, "Align", [("Left", "left"), ("Center", "center"), ("Right", "right")],
            style.align, f"{key}-align", lambda v: setattr(style, "align", v),
        )
        self._spin(
            layout, "Outline", style.stroke_width, 0, 40, " px", f"{key}-outline",
            lambda v: setattr(style, "stroke_width", v),
        )
        self._color_row(
            layout, "Edge", style.stroke_color, f"{key}-stroke-color",
            lambda v: setattr(style, "stroke_color", v),
        )
        shadow = QCheckBox("Drop shadow")
        shadow.setChecked(style.shadow)
        shadow.toggled.connect(
            lambda checked: None
            if self._updating
            else (
                self.editStarted.emit(f"{key}-shadow"),
                setattr(style, "shadow", checked),
                self.changed.emit(),
            )
        )
        layout.addWidget(shadow)

        self._slider(
            layout, "Opacity", item.opacity, 0.0, 1.0, _pct, f"{key}-opacity",
            lambda v: setattr(item, "opacity", v),
            mark_preset=False,
        )
        self._slider(
            layout, "Position X", style.x, 0.0, 1.0, _pct, f"{key}-x",
            lambda v: setattr(style, "x", v),
            mark_preset=False,
        )
        self._slider(
            layout, "Position Y", style.y, 0.0, 1.0, _pct, f"{key}-y",
            lambda v: setattr(style, "y", v),
            mark_preset=False,
        )


class PhotoEditorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.state = PhotoState()
        self._source: Image.Image | None = None
        self._source_small: Image.Image | None = None
        self._placeholder: Image.Image | None = None
        self.selected_text = -1
        self._dirty = False
        self._updating_filter = False
        self._zoom_lock = False
        self._compare = False
        self._last_dir = Path.home() / "Pictures"
        if not self._last_dir.exists():
            self._last_dir = Path.home()
        self.history = History()

        self.setWindowTitle(f"{APP_NAME} — Photo studio")
        self.setWindowIcon(app_icon())
        self.setAcceptDrops(True)
        self.setMinimumSize(1100, 720)
        self.resize(1360, 880)

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._render)

        self._build_ui()
        self._connect_signals()
        self._build_filter_icons()
        self._refresh_inspector()
        self._update_history_buttons()
        self._update_title()
        self.show_status("Photo studio ready · open or drop an image")

        QApplication.instance().installEventFilter(self)
        QTimer.singleShot(0, self.canvas.setFocus)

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

        self.filters_frame = QFrame()
        self.filters_frame.setObjectName("Panel")
        filters_layout = QVBoxLayout(self.filters_frame)
        filters_layout.setContentsMargins(14, 12, 14, 12)
        filters_layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("FILTERS")
        title.setObjectName("PanelTitle")
        self.filters_count = QLabel(f"{len(PRESETS)} looks")
        self.filters_count.setObjectName("Muted")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.filters_count)
        filters_layout.addLayout(header)

        caption = QLabel("One-tap looks. Sliders fine-tune below.")
        caption.setObjectName("Muted")
        caption.setWordWrap(True)
        filters_layout.addWidget(caption)

        self.filter_list = QListWidget()
        self.filter_list.setViewMode(QListView.ViewMode.IconMode)
        self.filter_list.setResizeMode(QListView.ResizeMode.Adjust)
        self.filter_list.setMovement(QListView.Movement.Static)
        self.filter_list.setIconSize(QSize(52, 52))
        self.filter_list.setGridSize(QSize(84, 84))
        self.filter_list.setWordWrap(True)
        self.filter_list.setSpacing(2)
        self.filter_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        filters_layout.addWidget(self.filter_list, 1)

        hint = QLabel("Presets overwrite the manual sliders. Undo brings them back.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        filters_layout.addWidget(hint)

        preview_frame = QFrame()
        preview_frame.setObjectName("PreviewFrame")
        preview_layout = QVBoxLayout(preview_frame)
        preview_layout.setContentsMargins(12, 12, 12, 10)
        preview_layout.setSpacing(8)

        self.canvas = PhotoCanvas()
        preview_layout.addWidget(self.canvas, 1)

        self.histogram = HistogramWidget()
        preview_layout.addWidget(self.histogram)

        controls = QHBoxLayout()
        controls.setContentsMargins(4, 0, 4, 0)
        controls.setSpacing(8)
        self.size_label = QLabel("No photo")
        self.size_label.setObjectName("Muted")
        controls.addWidget(self.size_label)
        controls.addStretch(1)

        self.before_button = QPushButton("Before")
        self.before_button.setObjectName("Ghost")
        self.before_button.setCheckable(True)
        self.before_button.setFixedHeight(24)
        self.before_button.setToolTip("Show the original photo without edits (\\)")
        self.before_button.setEnabled(False)
        self.before_button.toggled.connect(self._set_compare)
        controls.addWidget(self.before_button)

        self.zoom_slider = QSlider(Qt.Orientation.Horizontal)
        self.zoom_slider.setRange(25, 400)
        self.zoom_slider.setValue(100)
        self.zoom_slider.setFixedWidth(120)
        self.zoom_slider.setToolTip("Zoom")
        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("Timecode")
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        fit_button = QToolButton()
        fit_button.setIcon(make_icon("fit", "#d6d6e4"))
        fit_button.setIconSize(QSize(16, 16))
        fit_button.setFixedSize(28, 28)
        fit_button.setToolTip("Fit to view (double-click the canvas)")
        fit_button.clicked.connect(lambda: self.canvas.set_zoom(1.0))

        controls.addWidget(self.zoom_slider)
        controls.addWidget(self.zoom_label)
        controls.addWidget(fit_button)
        preview_layout.addLayout(controls)

        self.inspector = PhotoInspector()
        inspector_frame = QFrame()
        inspector_frame.setObjectName("Panel")
        inspector_layout = QVBoxLayout(inspector_frame)
        inspector_layout.setContentsMargins(0, 0, 0, 0)
        inspector_layout.addWidget(self.inspector)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(8)
        self.filters_frame.setMinimumWidth(215)
        self.filters_frame.setMaximumWidth(300)
        preview_frame.setMinimumWidth(520)
        inspector_frame.setMinimumWidth(330)
        self.splitter.addWidget(self.filters_frame)
        self.splitter.addWidget(preview_frame)
        self.splitter.addWidget(inspector_frame)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([240, 880, 360])

        body_layout.addWidget(self.splitter, 1)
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
        brand_sub = QLabel("PHOTO STUDIO")
        brand_sub.setObjectName("BrandSub")
        brand.addWidget(brand_name)
        brand.addWidget(brand_sub)

        layout.addWidget(mark)
        layout.addLayout(brand)
        layout.addSpacing(22)

        self.project_label = QLabel("No photo")
        self.project_label.setObjectName("ProjectName")
        layout.addWidget(self.project_label)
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
        open_button.setToolTip("Open a photo (Ctrl+O)")
        open_button.clicked.connect(lambda: self.open_image())
        layout.addWidget(open_button)

        text_button = QPushButton("Text")
        text_button.setObjectName("Ghost")
        text_button.setIcon(make_icon("text", "#c9c9da"))
        text_button.setIconSize(QSize(15, 15))
        text_button.setToolTip("Add a text layer (Ctrl+T)")
        text_button.clicked.connect(self.add_text)
        layout.addWidget(text_button)

        menu_button = QToolButton()
        menu_button.setText("···")
        menu_button.setObjectName("MenuDots")
        menu_button.setToolTip("Photo menu")
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self._build_menu(menu_button))
        layout.addWidget(menu_button)

        self.save_button = QPushButton("Save image")
        self.save_button.setObjectName("Primary")
        self.save_button.setIcon(make_icon("export", "#ffffff"))
        self.save_button.setIconSize(QSize(14, 14))
        self.save_button.setToolTip("Save the edited image (Ctrl+S)")
        self.save_button.clicked.connect(self.save_image)
        self.save_button.setEnabled(False)
        layout.addWidget(self.save_button)
        return bar

    def _build_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.addAction("Open image…\tCtrl+O", lambda: self.open_image())
        menu.addAction("Save image…\tCtrl+S", self.save_image)
        menu.addSeparator()
        menu.addAction("Reset all edits", self.reset_all)
        menu.addAction("Keyboard shortcuts", self._show_shortcuts)
        menu.addSeparator()
        menu.addAction("Open exports folder", self._open_exports)
        menu.addAction("Switch to video editor", self.open_video_editor)
        menu.addAction("Switch to music creator", self.open_music_editor)
        menu.addSeparator()
        menu.addAction(f"About {APP_NAME}", self._about)
        return menu

    def _top_tool(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#c9c9da"))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _connect_signals(self) -> None:
        self.inspector.editStarted.connect(self.push_undo)
        self.inspector.changed.connect(self._on_state_changed)
        self.inspector.structureChanged.connect(self._on_structure_changed)
        self.inspector.addTextRequested.connect(self.add_text)
        self.inspector.deleteTextRequested.connect(self.delete_text)
        self.inspector.duplicateTextRequested.connect(self.duplicate_text)
        self.inspector.textSelected.connect(self.select_text)
        self.inspector.openRequested.connect(lambda: self.open_image())

        self.filter_list.currentItemChanged.connect(self._on_filter_selected)
        self.canvas.zoomChanged.connect(self._on_canvas_zoom)
        self.zoom_slider.valueChanged.connect(self._on_zoom_slider)

    # -- helpers -------------------------------------------------------------
    def show_status(self, message: str) -> None:
        self.status_label.setText(message)

    def _full_output_size(self) -> tuple[int, int]:
        if self._source is None:
            return (0, 0)
        cropped = cropped_size(self._source.size, self.state.aspect)
        return framed_size(oriented_size(self.state, cropped), self.state.frame)

    def _update_size_label(self) -> None:
        if self._source is None:
            self.size_label.setText("No photo")
            return
        width, height = self._full_output_size()
        self.size_label.setText(f"{width} × {height} px · {int(round(self.canvas.zoom * 100))}%")

    def _on_canvas_zoom(self, zoom: float) -> None:
        self._zoom_lock = True
        try:
            self.zoom_slider.setValue(int(round(zoom * 100)))
            self.zoom_label.setText(f"{int(round(zoom * 100))}%")
            self._update_size_label()
        finally:
            self._zoom_lock = False

    def _on_zoom_slider(self, value: int) -> None:
        if self._zoom_lock:
            return
        self.canvas.set_zoom(value / 100.0)

    def _set_compare(self, checked: bool) -> None:
        if checked and self._source is None:
            self.before_button.setChecked(False)
            return
        self._compare = bool(checked)
        self.show_status("Showing the original photo" if self._compare else "Showing edits")
        self._request_render()

    def _update_title(self) -> None:
        name = self.state.name if self.state.source else "No photo"
        marker = " *" if self._dirty else ""
        self.project_label.setText(f"{name}{marker}")
        self.setWindowTitle(f"{name}{marker} — {APP_NAME} · Photo")

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.history.can_undo)
        self.redo_button.setEnabled(self.history.can_redo)

    def _placeholder_image(self) -> Image.Image:
        if self._placeholder is None:
            width, height = 360, 260
            image = Image.new("RGB", (width, height))
            draw = ImageDraw.Draw(image)
            for y in range(height):
                t = y / max(1, height - 1)
                draw.line(
                    (0, y, width, y),
                    fill=(
                        int(34 + 46 * (1 - t)),
                        int(30 + 36 * (1 - t)),
                        int(48 + 60 * (1 - t)),
                    ),
                )
            draw.ellipse((238, 42, 304, 108), fill=(240, 214, 150))
            draw.polygon([(0, 196), (112, 118), (206, 196)], fill=(38, 48, 74))
            draw.polygon([(118, 210), (232, 132), (330, 210)], fill=(28, 38, 62))
            draw.rectangle((0, 210, width, height), fill=(20, 24, 38))
            self._placeholder = image
        return self._placeholder

    def _filter_source(self) -> Image.Image:
        return self._source_small or self._placeholder_image()

    # -- filters -------------------------------------------------------------
    def _build_filter_icons(self) -> None:
        source = self._filter_source()
        self._updating_filter = True
        try:
            self.filter_list.clear()
            for name in PRESETS:
                thumb = preset_thumbnail(self.state, source, name, 96)
                item = QListWidgetItem(QIcon(pil_to_pixmap(thumb)), name)
                item.setData(Qt.ItemDataRole.UserRole, name)
                item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
                item.setToolTip(f"{name} look")
                self.filter_list.addItem(item)
            self._sync_filter_list()
        finally:
            self._updating_filter = False
        self.filters_count.setText(f"{len(PRESETS)} looks")

    def _sync_filter_list(self) -> None:
        self._updating_filter = True
        try:
            current = self.state.preset if self.state.preset in PRESETS else ""
            target = -1
            if current:
                for row in range(self.filter_list.count()):
                    item = self.filter_list.item(row)
                    if item.data(Qt.ItemDataRole.UserRole) == current:
                        target = row
                        break
            if target >= 0:
                self.filter_list.setCurrentRow(target)
            else:
                self.filter_list.setCurrentRow(-1)
                self.filter_list.clearSelection()
        finally:
            self._updating_filter = False

    def _on_filter_selected(self, current: QListWidgetItem | None, previous) -> None:
        if self._updating_filter or current is None:
            return
        name = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(name, str) or name not in PRESETS:
            return
        if not self.state.source:
            self.show_status("Open a photo first")
            self._sync_filter_list()
            return
        self.push_undo("preset")
        self.state.apply_preset(name)
        self._dirty = True
        self._refresh_inspector()
        self._refresh_header()
        self._request_render()
        self._update_title()
        self._update_history_buttons()
        self.show_status(f"Filter · {name}")

    # -- state plumbing -------------------------------------------------------
    def push_undo(self, key: str | None = None) -> None:
        if self.history.push(self.state.to_dict(), key):
            self._update_history_buttons()

    def _on_state_changed(self) -> None:
        self._dirty = True
        self._update_title()
        self._sync_filter_list()
        self._refresh_header()
        self._update_history_buttons()
        self._request_render()

    def _on_structure_changed(self) -> None:
        self._dirty = True
        self._refresh_inspector()
        self._on_state_changed()

    def _refresh_header(self) -> None:
        if self.state.source and self.inspector.state is self.state:
            self.inspector.refresh_header(self.state, self._full_output_size())

    def _refresh_inspector(self) -> None:
        self.inspector.show_state(self.state, self._full_output_size(), self.selected_text)
        self._sync_filter_list()

    def _update_history(self) -> None:
        self._dirty = True
        if self.selected_text >= len(self.state.texts):
            self.selected_text = len(self.state.texts) - 1
        self._refresh_inspector()
        self._on_state_changed()
        self._update_history_buttons()

    def undo(self) -> None:
        state = self.history.undo(self.state.to_dict())
        if state is None:
            return
        self.state = PhotoState.from_dict(state)
        self._update_history()
        self.show_status("Undo")

    def redo(self) -> None:
        state = self.history.redo(self.state.to_dict())
        if state is None:
            return
        self.state = PhotoState.from_dict(state)
        self._update_history()
        self.show_status("Redo")

    def reset_all(self) -> None:
        if not self.state.source:
            return
        self.push_undo("reset-all")
        preserved_source = self.state.source
        preserved_name = self.state.name
        self.state = PhotoState(source=preserved_source, name=preserved_name)
        self.selected_text = -1
        self._update_history()
        self.show_status("All edits reset")

    # -- text layers ----------------------------------------------------------
    def add_text(self) -> None:
        if not self.state.source:
            self.show_status("Open a photo first")
            return
        self.push_undo("add-text")
        width, height = self._full_output_size()
        base = max(18, int(min(width, height) * 0.09))
        style = TextStyle(
            text="Your text here",
            font="Arial",
            size=base,
            color="#FFFFFF",
            bold=True,
            stroke_color="#000000",
            stroke_width=0,
            shadow=True,
            align="center",
            x=0.5,
            y=0.82,
        )
        self.state.texts.append(PhotoText(style=style, opacity=1.0))
        self.selected_text = len(self.state.texts) - 1
        self._update_history()
        self.show_status("Text added · type in the inspector")
        QTimer.singleShot(0, self.inspector.focus_text_editor)

    def delete_text(self) -> None:
        if not (0 <= self.selected_text < len(self.state.texts)):
            return
        self.push_undo("delete-text")
        self.state.texts.pop(self.selected_text)
        self.selected_text = min(self.selected_text, len(self.state.texts) - 1)
        self._update_history()
        self.show_status("Text layer deleted")

    def duplicate_text(self) -> None:
        if not (0 <= self.selected_text < len(self.state.texts)):
            self.show_status("Select a text layer to duplicate")
            return
        self.push_undo("duplicate-text")
        original = self.state.texts[self.selected_text]
        copy = PhotoText.from_dict(original.to_dict())
        copy.style.x = clamp(copy.style.x + 0.04, 0.0, 1.0)
        copy.style.y = clamp(copy.style.y + 0.04, 0.0, 1.0)
        self.state.texts.append(copy)
        self.selected_text = len(self.state.texts) - 1
        self._update_history()
        self.show_status("Text layer duplicated")

    def select_text(self, index: int) -> None:
        self.selected_text = index if 0 <= index < len(self.state.texts) else -1
        self._refresh_inspector()

    # -- image io --------------------------------------------------------------
    def _confirm_discard(self) -> bool:
        if not (self._dirty and self.state.has_edits()):
            return True
        answer = QMessageBox.question(
            self,
            "Discard edits?",
            "You have unsaved edits to this photo.\n\nDiscard them?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return answer == QMessageBox.StandardButton.Yes

    def open_image(self, path: str | Path | None = None) -> None:
        if path is None:
            start = self._last_dir if self._last_dir.exists() else Path.home()
            path, _ = QFileDialog.getOpenFileName(
                self, "Open photo", str(start), IMAGE_FILTER
            )
            if not path:
                return
        target = Path(path)
        if target.suffix.lower() not in IMAGE_EXTS:
            QMessageBox.warning(
                self,
                "Open photo",
                f"“{target.name}” is not a supported image.\n\n"
                "Try PNG, JPG, WEBP, BMP, GIF, TIFF or HEIC.",
            )
            return
        if not self._confirm_discard():
            return
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            source = load_photo(target)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Open photo", f"Could not open this image:\n{exc}")
            return
        QApplication.restoreOverrideCursor()

        self._source = source
        small = source.copy()
        small.thumbnail((360, 360), Image.LANCZOS)
        self._source_small = small
        self.state = PhotoState(source=str(target), name=target.stem)
        self.selected_text = -1
        self.history.clear()
        self._dirty = False
        self._compare = False
        self.before_button.setChecked(False)
        self.before_button.setEnabled(True)
        self._last_dir = target.parent
        self.save_button.setEnabled(True)
        self.canvas.set_zoom(1.0)
        self._build_filter_icons()
        self._refresh_inspector()
        self._request_render()
        self._update_title()
        self._update_history_buttons()
        self.show_status(f"Opened {target.name} · {source.width} × {source.height} px")

    def save_image(self) -> None:
        if self._source is None:
            self.show_status("Open a photo first")
            QMessageBox.information(
                self, "Save image", "Open a photo before saving an edited image."
            )
            return
        width, height = self._full_output_size()
        dialog = PhotoExportDialog(self.state.name or "photo", width, height, self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        target, fmt, quality, edge = dialog.result_settings()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            image = render_photo(self.state, self._source, max_dim=edge)
            save_photo(image, target, fmt, quality)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Save image", f"Could not save the image:\n{exc}")
            return
        QApplication.restoreOverrideCursor()
        self._dirty = False
        self._update_title()
        self.show_status(f"Saved · {target.name}")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle("Image saved")
        box.setText("Your edited image has been saved.")
        box.setInformativeText(str(target))
        open_button = box.addButton("Show in folder", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target.parent)))

    # -- rendering ---------------------------------------------------------------
    def _request_render(self) -> None:
        self._render_timer.start(45)

    def _render(self) -> None:
        if self._source is None:
            self.canvas.clear()
            self.histogram.clear()
            self._update_size_label()
            return
        try:
            preview = render_photo(
                self.state, self._source, max_dim=1280, show_edits=not self._compare
            )
        except Exception as exc:  # noqa: BLE001 - surfaced in the status bar
            self.show_status(f"Render failed: {exc}")
            return
        self.canvas.set_image(preview)
        self.histogram.set_image(preview)
        self._update_size_label()

    # -- chrome actions --------------------------------------------------------
    def _open_exports(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(EXPORTS_DIR)))

    def open_video_editor(self) -> None:
        from .main_window import MainWindow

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

    def open_music_editor(self) -> None:
        from .music_window import MusicEditorWindow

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

    def _show_shortcuts(self) -> None:
        rows = [
            ("Undo / redo", "Ctrl + Z / Ctrl + Shift + Z"),
            ("Open image", "Ctrl + O"),
            ("Save image", "Ctrl + S"),
            ("Add text layer", "Ctrl + T"),
            ("Delete selected text", "Del"),
            ("Deselect text", "Esc"),
            ("Zoom canvas", "Scroll wheel"),
            ("Fit canvas", "Double-click / 0"),
            ("Compare original", "\\"),
            ("Confirm preset", "Click a filter tile"),
        ]
        body = "".join(
            f"<tr><td style='padding:3px 18px 3px 0'>{name}</td>"
            f"<td style='padding:3px 0;color:#c8bdff'><b>{key}</b></td></tr>"
            for name, key in rows
        )
        QMessageBox.information(self, "Keyboard shortcuts", f"<table>{body}</table>")

    def _about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"<b>{APP_NAME} — Photo studio</b> v{VERSION}<br><br>"
            "A standalone, CapCut-style photo editor built with Python and Pillow. "
            "Filters, adjustments, crop, text layers and full-resolution PNG/JPEG "
            "export, all offline.<br><br>"
            f"<span style='color:#9d8cff'>{TAGLINE}</span>",
        )

    # -- drag & drop -------------------------------------------------------------
    def dragEnterEvent(self, event) -> None:  # noqa: N802 - Qt override
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS:
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event) -> None:  # noqa: N802 - Qt override
        images = [
            Path(url.toLocalFile())
            for url in event.mimeData().urls()
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in IMAGE_EXTS
        ]
        if images:
            event.acceptProposedAction()
            self.open_image(images[0])

    # -- keyboard -----------------------------------------------------------------
    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt override
        if event.type() == QEvent.Type.KeyPress:
            if not self.isActiveWindow():
                return False
            modal = QApplication.activeModalWidget()
            if modal is not None and modal is not self:
                return False
            if QApplication.activePopupWidget() is not None:
                return False
            if self._handle_key(event):
                return True
        return super().eventFilter(watched, event)

    def _is_text_input(self) -> bool:
        widget = QApplication.focusWidget()
        return isinstance(
            widget,
            (QLineEdit, QPlainTextEdit, QTextEdit, QAbstractSpinBox, QComboBox),
        )

    def _handle_key(self, event) -> bool:
        key = event.key()
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        typing = self._is_text_input()

        if typing:
            if not ctrl:
                return False
            if key not in (Qt.Key.Key_S, Qt.Key.Key_O):
                return False

        if ctrl:
            if key == Qt.Key.Key_Z:
                self.redo() if shift else self.undo()
                return True
            if key == Qt.Key.Key_Y:
                self.redo()
                return True
            if key == Qt.Key.Key_S:
                self.save_image()
                return True
            if key == Qt.Key.Key_O:
                self.open_image()
                return True
            if key == Qt.Key.Key_T:
                self.add_text()
                return True
            if key == Qt.Key.Key_D:
                self.duplicate_text()
                return True
            if key == Qt.Key.Key_E:
                self.save_image()
                return True
            return False

        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_text()
            return True
        if key == Qt.Key.Key_Escape:
            self.select_text(-1)
            self.canvas.setFocus()
            return True
        if key == Qt.Key.Key_0:
            self.canvas.set_zoom(1.0)
            return True
        if key == Qt.Key.Key_Backslash:
            if not self.before_button.isEnabled():
                return False
            self.before_button.toggle()
            return True
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.canvas.set_zoom(self.canvas.zoom * 1.15)
            return True
        if key == Qt.Key.Key_Minus:
            self.canvas.set_zoom(self.canvas.zoom / 1.15)
            return True
        return False

    # -- close ---------------------------------------------------------------------
    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if self._dirty and self.state.has_edits():
            answer = QMessageBox.question(
                self,
                "Close photo?",
                "You have unsaved edits.\n\nClose without saving an image?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        QApplication.instance().removeEventFilter(self)
        event.accept()