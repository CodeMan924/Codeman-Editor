"""Right-hand property inspector for clips and project settings."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QMessageBox,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..config import MIN_CLIP_DURATION
from .. import animations as anim_lib
from .. import tts
from ..model import (
    Clip,
    Project,
    TextStyle,
    Track,
    clip_max_duration,
    default_filters,
)
from ..render import FONT_FAMILIES
from ..utils import clamp, fmt_duration
from .pos_grid import PosGridWidget


def _percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def _degrees(value: float) -> str:
    return f"{value:.0f}°"


def _signed_percent(value: float) -> str:
    return f"{value * 100:+.0f}%"


def _voice_rate_label(value: int) -> str:
    return "Normal" if value == 0 else f"{value:+d}"


# One-tap colour looks shared by clips and the project grade.
LOOKS: dict[str, dict[str, float | bool]] = {
    "Vivid": {
        "brightness": 1.03,
        "contrast": 1.12,
        "saturation": 1.35,
        "warmth": 0.0,
        "sharpness": 1.08,
        "vignette": 0.0,
        "grayscale": False,
    },
    "Warm": {
        "brightness": 1.03,
        "contrast": 1.0,
        "saturation": 1.08,
        "warmth": 0.28,
        "sharpness": 1.0,
        "vignette": 0.0,
        "grayscale": False,
    },
    "Cool": {
        "brightness": 1.0,
        "contrast": 1.05,
        "saturation": 1.03,
        "warmth": -0.30,
        "sharpness": 1.0,
        "vignette": 0.0,
        "grayscale": False,
    },
    "Noir": {
        "brightness": 0.95,
        "contrast": 1.40,
        "saturation": 1.0,
        "warmth": 0.0,
        "sharpness": 1.0,
        "grayscale": True,
        "vignette": 0.35,
    },
    "Vintage": {
        "brightness": 1.02,
        "contrast": 0.90,
        "saturation": 0.82,
        "warmth": 0.16,
        "sharpness": 1.0,
        "vignette": 0.28,
        "grayscale": False,
    },
    "Cinematic": {
        "brightness": 1.0,
        "contrast": 1.08,
        "saturation": 0.94,
        "warmth": 0.06,
        "sharpness": 1.05,
        "vignette": 0.22,
        "grayscale": False,
    },
}


class Inspector(QWidget):
    editStarted = Signal(str)
    changed = Signal()
    voiceoverRequested = Signal(str)
    voiceSampleRequested = Signal(str, int, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.project: Project | None = None
        self.track: Track | None = None
        self.clip: Clip | None = None
        self._updating = False
        self._text_edit: QPlainTextEdit | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(6)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        title = QLabel("INSPECTOR")
        title.setObjectName("PanelTitle")
        self.kind_label = QLabel("PROJECT")
        self.kind_label.setObjectName("Muted")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.kind_label)
        root.addLayout(header)

        self.title_label = QLabel("Project settings")
        self.title_label.setStyleSheet("font-size: 14px; font-weight: 700; color: #f2f2fa;")
        root.addWidget(self.title_label)
        self.sub_label = QLabel("")
        self.sub_label.setObjectName("Muted")
        self.sub_label.setWordWrap(True)
        root.addWidget(self.sub_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(0, 6, 6, 8)
        self.content_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

    # -- public API --------------------------------------------------------
    def set_selection(
        self, project: Project, track: Track | None, clip: Clip | None
    ) -> None:
        self.project = project
        self.track = track
        self.clip = clip
        self._rebuild()

    def refresh(self) -> None:
        if self.project is None:
            return
        scroll_pos = self.scroll.verticalScrollBar().value()
        if self.clip is not None:
            found = self.project.find_clip(self.clip.id)
            if found:
                self.track, self.clip = found
            else:
                self.clip = None
                self.track = None
        self._rebuild()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(scroll_pos))

    def focus_text_field(self) -> None:
        if self._text_edit is not None:
            self._text_edit.setFocus()
            cursor = self._text_edit.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.End)
            self._text_edit.setTextCursor(cursor)

    # -- building ----------------------------------------------------------
    def _rebuild(self) -> None:
        if self.project is None:
            return
        self._updating = True
        try:
            self._clear_layout(self.content_layout)
            self._text_edit = None
            if self.clip is None:
                self._build_project()
            else:
                self._build_clip()
            self.content_layout.addStretch(1)
        finally:
            self._updating = False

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
        self.content_layout.addWidget(box)
        return layout

    def _slider(
        self,
        layout: QVBoxLayout,
        label: str,
        value: float,
        minimum: float,
        maximum: float,
        key: str,
        apply,
        fmt=_percent,
    ) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(70)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)
        if maximum > minimum:
            slider.setValue(int(round((value - minimum) / (maximum - minimum) * 1000)))
        readout = QLabel(fmt(value))
        readout.setObjectName("ValueLabel")
        readout.setFixedWidth(48)
        readout.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        def handle(raw: int) -> None:
            if self._updating:
                return
            new_value = minimum + (maximum - minimum) * (raw / 1000.0)
            self.editStarted.emit(key)
            readout.setText(fmt(new_value))
            apply(new_value)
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
        value: float,
        minimum: float,
        maximum: float,
        step: float,
        key: str,
        apply,
        suffix: str = "",
        decimals: int = 2,
    ) -> QDoubleSpinBox:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(70)
        spin = QDoubleSpinBox()
        spin.setRange(minimum, maximum)
        spin.setSingleStep(step)
        spin.setDecimals(decimals)
        spin.setSuffix(suffix)
        spin.setKeyboardTracking(False)
        spin.setValue(value)
        spin.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.UpDownArrows)

        def handle(new_value: float) -> None:
            if self._updating:
                return
            self.editStarted.emit(key)
            apply(new_value)
            self.changed.emit()

        spin.valueChanged.connect(handle)
        row.addWidget(name)
        row.addWidget(spin, 1)
        layout.addWidget(wrap)
        return spin

    def _checkbox(
        self, layout: QVBoxLayout, label: str, checked: bool, key: str, apply
    ) -> None:
        box = QCheckBox(label)
        box.setChecked(checked)
        box.toggled.connect(
            lambda state: (
                None
                if self._updating
                else (self.editStarted.emit(key), apply(state), self.changed.emit())
            )
        )
        layout.addWidget(box)

    def _color_row(
        self, layout: QVBoxLayout, label: str, color: str, key: str, apply
    ) -> None:
        wrap = QWidget()
        row = QHBoxLayout(wrap)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = QLabel(label)
        name.setObjectName("SectionLabel")
        name.setFixedWidth(70)
        button = QPushButton(color.upper())
        button.setFixedHeight(24)
        self._style_color_button(button, color)

        def pick() -> None:
            nonlocal color
            chosen = QColorDialog.getColor(QColor(color), self, "Pick a color")
            if not chosen.isValid():
                return
            hex_color = chosen.name(QColor.NameFormat.HexRgb).upper()
            color = hex_color
            self.editStarted.emit(key)
            apply(hex_color)
            self._style_color_button(button, hex_color)
            button.setText(hex_color)
            self.changed.emit()

        button.clicked.connect(pick)
        row.addWidget(name)
        row.addWidget(button, 1)
        layout.addWidget(wrap)

    def _style_color_button(self, button: QPushButton, color: str) -> None:
        rgb = QColor(color)
        luminance = (0.299 * rgb.red() + 0.587 * rgb.green() + 0.114 * rgb.blue()) / 255.0
        text_color = "#101014" if luminance > 0.6 else "#ffffff"
        button.setStyleSheet(
            f"background: {color}; color: {text_color}; border: 1px solid #3a3a4b;"
            "border-radius: 6px; font-weight: 600;"
        )

    # -- project -----------------------------------------------------------
    def _build_project(self) -> None:
        project = self.project
        assert project is not None
        self.kind_label.setText("PROJECT")
        self.title_label.setText(project.name)
        clip_count = sum(len(track.clips) for track in project.tracks)
        self.sub_label.setText(
            f"{project.width}×{project.height} · {project.fps} fps\n"
            f"{len(project.media)} media · {clip_count} clips · {fmt_duration(project.duration)}"
        )

        layout = self._group("PROJECT")

        name_row = QWidget()
        name_layout = QHBoxLayout(name_row)
        name_layout.setContentsMargins(0, 0, 0, 0)
        name_layout.setSpacing(8)
        name_caption = QLabel("Name")
        name_caption.setObjectName("SectionLabel")
        name_caption.setFixedWidth(70)
        name_edit = QLineEdit(project.name)
        name_layout.addWidget(name_caption)
        name_layout.addWidget(name_edit, 1)
        layout.addWidget(name_row)

        def commit_name() -> None:
            if self._updating:
                return
            text = name_edit.text().strip()
            if not text:
                name_edit.setText(project.name)
                return
            if text == project.name:
                return
            self.editStarted.emit("project-name")
            project.name = text
            self.changed.emit()

        name_edit.editingFinished.connect(commit_name)

        resolution_row = QWidget()
        resolution_layout = QHBoxLayout(resolution_row)
        resolution_layout.setContentsMargins(0, 0, 0, 0)
        resolution_layout.setSpacing(8)
        resolution_caption = QLabel("Canvas")
        resolution_caption.setObjectName("SectionLabel")
        resolution_caption.setFixedWidth(70)
        resolution_combo = QComboBox()
        presets = [
            ("1920 × 1080 (landscape)", (1920, 1080)),
            ("1080 × 1920 (vertical)", (1080, 1920)),
            ("1080 × 1080 (square)", (1080, 1080)),
            ("1280 × 720", (1280, 720)),
            ("2560 × 1440", (2560, 1440)),
            ("3840 × 2160", (3840, 2160)),
        ]
        current = (project.width, project.height)
        selected_index = 0
        for index, (label, size) in enumerate(presets):
            resolution_combo.addItem(label, size)
            if size == current:
                selected_index = index
        if all(size != current for _, size in presets):
            resolution_combo.addItem(
                f"Custom · {project.width} × {project.height}", current
            )
            selected_index = resolution_combo.count() - 1
        resolution_combo.setCurrentIndex(selected_index)
        resolution_combo.currentIndexChanged.connect(
            lambda index: self._on_resolution(index, resolution_combo)
        )
        resolution_layout.addWidget(resolution_caption)
        resolution_layout.addWidget(resolution_combo, 1)
        layout.addWidget(resolution_row)

        fps_row = QWidget()
        fps_layout = QHBoxLayout(fps_row)
        fps_layout.setContentsMargins(0, 0, 0, 0)
        fps_layout.setSpacing(8)
        fps_caption = QLabel("Frame rate")
        fps_caption.setObjectName("SectionLabel")
        fps_caption.setFixedWidth(70)
        fps_combo = QComboBox()
        rates = [24, 25, 30, 50, 60]
        if project.fps not in rates:
            rates.append(project.fps)
            rates.sort()
        for rate in rates:
            fps_combo.addItem(f"{rate} fps", rate)
        fps_combo.setCurrentIndex(rates.index(project.fps))
        fps_combo.currentIndexChanged.connect(
            lambda index: self._on_fps(index, fps_combo)
        )
        fps_layout.addWidget(fps_caption)
        fps_layout.addWidget(fps_combo, 1)
        layout.addWidget(fps_row)

        self._color_row(
            layout,
            "Background",
            project.background,
            "project-background",
            lambda value: setattr(project, "background", value),
        )

        grade = project.grade
        grade_layout = self._group("COLOR GRADE")

        scope_row = QWidget()
        scope_layout = QHBoxLayout(scope_row)
        scope_layout.setContentsMargins(0, 0, 0, 0)
        scope_layout.setSpacing(8)
        scope_caption = QLabel("Apply to")
        scope_caption.setObjectName("SectionLabel")
        scope_caption.setFixedWidth(70)
        scope_combo = QComboBox()
        scope_combo.addItem("Full video", "full")
        scope_combo.addItem("Part of video", "range")
        scope_combo.setCurrentIndex(max(0, scope_combo.findData(grade.scope)))
        scope_combo.currentIndexChanged.connect(
            lambda index: self._on_grade_scope(index, scope_combo)
        )
        scope_layout.addWidget(scope_caption)
        scope_layout.addWidget(scope_combo, 1)
        grade_layout.addWidget(scope_row)

        if grade.scope == "range":
            self._spin(
                grade_layout, "From", grade.start, 0.0, 36000.0, 0.1,
                "grade-from",
                lambda value: self._set_grade_range(project, start=value),
                suffix=" s",
            )
            end_value = grade.end if grade.end > 0.0 else project.duration
            self._spin(
                grade_layout, "To", end_value, 0.0, 36000.0, 0.1,
                "grade-to",
                lambda value: self._set_grade_range(project, end=value),
                suffix=" s",
            )
            hint = QLabel("Part-video effects play from From to To.")
            hint.setObjectName("Muted")
            hint.setWordWrap(True)
            grade_layout.addWidget(hint)

        self._look_grid(
            grade_layout,
            lambda name, values: self._apply_grade_look(project, name, values),
        )

        self._slider(
            grade_layout, "Brightness", grade.brightness, 0.0, 2.0,
            "grade-brightness",
            lambda value: setattr(project.grade, "brightness", value),
        )
        self._slider(
            grade_layout, "Contrast", grade.contrast, 0.0, 2.0,
            "grade-contrast",
            lambda value: setattr(project.grade, "contrast", value),
        )
        self._slider(
            grade_layout, "Saturation", grade.saturation, 0.0, 2.0,
            "grade-saturation",
            lambda value: setattr(project.grade, "saturation", value),
        )
        self._slider(
            grade_layout, "Warmth", grade.warmth, -1.0, 1.0,
            "grade-warmth",
            lambda value: setattr(project.grade, "warmth", value),
            fmt=_signed_percent,
        )
        self._slider(
            grade_layout, "Sharpness", grade.sharpness, 0.0, 2.0,
            "grade-sharpness",
            lambda value: setattr(project.grade, "sharpness", value),
        )
        self._slider(
            grade_layout, "Vignette", grade.vignette, 0.0, 1.0,
            "grade-vignette",
            lambda value: setattr(project.grade, "vignette", value),
        )
        self._checkbox(
            grade_layout,
            "Black & white",
            grade.grayscale,
            "grade-grayscale",
            lambda state: setattr(project.grade, "grayscale", state),
        )
        reset_grade = QPushButton("Reset adjustments")
        reset_grade.setObjectName("Small")
        reset_grade.clicked.connect(lambda: self._reset_grade(project))
        grade_layout.addWidget(reset_grade)

        stats = QLabel(
            f"Duration {fmt_duration(project.duration)} · "
            f"{clip_count} clip{'s' if clip_count != 1 else ''}"
        )
        stats.setObjectName("Muted")
        layout.addWidget(stats)

    def _on_resolution(self, index: int, combo: QComboBox) -> None:
        if self._updating or self.project is None:
            return
        data = combo.itemData(index)
        if not isinstance(data, (tuple, list)) or len(data) != 2:
            return
        width, height = data
        if (width, height) == (self.project.width, self.project.height):
            return
        self.editStarted.emit("project-resolution")
        self.project.width = int(width)
        self.project.height = int(height)
        self.changed.emit()

    def _on_fps(self, index: int, combo: QComboBox) -> None:
        if self._updating or self.project is None:
            return
        data = combo.itemData(index)
        try:
            fps = int(data)
        except (TypeError, ValueError):
            return
        if fps == self.project.fps:
            return
        self.editStarted.emit("project-fps")
        self.project.fps = fps
        self.changed.emit()

    def _on_grade_scope(self, index: int, combo: QComboBox) -> None:
        if self._updating or self.project is None:
            return
        scope = combo.itemData(index)
        if not isinstance(scope, str) or scope == self.project.grade.scope:
            return
        self.editStarted.emit("grade-scope")
        self.project.grade.scope = scope
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    def _set_grade_range(
        self,
        project: Project,
        start: float | None = None,
        end: float | None = None,
    ) -> None:
        grade = project.grade
        if start is not None:
            grade.start = max(0.0, float(start))
        if end is not None:
            grade.end = max(0.0, float(end))
        if grade.end > 0.0 and grade.end <= grade.start:
            grade.end = 0.0

    def _reset_grade(self, project: Project) -> None:
        self.editStarted.emit("grade-reset")
        project.grade.reset()
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    def _look_grid(self, layout: QVBoxLayout, apply) -> None:
        caption = QLabel("One-tap looks")
        caption.setObjectName("Muted")
        caption.setWordWrap(True)
        layout.addWidget(caption)
        grid = QGridLayout()
        grid.setSpacing(6)
        for index, (name, values) in enumerate(LOOKS.items()):
            button = QPushButton(name)
            button.setObjectName("Small")
            button.setFixedHeight(26)
            button.setToolTip(f"Apply the {name} colour look")
            button.clicked.connect(
                lambda _=False, n=name, v=values: apply(n, v)
            )
            grid.addWidget(button, index // 3, index % 3)
        layout.addLayout(grid)

    def _apply_clip_look(
        self, clip: Clip, name: str, values: dict[str, float | bool]
    ) -> None:
        if self._updating:
            return
        self.editStarted.emit(f"clip-look-{clip.id}-{name}")
        for key, value in values.items():
            clip.filters[key] = value
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    def _apply_grade_look(
        self, project: Project, name: str, values: dict[str, float | bool]
    ) -> None:
        if self._updating:
            return
        self.editStarted.emit(f"grade-look-{name}")
        for key, value in values.items():
            setattr(project.grade, key, value)
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    def _text_templates(self) -> dict[str, dict[str, object]]:
        height = max(240, self.project.height if self.project is not None else 1080)
        return {
            "Title": {
                "size": max(28, int(height * 0.085)),
                "bold": True,
                "italic": False,
                "color": "#FFFFFF",
                "stroke_color": "#000000",
                "stroke_width": max(2, int(height * 0.004)),
                "shadow": True,
                "align": "center",
                "x": 0.5,
                "y": 0.16,
            },
            "Subtitle": {
                "size": max(22, int(height * 0.05)),
                "bold": True,
                "italic": False,
                "color": "#FFFFFF",
                "stroke_color": "#000000",
                "stroke_width": 2,
                "shadow": True,
                "align": "center",
                "x": 0.5,
                "y": 0.84,
            },
            "Caption": {
                "size": max(16, int(height * 0.034)),
                "bold": False,
                "italic": False,
                "color": "#FFFFFF",
                "stroke_color": "#000000",
                "stroke_width": 0,
                "shadow": True,
                "align": "center",
                "x": 0.5,
                "y": 0.9,
            },
            "Quote": {
                "size": max(22, int(height * 0.055)),
                "bold": False,
                "italic": True,
                "color": "#FFFFFF",
                "stroke_color": "#000000",
                "stroke_width": 0,
                "shadow": True,
                "align": "center",
                "x": 0.5,
                "y": 0.5,
            },
        }

    def _apply_text_template(
        self,
        clip: Clip,
        style: TextStyle,
        name: str,
        values: dict[str, object],
    ) -> None:
        if self._updating:
            return
        self.editStarted.emit(f"text-template-{clip.id}-{name}")
        for key, value in values.items():
            setattr(style, key, value)
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    # -- clip --------------------------------------------------------------
    def _build_clip(self) -> None:
        clip = self.clip
        project = self.project
        track = self.track
        assert clip is not None and project is not None and track is not None
        media = project.media.get(clip.media_id or "")

        if clip.kind == "text" and clip.text is None:
            clip.text = TextStyle()

        self.kind_label.setText(f"{clip.kind.upper()} CLIP")
        if clip.kind == "text" and clip.text:
            first_line = next((line for line in clip.text.text.split("\n") if line.strip()), "Text")
            display_name = first_line
        elif media is not None:
            display_name = media.name
        else:
            display_name = clip.name or "Clip"
        self.title_label.setText(display_name)
        self.title_label.setToolTip(display_name)
        self.sub_label.setText(
            f"{fmt_duration(clip.start)} → {fmt_duration(clip.end)} · "
            f"{fmt_duration(clip.duration)} long"
        )
        if track.locked:
            self.sub_label.setText(self.sub_label.text() + "\nTrack is locked")

        timing = self._group("TIMING")
        self._spin(
            timing,
            "Start",
            clip.start,
            0.0,
            36000.0,
            0.1,
            f"clip-start-{clip.id}",
            lambda value: self._set_start(clip, track, value),
            suffix=" s",
        )
        self._spin(
            timing,
            "Duration",
            clip.duration,
            MIN_CLIP_DURATION,
            36000.0,
            0.1,
            f"clip-duration-{clip.id}",
            lambda value: self._set_duration(clip, track, value),
            suffix=" s",
        )
        if clip.kind in ("video", "audio"):
            self._spin(
                timing,
                "Speed",
                clip.speed,
                0.1,
                4.0,
                0.05,
                f"clip-speed-{clip.id}",
                lambda value: self._set_speed(clip, track, value),
                suffix=" ×",
            )
        if clip.is_visual:
            self._spin(
                timing,
                "Fade in",
                float(clip.filters.get("fade_in", 0.0) or 0.0),
                0.0,
                10.0,
                0.1,
                f"clip-fade-in-{clip.id}",
                lambda value: self._set_filter(clip, "fade_in", value),
                suffix=" s",
            )
            self._spin(
                timing,
                "Fade out",
                float(clip.filters.get("fade_out", 0.0) or 0.0),
                0.0,
                10.0,
                0.1,
                f"clip-fade-out-{clip.id}",
                lambda value: self._set_filter(clip, "fade_out", value),
                suffix=" s",
            )

        if media is not None and media.missing:
            warning = QLabel("The source file is missing. Clips will show “Media offline”.")
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #ff8a94; font-size: 11px; padding: 2px 4px;")
            timing.addWidget(warning)

        if clip.kind in ("video", "image"):
            transform = self._group("TRANSFORM")
            self._slider(
                transform, "Opacity", clip.opacity, 0.0, 1.0,
                f"clip-opacity-{clip.id}",
                lambda value: setattr(clip, "opacity", value),
            )
            self._slider(
                transform, "Scale", clip.scale, 0.1, 3.0,
                f"clip-scale-{clip.id}",
                lambda value: setattr(clip, "scale", value),
            )
            self._slider(
                transform, "Position X", clip.pos_x, -1.0, 1.0,
                f"clip-x-{clip.id}",
                lambda value: setattr(clip, "pos_x", value),
            )
            self._slider(
                transform, "Position Y", clip.pos_y, -1.0, 1.0,
                f"clip-y-{clip.id}",
                lambda value: setattr(clip, "pos_y", value),
            )
            self._slider(
                transform, "Rotation", clip.rotation, -180.0, 180.0,
                f"clip-rotation-{clip.id}",
                lambda value: setattr(clip, "rotation", value),
                fmt=_degrees,
            )
            self._checkbox(
                transform,
                "Fill frame (crop to fit)",
                clip.fill,
                f"clip-fill-{clip.id}",
                lambda state: setattr(clip, "fill", state),
            )
            flips = QHBoxLayout()
            flips.setSpacing(14)
            flip_h = QCheckBox("Flip horizontal")
            flip_h.setChecked(clip.flip_h)
            flip_v = QCheckBox("Flip vertical")
            flip_v.setChecked(clip.flip_v)

            def set_flip(field: str, key: str, state: bool) -> None:
                if self._updating:
                    return
                self.editStarted.emit(key)
                setattr(clip, field, state)
                self.changed.emit()

            flip_h.toggled.connect(
                lambda state: set_flip("flip_h", f"clip-flip-h-{clip.id}", state)
            )
            flip_v.toggled.connect(
                lambda state: set_flip("flip_v", f"clip-flip-v-{clip.id}", state)
            )
            flips.addWidget(flip_h)
            flips.addWidget(flip_v)
            flips.addStretch(1)
            transform.addLayout(flips)

            motion = self._group("MOTION")
            motion_row = QWidget()
            motion_layout = QHBoxLayout(motion_row)
            motion_layout.setContentsMargins(0, 0, 0, 0)
            motion_layout.setSpacing(8)
            motion_caption = QLabel("Animation")
            motion_caption.setObjectName("SectionLabel")
            motion_caption.setFixedWidth(70)
            motion_combo = QComboBox()
            motion_combo.addItem("None", "none")
            for anim_name, preset in anim_lib.installed_animations(force=True).items():
                motion_combo.addItem(anim_lib.display_name(preset), f"anim:{anim_name}")
                motion_combo.setItemData(
                    motion_combo.count() - 1,
                    f"{anim_lib.role_label(preset.role)} motion · "
                    f"{anim_lib.direction_label(preset.direction)} · "
                    f"{preset.summary()}\n{preset.description}".strip(),
                    Qt.ItemDataRole.ToolTipRole,
                )
            current_motion = getattr(clip, "animation", "none")
            motion_index = motion_combo.findData(current_motion)
            if motion_index < 0 and current_motion.startswith("anim:"):
                motion_combo.addItem(f"{current_motion[5:]} (missing)", current_motion)
                motion_index = motion_combo.count() - 1
            motion_combo.setCurrentIndex(max(0, motion_index))

            def set_motion(index: int) -> None:
                if self._updating:
                    return
                self.editStarted.emit(f"clip-anim-{clip.id}")
                clip.animation = str(motion_combo.itemData(index))
                clip.anim_pos = []
                clip.anim_direction = "auto"
                self.changed.emit()
                QTimer.singleShot(0, self.refresh)

            motion_combo.currentIndexChanged.connect(set_motion)
            motion_layout.addWidget(motion_caption)
            motion_layout.addWidget(motion_combo, 1)
            motion.addWidget(motion_row)
            motion_preset = anim_lib.resolve(getattr(clip, "animation", "none"))
            if motion_preset is not None:
                self._build_pos_section(motion, clip, motion_preset)
            self._build_authors_hint(motion)

        if clip.kind in ("video", "image"):
            adjust = self._group("ADJUST")
            filters = clip.filters
            self._look_grid(
                adjust,
                lambda name, values: self._apply_clip_look(clip, name, values),
            )
            self._slider(
                adjust, "Brightness", float(filters.get("brightness", 1.0)), 0.0, 2.0,
                f"clip-brightness-{clip.id}",
                lambda value: self._set_filter(clip, "brightness", value),
            )
            self._slider(
                adjust, "Contrast", float(filters.get("contrast", 1.0)), 0.0, 2.0,
                f"clip-contrast-{clip.id}",
                lambda value: self._set_filter(clip, "contrast", value),
            )
            self._slider(
                adjust, "Saturation", float(filters.get("saturation", 1.0)), 0.0, 2.0,
                f"clip-saturation-{clip.id}",
                lambda value: self._set_filter(clip, "saturation", value),
            )
            self._slider(
                adjust, "Warmth", float(filters.get("warmth", 0.0)), -1.0, 1.0,
                f"clip-warmth-{clip.id}",
                lambda value: self._set_filter(clip, "warmth", value),
                fmt=_signed_percent,
            )
            self._slider(
                adjust, "Sharpness", float(filters.get("sharpness", 1.0)), 0.0, 2.0,
                f"clip-sharpness-{clip.id}",
                lambda value: self._set_filter(clip, "sharpness", value),
            )
            self._slider(
                adjust, "Blur", float(filters.get("blur", 0.0)), 0.0, 20.0,
                f"clip-blur-{clip.id}",
                lambda value: self._set_filter(clip, "blur", value),
                fmt=lambda value: f"{value:.1f}px",
            )
            self._slider(
                adjust, "Vignette", float(filters.get("vignette", 0.0)), 0.0, 1.0,
                f"clip-vignette-{clip.id}",
                lambda value: self._set_filter(clip, "vignette", value),
            )
            self._checkbox(
                adjust,
                "Black & white",
                bool(filters.get("grayscale", False)),
                f"clip-grayscale-{clip.id}",
                lambda state: self._set_filter(clip, "grayscale", state),
            )
            reset = QPushButton("Reset adjustments")
            reset.setObjectName("Small")
            reset.clicked.connect(lambda: self._reset_filters(clip))
            adjust.addWidget(reset)

        if clip.kind == "text" and clip.text is not None:
            self._build_text_section(clip)

        if clip.kind == "audio" or (media is not None and media.has_audio and clip.kind == "video"):
            audio = self._group("AUDIO")
            if clip.kind == "audio":
                self._spin(
                    audio,
                    "Fade in",
                    float(clip.filters.get("fade_in", 0.0) or 0.0),
                    0.0,
                    30.0,
                    0.1,
                    f"clip-audio-fade-in-{clip.id}",
                    lambda value: self._set_filter(clip, "fade_in", value),
                    suffix=" s",
                )
                self._spin(
                    audio,
                    "Fade out",
                    float(clip.filters.get("fade_out", 0.0) or 0.0),
                    0.0,
                    30.0,
                    0.1,
                    f"clip-audio-fade-out-{clip.id}",
                    lambda value: self._set_filter(clip, "fade_out", value),
                    suffix=" s",
                )
            self._slider(
                audio, "Volume", clip.volume, 0.0, 2.0,
                f"clip-volume-{clip.id}",
                lambda value: setattr(clip, "volume", value),
            )
            note = QLabel("Audio plays in the preview and is mixed into the exported MP4.")
            note.setObjectName("Muted")
            note.setWordWrap(True)
            audio.addWidget(note)

    def _set_start(self, clip: Clip, track: Track, value: float) -> None:
        clip.start = max(0.0, float(value))
        track.sort()

    def _set_duration(self, clip: Clip, track: Track, value: float) -> None:
        assert self.project is not None
        limit = min(36000.0, clip_max_duration(self.project, clip))
        clip.duration = clamp(float(value), MIN_CLIP_DURATION, limit)
        track.sort()

    def _set_speed(self, clip: Clip, track: Track, value: float) -> None:
        assert self.project is not None
        new_speed = clamp(float(value), 0.1, 4.0)
        if abs(new_speed - clip.speed) < 1e-4:
            return
        source_length = clip.duration * clip.speed
        clip.speed = new_speed
        limit = min(36000.0, clip_max_duration(self.project, clip))
        clip.duration = clamp(source_length / new_speed, MIN_CLIP_DURATION, limit)
        track.sort()

    def _set_filter(self, clip: Clip, key: str, value) -> None:
        clip.filters[key] = value

    def _reset_filters(self, clip: Clip) -> None:
        self.editStarted.emit(f"clip-reset-{clip.id}")
        clip.filters = default_filters()
        self.changed.emit()
        QTimer.singleShot(0, self.refresh)

    def _build_pos_section(
        self, layout: QVBoxLayout, clip: Clip, preset: anim_lib.Animation
    ) -> None:
        head = QHBoxLayout()
        caption = QLabel("Pos grid")
        caption.setObjectName("SectionLabel")
        caption.setToolTip(
            "Columns are time; rows are position along the chosen direction. "
            "Click or drag to place the motion point; right-click clears a column."
        )
        info = QLabel(f"{anim_lib.role_label(preset.role)} · {preset.summary()}")
        info.setObjectName("Muted")
        info.setStyleSheet("font-size: 9px; color: #7d7d92;")
        head.addWidget(caption)
        head.addStretch(1)
        head.addWidget(info)
        layout.addLayout(head)

        chosen = getattr(clip, "anim_direction", "auto")
        if chosen not in ("auto", *anim_lib.DIRECTIONS):
            chosen = "auto"
        effective = preset.direction if chosen == "auto" else chosen

        direction_row = QWidget()
        direction_layout = QHBoxLayout(direction_row)
        direction_layout.setContentsMargins(0, 0, 0, 0)
        direction_layout.setSpacing(8)
        direction_caption = QLabel("Direction")
        direction_caption.setObjectName("SectionLabel")
        direction_caption.setFixedWidth(70)
        direction_combo = QComboBox()
        direction_combo.addItem("Use animation", "auto")
        for key in anim_lib.DIRECTIONS:
            direction_combo.addItem(anim_lib.direction_label(key), key)
        direction_combo.setToolTip(
            "Run this clip's Pos-grid path up/down or horizontally left → right "
            "or right → left"
        )
        direction_index = direction_combo.findData(chosen)
        direction_combo.setCurrentIndex(max(0, direction_index))
        direction_layout.addWidget(direction_caption)
        direction_layout.addWidget(direction_combo, 1)
        layout.addWidget(direction_row)

        values = list(clip.anim_pos) if clip.anim_pos else list(preset.pos)
        cell = min(18, max(9, 300 // max(1, preset.cols)))
        grid = PosGridWidget(
            preset, values=values, cell=cell, direction=effective
        )
        grid.setToolTip(
            "Pos grid — columns are time, rows run along the chosen direction. "
            "Click or drag to map the motion; right-click clears a column."
        )
        key = f"animpos-{clip.id}"
        grid.aboutToChange.connect(lambda: self.editStarted.emit(key))

        def on_direction(index: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"animdir-{clip.id}")
            chosen_direction = str(direction_combo.itemData(index))
            clip.anim_direction = chosen_direction
            resolved = (
                preset.direction if chosen_direction == "auto" else chosen_direction
            )
            grid.set_direction(resolved)
            self.changed.emit()

        direction_combo.currentIndexChanged.connect(on_direction)

        def on_grid() -> None:
            if self._updating:
                return
            clip.anim_pos = grid.values()
            self.changed.emit()

        grid.changed.connect(on_grid)
        layout.addWidget(grid, 0, Qt.AlignmentFlag.AlignHCenter)

        foot = QHBoxLayout()
        hint = QLabel("Click / drag · right-click clears")
        hint.setObjectName("Muted")
        hint.setStyleSheet("font-size: 9px; color: #6f6f85;")
        reset = QPushButton("Use preset grid")
        reset.setObjectName("Small")
        reset.setFixedHeight(24)
        reset.setEnabled(bool(clip.anim_pos))
        reset.setToolTip("Drop this clip's custom grid and follow the installed animation")

        def reset_grid() -> None:
            if self._updating:
                return
            self.editStarted.emit(key)
            clip.anim_pos = []
            self.changed.emit()
            QTimer.singleShot(0, self.refresh)

        reset.clicked.connect(reset_grid)
        foot.addWidget(hint, 1)
        foot.addWidget(reset)
        layout.addLayout(foot)

    def _build_authors_hint(self, layout: QVBoxLayout) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        hint = QLabel("Want a new intro or ending? Build it in Editor Authors.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 9px; color: #6f6f85;")
        button = QPushButton("Editor Authors…")
        button.setObjectName("Small")
        button.setFixedHeight(24)
        button.setToolTip("Open the separate animation authoring program")
        button.clicked.connect(self._open_authors)
        row.addWidget(hint, 1)
        row.addWidget(button)
        layout.addLayout(row)

    def _open_authors(self) -> None:
        try:
            from ..author_app import launch_author_program
        except Exception as exc:
            QMessageBox.warning(self, "Editor Authors", str(exc))
            return
        if not launch_author_program():
            QMessageBox.warning(
                self,
                "Editor Authors",
                "Editor Authors could not be started. Run authors.py from the "
                "project folder instead.",
            )
        else:
            QTimer.singleShot(2500, self.refresh)

    def _build_text_section(self, clip: Clip) -> None:
        assert clip.text is not None
        style = clip.text
        layout = self._group("TEXT")

        style_caption = QLabel("Quick styles")
        style_caption.setObjectName("Muted")
        style_caption.setWordWrap(True)
        layout.addWidget(style_caption)
        templates = self._text_templates()
        template_grid = QGridLayout()
        template_grid.setSpacing(6)
        for index, (name, values) in enumerate(templates.items()):
            button = QPushButton(name)
            button.setObjectName("Small")
            button.setFixedHeight(26)
            button.setToolTip(f"Apply the {name} text style")
            button.clicked.connect(
                lambda _=False, n=name, v=values: self._apply_text_template(
                    clip, style, n, v
                )
            )
            template_grid.addWidget(button, index // 2, index % 2)
        layout.addLayout(template_grid)

        self._text_edit = QPlainTextEdit()
        self._text_edit.setPlainText(style.text)
        self._text_edit.setMaximumHeight(78)
        self._text_edit.setTabChangesFocus(True)
        layout.addWidget(self._text_edit)

        def on_text() -> None:
            if self._updating or self._text_edit is None:
                return
            self.editStarted.emit(f"text-content-{clip.id}")
            style.text = self._text_edit.toPlainText()
            self.changed.emit()

        self._text_edit.textChanged.connect(on_text)

        row = QHBoxLayout()
        row.setSpacing(8)
        font_combo = QComboBox()
        for family in FONT_FAMILIES:
            font_combo.addItem(family)
        if style.font not in FONT_FAMILIES:
            font_combo.addItem(style.font)
        font_combo.setCurrentText(style.font)

        def set_font(name: str) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-font-{clip.id}")
            style.font = name
            self.changed.emit()

        font_combo.currentTextChanged.connect(set_font)
        row.addWidget(font_combo, 1)
        bold = QCheckBox("Bold")
        bold.setChecked(style.bold)
        italic = QCheckBox("Italic")
        italic.setChecked(style.italic)

        def set_bold(state: bool) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-bold-{clip.id}")
            style.bold = state
            self.changed.emit()

        def set_italic(state: bool) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-italic-{clip.id}")
            style.italic = state
            self.changed.emit()

        bold.toggled.connect(set_bold)
        italic.toggled.connect(set_italic)
        row.addWidget(bold)
        row.addWidget(italic)
        layout.addLayout(row)

        size_row = QWidget()
        size_layout = QHBoxLayout(size_row)
        size_layout.setContentsMargins(0, 0, 0, 0)
        size_layout.setSpacing(8)
        size_caption = QLabel("Size")
        size_caption.setObjectName("SectionLabel")
        size_caption.setFixedWidth(70)
        size_spin = QSpinBox()
        size_spin.setRange(8, 400)
        size_spin.setValue(int(style.size))
        size_spin.setSuffix(" px")
        size_spin.setKeyboardTracking(False)

        def set_size(value: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-size-{clip.id}")
            style.size = int(value)
            self.changed.emit()

        size_spin.valueChanged.connect(set_size)
        size_layout.addWidget(size_caption)
        size_layout.addWidget(size_spin, 1)
        layout.addWidget(size_row)

        align_row = QWidget()
        align_layout = QHBoxLayout(align_row)
        align_layout.setContentsMargins(0, 0, 0, 0)
        align_layout.setSpacing(8)
        align_caption = QLabel("Align")
        align_caption.setObjectName("SectionLabel")
        align_caption.setFixedWidth(70)
        align_combo = QComboBox()
        align_combo.addItem("Left", "left")
        align_combo.addItem("Center", "center")
        align_combo.addItem("Right", "right")
        align_combo.setCurrentIndex(max(0, align_combo.findData(style.align)))

        def set_align(index: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-align-{clip.id}")
            style.align = str(align_combo.itemData(index))
            self.changed.emit()

        align_combo.currentIndexChanged.connect(set_align)
        align_layout.addWidget(align_caption)
        align_layout.addWidget(align_combo, 1)
        layout.addWidget(align_row)

        anim_row = QWidget()
        anim_layout = QHBoxLayout(anim_row)
        anim_layout.setContentsMargins(0, 0, 0, 0)
        anim_layout.setSpacing(8)
        anim_caption = QLabel("Animation")
        anim_caption.setObjectName("SectionLabel")
        anim_caption.setFixedWidth(70)
        anim_combo = QComboBox()
        anim_combo.addItem("None", "none")
        anim_combo.addItem("Fade in", "fade")
        anim_combo.addItem("Slide up", "slide")
        anim_combo.addItem("Pop", "pop")
        for anim_name, preset in anim_lib.installed_animations(force=True).items():
            anim_combo.addItem(anim_lib.display_name(preset), f"anim:{anim_name}")
            anim_combo.setItemData(
                anim_combo.count() - 1,
                f"{anim_lib.role_label(preset.role)} motion · "
                f"{anim_lib.direction_label(preset.direction)} · "
                f"{preset.summary()}\n{preset.description}".strip(),
                Qt.ItemDataRole.ToolTipRole,
            )
        current_anim = getattr(style, "animation", "none")
        anim_index = anim_combo.findData(current_anim)
        if anim_index < 0 and current_anim.startswith("anim:"):
            anim_combo.addItem(f"{current_anim[5:]} (missing)", current_anim)
            anim_index = anim_combo.count() - 1
        anim_combo.setCurrentIndex(max(0, anim_index))

        def set_animation(index: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-anim-{clip.id}")
            style.animation = str(anim_combo.itemData(index))
            clip.anim_pos = []
            clip.anim_direction = "auto"
            self.changed.emit()
            QTimer.singleShot(0, self.refresh)

        anim_combo.currentIndexChanged.connect(set_animation)
        anim_layout.addWidget(anim_caption)
        anim_layout.addWidget(anim_combo, 1)
        layout.addWidget(anim_row)

        preset = anim_lib.resolve(getattr(style, "animation", "none"))
        if preset is not None:
            self._build_pos_section(layout, clip, preset)
        self._build_authors_hint(layout)

        self._color_row(
            layout, "Color", style.color, f"text-color-{clip.id}",
            lambda value: setattr(style, "color", value),
        )

        stroke_row = QWidget()
        stroke_layout = QHBoxLayout(stroke_row)
        stroke_layout.setContentsMargins(0, 0, 0, 0)
        stroke_layout.setSpacing(8)
        stroke_caption = QLabel("Outline")
        stroke_caption.setObjectName("SectionLabel")
        stroke_caption.setFixedWidth(70)
        stroke_spin = QSpinBox()
        stroke_spin.setRange(0, 40)
        stroke_spin.setValue(int(style.stroke_width))
        stroke_spin.setSuffix(" px")
        stroke_spin.setKeyboardTracking(False)

        def set_stroke(value: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-stroke-{clip.id}")
            style.stroke_width = int(value)
            self.changed.emit()

        stroke_spin.valueChanged.connect(set_stroke)
        stroke_layout.addWidget(stroke_caption)
        stroke_layout.addWidget(stroke_spin, 1)
        layout.addWidget(stroke_row)

        self._color_row(
            layout, "Outline color", style.stroke_color, f"text-stroke-color-{clip.id}",
            lambda value: setattr(style, "stroke_color", value),
        )
        self._checkbox(
            layout, "Drop shadow", style.shadow, f"text-shadow-{clip.id}",
            lambda state: setattr(style, "shadow", state),
        )
        self._slider(
            layout, "Opacity", clip.opacity, 0.0, 1.0,
            f"text-opacity-{clip.id}",
            lambda value: setattr(clip, "opacity", value),
        )
        self._slider(
            layout, "Position X", style.x, 0.0, 1.0,
            f"text-x-{clip.id}",
            lambda value: setattr(style, "x", value),
        )
        self._slider(
            layout, "Position Y", style.y, 0.0, 1.0,
            f"text-y-{clip.id}",
            lambda value: setattr(style, "y", value),
        )
        self._build_voiceover_section(clip, style)

    def _build_voiceover_section(self, clip: Clip, style: TextStyle) -> None:
        layout = self._group("MICROSOFT VOICEOVER")
        voices = tts.list_voices()
        combo = QComboBox()
        for voice in voices:
            combo.addItem(voice.label, voice.name)
        if not voices:
            combo.addItem("No Microsoft voices found", "")
        chosen = style.voice or tts.default_voice(voices)
        if chosen:
            index = combo.findData(chosen)
            if index < 0 and voices:
                combo.addItem(chosen, chosen)
                index = combo.findData(chosen)
            if index >= 0:
                combo.setCurrentIndex(index)

        def set_voice(index: int) -> None:
            if self._updating:
                return
            name = str(combo.itemData(index) or "")
            if not name or name == style.voice:
                return
            self.editStarted.emit(f"text-voice-{clip.id}")
            style.voice = name
            self.changed.emit()

        combo.currentIndexChanged.connect(set_voice)
        layout.addWidget(combo)

        style_row = QWidget()
        style_layout = QHBoxLayout(style_row)
        style_layout.setContentsMargins(0, 0, 0, 0)
        style_layout.setSpacing(8)
        style_caption = QLabel("Character")
        style_caption.setObjectName("SectionLabel")
        style_caption.setFixedWidth(70)
        style_combo = QComboBox()
        style_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        style_combo.setMinimumContentsLength(10)
        for option in tts.style_options():
            style_combo.addItem(option.label_with_hint, option.key)
        style_combo.setToolTip(
            "Layer a voice character over the installed Microsoft voice — "
            "each one changes pitch and pace"
        )
        chosen_style = tts.voice_style(style.voice_style).key
        style_index = style_combo.findData(chosen_style)
        style_combo.setCurrentIndex(max(0, style_index))

        def set_style(index: int) -> None:
            if self._updating:
                return
            key = str(style_combo.itemData(index) or "natural")
            if key == style.voice_style:
                return
            self.editStarted.emit(f"text-voice-style-{clip.id}")
            style.voice_style = key
            self.changed.emit()

        style_combo.currentIndexChanged.connect(set_style)
        style_layout.addWidget(style_caption)
        style_layout.addWidget(style_combo, 1)
        layout.addWidget(style_row)

        rate_row = QWidget()
        rate_layout = QHBoxLayout(rate_row)
        rate_layout.setContentsMargins(0, 0, 0, 0)
        rate_layout.setSpacing(8)
        rate_caption = QLabel("Speed")
        rate_caption.setObjectName("SectionLabel")
        rate_caption.setFixedWidth(70)
        rate_slider = QSlider(Qt.Orientation.Horizontal)
        rate_slider.setRange(-10, 10)
        rate_slider.setValue(int(style.voice_rate))
        rate_value = QLabel(_voice_rate_label(int(style.voice_rate)))
        rate_value.setObjectName("ValueLabel")
        rate_value.setFixedWidth(48)
        rate_value.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        def set_rate(value: int) -> None:
            if self._updating:
                return
            self.editStarted.emit(f"text-voice-rate-{clip.id}")
            style.voice_rate = int(value)
            rate_value.setText(_voice_rate_label(int(value)))
            self.changed.emit()

        rate_slider.valueChanged.connect(set_rate)
        rate_layout.addWidget(rate_caption)
        rate_layout.addWidget(rate_slider, 1)
        rate_layout.addWidget(rate_value)
        layout.addWidget(rate_row)

        def apply_volume(value: float) -> None:
            style.voice_volume = value
            if self.project is not None and style.voice_clip_id:
                found = self.project.find_clip(style.voice_clip_id)
                if found is not None:
                    found[1].volume = value

        self._slider(
            layout, "Volume", style.voice_volume, 0.0, 2.0,
            f"text-voice-volume-{clip.id}",
            apply_volume,
        )

        linked = None
        if self.project is not None and style.voice_clip_id:
            linked = self.project.find_clip(style.voice_clip_id)
        status = QLabel(
            f"Voiceover linked · {fmt_duration(linked[1].duration)} on “{linked[0].name}”"
            if linked is not None
            else "No voiceover yet · generate to add one."
        )
        status.setObjectName("Muted")
        status.setWordWrap(True)
        layout.addWidget(status)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        generate = QPushButton("Generate voiceover")
        generate.setObjectName("Primary")
        sample = QPushButton("Play sample")
        sample.setObjectName("Small")

        def request_voiceover() -> None:
            if not style.text.strip():
                status.setText("Type some text first — the voice reads the text above.")
                return
            self.voiceoverRequested.emit(clip.id)

        def request_sample() -> None:
            voice_name = str(combo.currentData() or chosen)
            text = style.text.strip()[:280] or "This is how your text will sound."
            character = str(style_combo.currentData() or style.voice_style)
            self.voiceSampleRequested.emit(
                voice_name, int(style.voice_rate), text, character
            )

        generate.clicked.connect(request_voiceover)
        sample.clicked.connect(request_sample)
        buttons.addWidget(generate, 1)
        buttons.addWidget(sample)
        layout.addLayout(buttons)

        hint = QLabel(
            "Microsoft Speech renders the text into audio on a Voiceovers track. "
            "The Character menu adds styles like Deep, Bright and Movie trailer to "
            "every installed voice. Editing the text, voice, character or speed "
            "needs another Generate; volume applies immediately."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        if not voices:
            combo.setEnabled(False)
            generate.setEnabled(False)
            sample.setEnabled(False)
            rate_slider.setEnabled(False)
            style_combo.setEnabled(False)
            hint.setText(
                "No Microsoft speech voices were found. Add one in Windows "
                "Settings → Time & language → Speech, then reopen this project."
            )