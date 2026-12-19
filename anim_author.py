"""Editor Authors — the standalone animation authoring studio."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import animations as anim_lib
from ..config import (
    ANIMATIONS_DIR,
    ANIM_FILTER,
    APP_NAME,
    AUTHOR_PROJECT_EXTENSION,
    AUTHOR_PROJECT_FILTER,
    VERSION,
)
from ..model import History
from .icons import app_icon, brand_mark, make_icon
from .pos_grid import PosGridWidget

ACCENT = "#ff7a9c"

PINK_SLIDER_QSS = (
    "QSlider::groove:horizontal { height: 4px; background: #262633; border-radius: 2px; }"
    "QSlider::sub-page:horizontal { background: #ff7a9c; border-radius: 2px; }"
    "QSlider::handle:horizontal { width: 13px; height: 13px; margin: -5px 0;"
    " border-radius: 7px; background: #ffffff; }"
    "QSlider::handle:horizontal:hover { background: #ffd3df; }"
)

CHIP_QSS = (
    "QToolButton { padding: 6px 12px; border-radius: 8px; color: #c9c9da; }"
    "QToolButton:hover { background: #1d1d28; border: 1px solid #2d2d3c; }"
    "QToolButton:checked { background: #3a1c27; border: 1px solid #7a2f43;"
    " color: #ff7a9c; }"
    "QToolButton:checked:hover { background: #47222f; }"
)

ROLE_QSS = (
    "QToolButton { padding: 5px 8px; border-radius: 8px; color: #b9b9cc;"
    " background: #14141e; border: 1px solid #2b2b3a; }"
    "QToolButton:hover { background: #1d1d28; border: 1px solid #3a3a4d; }"
    "QToolButton:checked { background: #3a1c27; border: 1px solid #7a2f43;"
    " color: #ff9ab3; font-weight: 600; }"
    "QToolButton:checked:hover { background: #47222f; }"
)


class AnimPreview(QWidget):
    """Renders the animation on a sample card inside a 16:9 stage."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.animation: anim_lib.Animation | None = None
        self.progress = 0.0
        self.setMinimumSize(420, 240)

    def set_animation(self, animation: anim_lib.Animation | None) -> None:
        self.animation = animation
        self.update()

    def set_progress(self, progress: float) -> None:
        progress = max(0.0, min(1.0, float(progress)))
        if abs(progress - self.progress) > 0.0005:
            self.progress = progress
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt override
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        outer = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#08080d"))
        painter.drawRoundedRect(outer, 10, 10)

        gap = 26.0
        width = outer.width() - gap * 2
        height = outer.height() - gap * 2
        if width / max(1.0, height) > 16 / 9:
            width = height * 16 / 9
        else:
            height = width * 9 / 16
        canvas = QRectF(
            outer.center().x() - width / 2,
            outer.center().y() - height / 2,
            width,
            height,
        )
        painter.setBrush(QColor("#11111a"))
        painter.setPen(QPen(QColor("#262636"), 1))
        painter.drawRoundedRect(canvas, 8, 8)

        painter.setPen(QPen(QColor(255, 255, 255, 14), 1))
        for part in (1, 2):
            x = canvas.left() + canvas.width() * part / 3
            y = canvas.top() + canvas.height() * part / 3
            painter.drawLine(QPointF(x, canvas.top()), QPointF(x, canvas.bottom()))
            painter.drawLine(QPointF(canvas.left(), y), QPointF(canvas.right(), y))
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1, Qt.PenStyle.DashLine))
        painter.drawLine(
            QPointF(canvas.center().x(), canvas.top()),
            QPointF(canvas.center().x(), canvas.bottom()),
        )
        painter.drawLine(
            QPointF(canvas.left(), canvas.center().y()),
            QPointF(canvas.right(), canvas.center().y()),
        )

        anim = self.animation
        authored = 1.0 - self.progress if anim is not None and anim.role == anim_lib.ROLE_OUTRO else self.progress
        painter.setFont(QFont("Segoe UI", 7, QFont.Weight.DemiBold))
        painter.setPen(QColor("#5f5f74"))
        stage_label = "16:9 STAGE"
        if anim is not None:
            stage_label += f" · {anim_lib.role_label(anim.role).upper()}"
            if anim_lib.is_horizontal(anim.direction):
                stage_label += f" · {anim_lib.direction_label(anim.direction).upper()}"
        painter.drawText(
            QRectF(canvas.left() + 10, canvas.top() + 6, 240, 16),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            stage_label,
        )
        painter.drawText(
            QRectF(canvas.right() - 90, canvas.top() + 6, 80, 16),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"{int(round(authored * 100))}%",
        )

        if anim is None:
            painter.setPen(QColor("#5c5c74"))
            painter.setFont(QFont("Segoe UI", 11))
            painter.drawText(
                canvas,
                Qt.AlignmentFlag.AlignCenter,
                "Load or paint a Pos grid to preview the motion",
            )
            painter.end()
            return

        card_w = max(40.0, canvas.width() * 0.34)
        card_h = card_w * 0.60

        points: list[QPointF] = []
        for step in range(41):
            motion = anim.sample(step / 40.0)
            points.append(
                QPointF(
                    canvas.center().x() + motion.x * canvas.width() / 2.0,
                    canvas.center().y() + motion.y * canvas.height() / 2.0,
                )
            )
        trail = QColor(ACCENT)
        trail.setAlpha(70)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(trail, 1.4))
        if len(points) > 1:
            path = QPainterPath(points[0])
            for point in points[1:]:
                path.lineTo(point)
            painter.drawPath(path)
        dot = QColor(ACCENT)
        for point in points[::3]:
            dot.setAlpha(80)
            painter.setBrush(dot)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawEllipse(point, 1.8, 1.8)

        motion = anim.sample(authored)
        center = QPointF(
            canvas.center().x() + motion.x * canvas.width() / 2.0,
            canvas.center().y() + motion.y * canvas.height() / 2.0,
        )
        w = card_w * motion.scale
        h = card_h * motion.scale
        card = QRectF(center.x() - w / 2, center.y() - h / 2, w, h)

        if motion.opacity < 0.06:
            ghost = QColor(ACCENT)
            ghost.setAlpha(150)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(ghost, 1.2, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(card, 12, 12)

        painter.save()
        painter.setOpacity(motion.opacity)
        painter.translate(center)
        painter.rotate(motion.rotate)
        local = QRectF(-w / 2, -h / 2, w, h)
        card_grad = QLinearGradient(local.topLeft(), local.bottomRight())
        card_grad.setColorAt(0.0, QColor("#8b74ff"))
        card_grad.setColorAt(1.0, QColor("#ff7a9c"))
        painter.setBrush(card_grad)
        painter.setPen(QPen(QColor(255, 255, 255, 60), 1))
        painter.drawRoundedRect(local, max(8.0, h * 0.10), max(8.0, h * 0.10))
        painter.setPen(QColor(255, 255, 255, 150))
        painter.setFont(QFont("Segoe UI", max(6, int(h * 0.045)), QFont.Weight.Bold))
        painter.drawText(
            local.adjusted(h * 0.08, h * 0.06, -h * 0.08, -h * 0.06),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
            "MOTION PREVIEW",
        )
        painter.setPen(QColor("#ffffff"))
        painter.setFont(QFont("Segoe UI", max(12, int(h * 0.30)), QFont.Weight.Bold))
        painter.drawText(local, Qt.AlignmentFlag.AlignCenter, "Aa")
        painter.setPen(QColor(255, 255, 255, 130))
        painter.setFont(QFont("Segoe UI", max(6, int(h * 0.045))))
        painter.drawText(
            local.adjusted(0, h * 0.20, 0, -h * 0.06),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
            "Codeman's Editor",
        )
        painter.restore()

        painter.setPen(QColor("#66667c"))
        painter.setFont(QFont("Segoe UI", 8))
        painter.drawText(
            QRectF(outer.left() + 12, outer.bottom() - 20, outer.width() - 24, 16),
            Qt.AlignmentFlag.AlignCenter,
            f"{anim.name} · {anim_lib.role_label(anim.role)} · "
            f"{anim_lib.direction_label(anim.direction)} · {anim.summary()}",
        )
        painter.end()


class AuthorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.project = self._new_project_object()
        self._role = anim_lib.ROLE_INTRO
        self.anim = self.project.intro
        self._project_path: Path | None = None
        self._dirty = False
        self._updating = False
        self._progress = 0.0
        self._playing = False
        self._loop = True
        self.history = History(limit=100)
        self._last_dir = anim_lib.projects_dir()
        self._last_anim_dir = Path(ANIMATIONS_DIR)

        self.setWindowTitle(f"{APP_NAME} — Editor Authors")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(1020, 720)
        self.resize(1220, 880)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

        self._build_ui()
        self._connect_signals()
        self._sync_controls()
        self._update_history_buttons()
        self._show_start()
        self._refresh_library()
        self._install_shortcuts()
        self.show_status("Choose New project or open a saved project")

    @staticmethod
    def _starter_animation(role: str = anim_lib.ROLE_INTRO) -> anim_lib.Animation:
        wanted = "Sink away" if role == anim_lib.ROLE_OUTRO else "Glide up"
        for preset in anim_lib.builtin_animations():
            if preset.name == wanted:
                preset = preset.clone()
                preset.name = (
                    "Untitled ending" if role == anim_lib.ROLE_OUTRO else "Untitled intro"
                )
                preset.description = ""
                preset.role = role
                return preset
        fallback = anim_lib.Animation(
            name="Untitled ending" if role == anim_lib.ROLE_OUTRO else "Untitled intro"
        )
        fallback.role = role
        return fallback

    @staticmethod
    def _unique_project_name() -> str:
        used = {
            project.name.casefold()
            for _path, project in anim_lib.list_project_files()
        }
        base = "Untitled project"
        if base.casefold() not in used:
            return base
        index = 2
        while f"{base} {index}".casefold() in used:
            index += 1
        return f"{base} {index}"

    @classmethod
    def _new_project_object(cls) -> anim_lib.AnimationProject:
        return anim_lib.AnimationProject(
            name=cls._unique_project_name(),
            intro=cls._starter_animation(anim_lib.ROLE_INTRO),
            outro=cls._starter_animation(anim_lib.ROLE_OUTRO),
        )

    # -- ui --------------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._stack = QStackedWidget()
        outer.addWidget(self._stack)

        self._editor_page = QWidget()
        root = QVBoxLayout(self._editor_page)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_topbar())
        root.addWidget(self._build_section_bar())

        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(10, 10, 10, 8)
        body_layout.setSpacing(8)

        left = QVBoxLayout()
        left.setSpacing(8)

        stage = QFrame()
        stage.setObjectName("Panel")
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(12, 10, 12, 12)
        stage_layout.setSpacing(8)
        head = QHBoxLayout()
        title = QLabel("PREVIEW")
        title.setObjectName("PanelTitle")
        hint = QLabel("The sample card plays your Pos grid on a 16:9 stage")
        hint.setObjectName("Muted")
        head.addWidget(title)
        head.addWidget(hint)
        head.addStretch(1)
        stage_layout.addLayout(head)
        self.preview = AnimPreview()
        stage_layout.addWidget(self.preview, 1)
        left.addWidget(stage, 1)

        transport = QFrame()
        transport.setObjectName("Panel")
        transport_layout = QHBoxLayout(transport)
        transport_layout.setContentsMargins(14, 8, 14, 8)
        transport_layout.setSpacing(10)
        self.play_button = QToolButton()
        self.play_button.setObjectName("PlayButton")
        self.play_button.setFixedSize(40, 40)
        self.play_button.setIcon(make_icon("play", "#14141b"))
        self.play_button.setIconSize(QSize(16, 16))
        self.play_button.setToolTip("Play / pause (Space)")
        self.play_button.setCursor(Qt.CursorShape.PointingHandCursor)
        transport_layout.addWidget(self.play_button)

        self.loop_button = QToolButton()
        self.loop_button.setText("Loop")
        self.loop_button.setCheckable(True)
        self.loop_button.setChecked(self._loop)
        self.loop_button.setStyleSheet(CHIP_QSS)
        self.loop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.loop_button.setToolTip("Loop the preview")
        transport_layout.addWidget(self.loop_button)

        self.progress_slider = QSlider(Qt.Orientation.Horizontal)
        self.progress_slider.setRange(0, 1000)
        self.progress_slider.setStyleSheet(PINK_SLIDER_QSS)
        self.progress_slider.setToolTip("Scrub the preview")
        transport_layout.addWidget(self.progress_slider, 1)

        self.time_label = QLabel("0.00 / 0.80 s")
        self.time_label.setObjectName("ValueLabel")
        self.time_label.setFixedWidth(104)
        self.time_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        transport_layout.addWidget(self.time_label)
        left.addWidget(transport)

        grid_frame = QFrame()
        grid_frame.setObjectName("Panel")
        grid_layout = QVBoxLayout(grid_frame)
        grid_layout.setContentsMargins(12, 10, 12, 10)
        grid_layout.setSpacing(6)
        grid_head = QHBoxLayout()
        grid_title = QLabel("POS GRID")
        grid_title.setObjectName("PanelTitle")
        grid_hint = QLabel(
            "Columns are time · rows are up/down · click or drag to place the "
            "motion · right-click clears a column"
        )
        grid_hint.setObjectName("Muted")
        self.grid_hint = grid_hint
        grid_head.addWidget(grid_title)
        grid_head.addWidget(grid_hint)
        grid_head.addStretch(1)
        grid_layout.addLayout(grid_head)
        self.grid = PosGridWidget(
            self.anim, values=self.anim.pos, cell=30, accent=ACCENT
        )
        self.grid.setToolTip(
            "Pos grid — map where the animation sits at each moment. The top row "
            "is up, the middle row is centre."
        )
        grid_layout.addWidget(self.grid, 0, Qt.AlignmentFlag.AlignHCenter)
        left.addWidget(grid_frame)
        body_layout.addLayout(left, 1)

        body_layout.addWidget(self._build_settings())
        root.addWidget(body, 1)

        self._start_page = self._build_start_page()
        self._stack.addWidget(self._start_page)
        self._stack.addWidget(self._editor_page)
        self.setCentralWidget(central)

        status = self.statusBar()
        status.setSizeGripEnabled(False)
        self.status_label = QLabel("Ready")
        status.addWidget(self.status_label, 1)
        version = QLabel(f"v{VERSION}")
        version.setObjectName("Muted")
        status.addPermanentWidget(version)

    def _build_start_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(46, 26, 46, 24)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(brand_mark(36))
        brand = QVBoxLayout()
        brand.setSpacing(0)
        brand_name = QLabel(APP_NAME)
        brand_name.setObjectName("BrandName")
        brand_sub = QLabel("EDITOR AUTHORS")
        brand_sub.setObjectName("BrandSub")
        brand.addWidget(brand_name)
        brand.addWidget(brand_sub)
        header.addLayout(brand)
        header.addStretch(1)
        version = QLabel(f"v{VERSION}")
        version.setObjectName("Muted")
        header.addWidget(version)
        layout.addLayout(header)

        layout.addSpacing(26)
        title = QLabel("Your animation projects.")
        title.setStyleSheet(
            "font-family: 'Segoe UI'; font-size: 26px; font-weight: 700;"
            " color: #ffffff;"
        )
        layout.addWidget(title)
        subtitle = QLabel(
            "One project holds both motions: an intro that plays when a clip "
            "starts and an ending that plays before it leaves. Paint them on the "
            "same Pos grid, then press Build to save the project and install both."
        )
        subtitle.setWordWrap(True)
        subtitle.setStyleSheet(
            "font-family: 'Segoe UI'; font-size: 10px; color: #9a9ab0;"
        )
        layout.addWidget(subtitle)

        layout.addSpacing(18)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        new_button = QPushButton("New project")
        new_button.setObjectName("Primary")
        new_button.setFixedHeight(32)
        new_button.setToolTip("Start a project with an intro and an ending (Ctrl+N)")
        new_button.clicked.connect(self.new_project)
        actions.addWidget(new_button)
        open_button = QPushButton("Open project…")
        open_button.setObjectName("Ghost")
        open_button.setFixedHeight(32)
        open_button.setToolTip("Open a .cmanimproj project (Ctrl+O)")
        open_button.clicked.connect(self.open_project)
        actions.addWidget(open_button)
        folder_button = QPushButton("Projects folder")
        folder_button.setObjectName("Ghost")
        folder_button.setFixedHeight(32)
        folder_button.setToolTip("Open the saved projects folder")
        folder_button.clicked.connect(
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(anim_lib.projects_dir()))
            )
        )
        actions.addWidget(folder_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        layout.addSpacing(16)
        projects = QFrame()
        projects.setObjectName("Panel")
        projects_layout = QVBoxLayout(projects)
        projects_layout.setContentsMargins(16, 12, 16, 12)
        projects_layout.setSpacing(8)
        projects_head = QHBoxLayout()
        projects_head.setSpacing(10)
        projects_title = QLabel("SAVED PROJECTS")
        projects_title.setObjectName("PanelTitle")
        self.start_note = QLabel("")
        self.start_note.setObjectName("Muted")
        projects_head.addWidget(projects_title)
        projects_head.addWidget(self.start_note)
        projects_head.addStretch(1)
        hint = QLabel("Double-click a project to open it")
        hint.setObjectName("Muted")
        projects_head.addWidget(hint)
        projects_layout.addLayout(projects_head)

        self.project_list = QListWidget()
        self.project_list.setMinimumHeight(180)
        self.project_list.setToolTip("Saved projects — double-click to open")
        self.project_list.itemActivated.connect(self._open_selected_project)
        projects_layout.addWidget(self.project_list, 1)

        projects_actions = QHBoxLayout()
        projects_actions.setSpacing(6)
        open_selected = QPushButton("Open selected")
        open_selected.setObjectName("Small")
        open_selected.setFixedHeight(26)
        open_selected.clicked.connect(self._open_selected_project)
        projects_actions.addWidget(open_selected)
        projects_actions.addStretch(1)
        self.start_hint = QLabel("")
        self.start_hint.setObjectName("Muted")
        projects_actions.addWidget(self.start_hint)
        projects_layout.addLayout(projects_actions)
        projects.setMinimumHeight(220)
        layout.addWidget(projects, 1)

        layout.addSpacing(14)
        steps = QHBoxLayout()
        steps.setSpacing(12)
        for number, heading, text in (
            (
                "1",
                "Start a project",
                "New project opens with an intro and an ending ready to edit.",
            ),
            (
                "2",
                "Paint both sections",
                "Switch sections at the top. Each keeps its own Pos grid and timing.",
            ),
            (
                "3",
                "Press Build",
                "Build saves the project, installs both motions, and returns here.",
            ),
        ):
            step = QFrame()
            step.setObjectName("Panel")
            step.setFixedHeight(86)
            row = QHBoxLayout(step)
            row.setContentsMargins(14, 10, 14, 10)
            row.setSpacing(10)
            badge = QLabel(number)
            badge.setFixedSize(24, 24)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(
                "QLabel { background: #3a1c27; border: 1px solid #7a2f43;"
                " border-radius: 12px; color: #ff9ab3; font-weight: 700;"
                " font-size: 10px; }"
            )
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            text_col = QVBoxLayout()
            text_col.setSpacing(2)
            step_title = QLabel(heading)
            step_title.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 10px; font-weight: 600;"
                " color: #e6e6f0;"
            )
            step_text = QLabel(text)
            step_text.setWordWrap(True)
            step_text.setStyleSheet(
                "font-family: 'Segoe UI'; font-size: 8px; color: #82829a;"
            )
            text_col.addWidget(step_title)
            text_col.addWidget(step_text)
            row.addLayout(text_col, 1)
            steps.addWidget(step, 1)
        layout.addLayout(steps)

        layout.addSpacing(12)
        footer = QLabel(
            "Build writes one .cmanimproj project plus a .cmanim for each "
            "section into Documents\\Codeman's Editor. Intros run forward from the "
            "clip's first frame; endings play the path in reverse as the clip finishes."
        )
        footer.setObjectName("Muted")
        footer.setWordWrap(True)
        layout.addWidget(footer)
        return page

    def _refresh_projects(self) -> None:
        if not hasattr(self, "project_list"):
            return
        selected = self._selected_project_path()
        if not selected and self._project_path is not None:
            selected = str(self._project_path)
        self.project_list.clear()
        entries = anim_lib.list_project_files()
        for path, project in entries:
            if project.intro is not None and project.outro is not None:
                summary = "intro + ending"
            elif project.intro is not None:
                summary = "intro only"
            else:
                summary = "ending only"
            item = QListWidgetItem(f"{project.name}    ·    {summary}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(
                f"{project.name}\n{path}\n"
                f"Intro: {project.intro.name if project.intro else '—'}\n"
                f"Ending: {project.outro.name if project.outro else '—'}"
            )
            self.project_list.addItem(item)
            if selected and selected == str(path):
                self.project_list.setCurrentItem(item)
        if not entries:
            placeholder = QListWidgetItem(
                "No saved projects yet — press New project to make one."
            )
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            self.project_list.addItem(placeholder)
        self._update_start_note()

    def _selected_project_path(self) -> str:
        if not hasattr(self, "project_list"):
            return ""
        item = self.project_list.currentItem()
        if item is None:
            return ""
        return str(item.data(Qt.ItemDataRole.UserRole) or "")

    def _open_selected_project(self, _item=None) -> None:
        path = self._selected_project_path()
        if not path:
            self.show_status("Select a saved project first")
            return
        self._open_project_path(Path(path))

    def _show_start(self) -> None:
        self._stop_playback()
        if hasattr(self, "_start_page"):
            self._refresh_projects()
        self._stack.setCurrentWidget(self._start_page)
        self._update_title()

    def _show_editor(self) -> None:
        self._stack.setCurrentWidget(self._editor_page)
        self._update_title()

    def _update_start_note(self) -> None:
        if not hasattr(self, "start_note"):
            return
        projects = anim_lib.list_project_files()
        motions = anim_lib.list_animation_files()
        self.start_note.setText(
            f"{len(projects)} project{'s' if len(projects) != 1 else ''} · "
            f"{len(motions)} motion{'s' if len(motions) != 1 else ''}"
        )
        if hasattr(self, "start_hint"):
            self.start_hint.setText(
                "Build a project to see both motions in the video editor"
            )

    def new_project(self) -> bool:
        if self._stack.currentWidget() is self._editor_page and not self.maybe_save():
            return False
        self.project = self._new_project_object()
        self._role = anim_lib.ROLE_INTRO
        self.anim = self.project.intro
        self._project_path = None
        self._dirty = False
        self.history.clear()
        self._sync_controls()
        self._update_history_buttons()
        self._show_editor()
        self.show_status(
            "New project — edit the intro and the ending, then press Build"
        )
        return True

    def start_new(self, role: str = anim_lib.ROLE_INTRO) -> None:
        if self.new_project():
            self._switch_section(role)

    def _go_start(self) -> None:
        if self._stack.currentWidget() is self._start_page:
            self._refresh_projects()
            return
        if not self.maybe_save():
            return
        self._dirty = False
        self._show_start()
        self.show_status("Open a saved project or press New project")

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
        brand_sub = QLabel("EDITOR AUTHORS")
        brand_sub.setObjectName("BrandSub")
        brand.addWidget(brand_name)
        brand.addWidget(brand_sub)
        layout.addWidget(mark)
        layout.addLayout(brand)
        layout.addSpacing(14)

        start_button = QToolButton()
        start_button.setText("Projects")
        start_button.setFixedHeight(28)
        start_button.setStyleSheet(ROLE_QSS)
        start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        start_button.setToolTip("Back to the animation projects menu (Ctrl+Shift+N)")
        start_button.clicked.connect(self._go_start)
        layout.addWidget(start_button)

        self.name_edit = QLineEdit(self.project.name)
        self.name_edit.setFixedWidth(190)
        self.name_edit.setFixedHeight(28)
        self.name_edit.setMaxLength(60)
        self.name_edit.setToolTip(
            "Project name — the intro and ending are named after it"
        )
        layout.addWidget(self.name_edit)

        self.role_badge = QLabel("INTRO")
        self.role_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.role_badge.setFixedHeight(22)
        self.role_badge.setMinimumWidth(58)
        self.role_badge.setToolTip("This motion plays when a clip starts")
        layout.addWidget(self.role_badge)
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
        open_button.setToolTip("Open a .cmanimproj project (Ctrl+O)")
        open_button.clicked.connect(self.open_project)
        layout.addWidget(open_button)

        save_button = QPushButton("Save")
        save_button.setObjectName("Ghost")
        save_button.setIcon(make_icon("copy", "#c9c9da"))
        save_button.setIconSize(QSize(15, 15))
        save_button.setToolTip("Save the .cmanimproj project (Ctrl+S)")
        save_button.clicked.connect(self.save_project)
        layout.addWidget(save_button)

        presets_button = QToolButton()
        presets_button.setText("Presets")
        presets_button.setToolTip("Load a built-in motion")
        presets_button.setCursor(Qt.CursorShape.PointingHandCursor)
        presets_button.setStyleSheet(CHIP_QSS)
        presets_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        presets_button.setMenu(self._build_presets_menu(presets_button))
        layout.addWidget(presets_button)

        menu_button = QToolButton()
        menu_button.setText("···")
        menu_button.setObjectName("MenuDots")
        menu_button.setToolTip("Editor Authors menu")
        menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu_button.setMenu(self._build_menu(menu_button))
        layout.addWidget(menu_button)

        self.build_button = QPushButton("Build")
        self.build_button.setObjectName("Primary")
        self.build_button.setIcon(make_icon("export", "#ffffff"))
        self.build_button.setIconSize(QSize(14, 14))
        self.build_button.setToolTip(
            "Build the project — saves it, installs the intro and ending, "
            "and returns to the projects menu (Ctrl+B)"
        )
        self.build_button.clicked.connect(self.build_project)
        layout.addWidget(self.build_button)
        return bar

    def _build_section_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Panel")
        bar.setFixedHeight(56)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(16, 8, 16, 8)
        layout.setSpacing(8)

        caption = QLabel("PROJECT SECTIONS")
        caption.setObjectName("PanelTitle")
        layout.addWidget(caption)
        layout.addSpacing(4)

        self.intro_role_button = QToolButton()
        self.intro_role_button.setText("Intro · plays first")
        self.intro_role_button.setCheckable(True)
        self.intro_role_button.setStyleSheet(ROLE_QSS)
        self.intro_role_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.intro_role_button.setFixedHeight(30)
        self.intro_role_button.setMinimumWidth(172)
        self.intro_role_button.setToolTip(
            "Edit the intro — it runs forward when a clip starts"
        )
        self.outro_role_button = QToolButton()
        self.outro_role_button.setText("Ending · plays last")
        self.outro_role_button.setCheckable(True)
        self.outro_role_button.setStyleSheet(ROLE_QSS)
        self.outro_role_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.outro_role_button.setFixedHeight(30)
        self.outro_role_button.setMinimumWidth(172)
        self.outro_role_button.setToolTip(
            "Edit the ending — it plays the path in reverse before a clip leaves"
        )
        self._role_group = QButtonGroup(self)
        self._role_group.setExclusive(True)
        self._role_group.addButton(self.intro_role_button)
        self._role_group.addButton(self.outro_role_button)
        self.intro_role_button.clicked.connect(
            lambda: self._switch_section(anim_lib.ROLE_INTRO)
        )
        self.outro_role_button.clicked.connect(
            lambda: self._switch_section(anim_lib.ROLE_OUTRO)
        )
        layout.addWidget(self.intro_role_button)
        layout.addWidget(self.outro_role_button)
        layout.addStretch(1)

        build_hint = QLabel("Build saves the project and installs both motions")
        build_hint.setObjectName("Muted")
        layout.addWidget(build_hint)
        return bar

    def _top_tool(self, icon_name: str, tooltip: str, slot) -> QToolButton:
        button = QToolButton()
        button.setIcon(make_icon(icon_name, "#c9c9da"))
        button.setIconSize(QSize(17, 17))
        button.setFixedSize(32, 32)
        button.setToolTip(tooltip)
        button.clicked.connect(slot)
        return button

    def _build_presets_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.setToolTipsVisible(True)
        for role, heading in (
            (anim_lib.ROLE_INTRO, "Intro motions"),
            (anim_lib.ROLE_OUTRO, "Ending motions"),
        ):
            section = menu.addMenu(heading)
            section.setToolTipsVisible(True)
            for preset in anim_lib.builtin_animations():
                if preset.role != role:
                    continue
                action = section.addAction(preset.name)
                action.setToolTip(preset.description)
                action.triggered.connect(
                    lambda _=False, chosen=preset: self.load_preset(chosen)
                )
        if menu.actions():
            menu.addSeparator()
        menu.addAction(
            "Open animations folder",
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(anim_lib.animations_dir()))
            ),
        )
        return menu

    def _build_menu(self, parent: QWidget) -> QMenu:
        menu = QMenu(parent)
        menu.addAction("Animation projects\tCtrl+Shift+N", self._go_start)
        menu.addAction("New project\tCtrl+N", self.new_project)
        menu.addAction("Open project…\tCtrl+O", self.open_project)
        menu.addAction("Save project\tCtrl+S", self.save_project)
        menu.addAction("Save project as…\tCtrl+Shift+S", self.save_project_as)
        menu.addAction("Build project\tCtrl+B", self.build_project)
        menu.addSeparator()
        menu.addAction(
            "Import motion into this section…", self.import_animation
        )
        menu.addAction(
            "Open projects folder",
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(anim_lib.projects_dir()))
            ),
        )
        menu.addAction(
            "Open animations folder",
            lambda: QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(anim_lib.animations_dir()))
            ),
        )
        menu.addAction("Keyboard shortcuts", self._show_shortcuts)
        menu.addSeparator()
        menu.addAction("About Editor Authors", self._about)
        return menu

    def _build_settings(self) -> QWidget:
        frame = QFrame()
        frame.setObjectName("Panel")
        frame.setFixedWidth(344)
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(12)
        scroll.setWidget(content)
        frame_layout.addWidget(scroll)

        self._section(layout, "IDENTITY")
        self.author_edit = QLineEdit(self.anim.author)
        self.author_edit.setPlaceholderText("Your name")
        self.author_edit.setMaxLength(60)
        self._field(layout, "Author", self.author_edit)
        self.description_edit = QLineEdit(self.anim.description)
        self.description_edit.setPlaceholderText("What does this move do?")
        self.description_edit.setMaxLength(300)
        self._field(layout, "Description", self.description_edit)

        self._section(layout, "TIMING & FEEL")
        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.1, 10.0)
        self.duration_spin.setSingleStep(0.05)
        self.duration_spin.setDecimals(2)
        self.duration_spin.setSuffix(" s")
        self.duration_spin.setToolTip("How long the entrance motion lasts")
        self._field(layout, "Duration", self.duration_spin)

        self.ease_combo = QComboBox()
        for ease in anim_lib.EASES:
            self.ease_combo.addItem(ease)
        self._field(layout, "Easing", self.ease_combo)

        self.direction_combo = QComboBox()
        for key in anim_lib.DIRECTIONS:
            self.direction_combo.addItem(anim_lib.direction_label(key), key)
        self.direction_combo.setToolTip(
            "Run the Pos-grid path up/down or horizontally from left to right "
            "or right to left"
        )
        self._field(layout, "Direction", self.direction_combo)

        self.fade_check = QCheckBox("Fade with the motion")
        self.fade_check.setToolTip(
            "Multiply the clip's opacity by the motion progress"
        )
        layout.addWidget(self.fade_check)

        self.travel_slider, self.travel_value = self._slider_row(
            layout,
            "Travel",
            0.0,
            1.0,
            "Offsets are a share of the half frame height (or width for left/right)",
            lambda value: self._set_attr("travel", value, "travel"),
            fmt=lambda value: f"{value * 100:.0f}%",
        )
        self.xfrom_slider, self.xfrom_value = self._slider_row(
            layout,
            "Drift X from",
            -1.0,
            1.0,
            "Horizontal start offset, e.g. -100% enters from the left",
            lambda value: self._set_attr("x_from", value, "xfrom"),
            fmt=lambda value: f"{value * 100:+.0f}%",
        )
        self.xto_slider, self.xto_value = self._slider_row(
            layout,
            "Drift X to",
            -1.0,
            1.0,
            "Horizontal end offset",
            lambda value: self._set_attr("x_to", value, "xto"),
            fmt=lambda value: f"{value * 100:+.0f}%",
        )
        self.zoom_slider, self.zoom_value = self._slider_row(
            layout,
            "Zoom from",
            0.2,
            2.5,
            "Starting scale; it always settles at 100%",
            lambda value: self._set_attr("zoom_from", value, "zoom"),
            fmt=lambda value: f"{value * 100:.0f}%",
        )
        self.spin_slider, self.spin_value = self._slider_row(
            layout,
            "Spin from",
            -180.0,
            180.0,
            "Starting rotation in degrees; it settles at 0°",
            lambda value: self._set_attr("spin_from", value, "spin"),
            fmt=lambda value: f"{value:+.0f}°",
        )

        self._section(layout, "GRID TOOLS")
        tools = QGridLayout()
        tools.setSpacing(6)
        for index, (label, tooltip, slot) in enumerate(
            (
                ("Clear", "Clear every column", self.grid_clear),
                ("Reverse", "Play the motion backwards", self.grid_reverse),
                ("Mirror", "Flip the positions across the centre line", self.grid_mirror),
                ("Random", "Surprise me with a new path", self.grid_random),
                ("Even out", "Blend the path into a steady ramp", self.grid_even_out),
                ("Smooth", "Round off sharp steps in the path", self.grid_smooth),
                ("Lift", "Move the whole path up one row", self.grid_lift),
                ("Drop", "Move the whole path down one row", self.grid_drop),
            )
        ):
            button = QPushButton(label)
            button.setObjectName("Small")
            button.setFixedHeight(26)
            button.setToolTip(tooltip)
            button.clicked.connect(slot)
            tools.addWidget(button, index // 2, index % 2)
        layout.addLayout(tools)

        self._section(layout, "INSTALLED LIBRARY")
        self.library_combo = QComboBox()
        self.library_combo.setToolTip("Animations already installed in the editor")
        layout.addWidget(self.library_combo)
        library_buttons = QHBoxLayout()
        library_buttons.setSpacing(6)
        load_button = QPushButton("Load")
        load_button.setObjectName("Small")
        load_button.setFixedHeight(26)
        load_button.setToolTip("Replace this section with the selected installed motion")
        load_button.clicked.connect(self.load_library_item)
        refresh_button = QPushButton("Refresh")
        refresh_button.setObjectName("Small")
        refresh_button.setFixedHeight(26)
        refresh_button.clicked.connect(self.refresh_library)
        library_buttons.addWidget(load_button)
        library_buttons.addWidget(refresh_button)
        layout.addLayout(library_buttons)

        hint = QLabel(
            "Build saves the project and installs both sections as plain .cmanim "
            "files. Installed motions show up in the video editor's Animation "
            "lists straight away."
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 9px; color: #6f6f85;")
        layout.addWidget(hint)
        layout.addStretch(1)
        return frame

    def _section(self, layout: QVBoxLayout, title: str) -> None:
        label = QLabel(title)
        label.setObjectName("PanelTitle")
        layout.addWidget(label)

    def _field(self, layout: QVBoxLayout, caption: str, widget: QWidget) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(caption)
        label.setObjectName("SectionLabel")
        label.setFixedWidth(86)
        row.addWidget(label)
        row.addWidget(widget, 1)
        layout.addLayout(row)

    def _slider_row(
        self,
        layout: QVBoxLayout,
        caption: str,
        minimum: float,
        maximum: float,
        tooltip: str,
        apply,
        fmt,
    ) -> tuple[QSlider, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(caption)
        label.setObjectName("SectionLabel")
        label.setFixedWidth(86)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, 1000)
        slider.setStyleSheet(PINK_SLIDER_QSS)
        slider.setToolTip(tooltip)
        readout = QLabel("")
        readout.setObjectName("ValueLabel")
        readout.setFixedWidth(48)
        readout.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        def handle(raw: int) -> None:
            if self._updating:
                return
            value = minimum + (maximum - minimum) * (raw / 1000.0)
            readout.setText(fmt(value))
            apply(value)

        slider.valueChanged.connect(handle)
        row.addWidget(label)
        row.addWidget(slider, 1)
        row.addWidget(readout)
        layout.addLayout(row)
        return slider, readout

    # -- signals ---------------------------------------------------------
    def _connect_signals(self) -> None:
        self.play_button.clicked.connect(self.toggle_play)
        self.loop_button.toggled.connect(self._on_loop_toggled)
        self.progress_slider.valueChanged.connect(self._on_scrub)
        self.grid.aboutToChange.connect(lambda: self._push_undo("grid", 0.6))
        self.grid.changed.connect(self._on_grid_changed)
        self.name_edit.textEdited.connect(self._on_name_edited)
        self.name_edit.editingFinished.connect(self._commit_project_name)
        self.author_edit.textEdited.connect(self._on_author_edited)
        self.description_edit.textEdited.connect(self._on_description_edited)
        self.duration_spin.valueChanged.connect(self._on_duration_changed)
        self.ease_combo.currentTextChanged.connect(self._on_ease_changed)
        self.direction_combo.currentIndexChanged.connect(self._on_direction_changed)
        self.fade_check.toggled.connect(self._on_fade_changed)

    def _install_shortcuts(self) -> None:
        def bind(sequence: str, slot) -> None:
            QShortcut(QKeySequence(sequence), self).activated.connect(slot)

        bind("Ctrl+Z", self.undo)
        bind("Ctrl+Shift+Z", self.redo)
        bind("Ctrl+Y", self.redo)
        bind("Ctrl+S", self.save_project)
        bind("Ctrl+Shift+S", self.save_project_as)
        bind("Ctrl+O", self.open_project)
        bind("Ctrl+N", self.new_project)
        bind("Ctrl+Shift+N", self._go_start)
        bind("Ctrl+B", self.build_project)
        bind("Ctrl+I", self.import_animation)

    # -- editing ---------------------------------------------------------
    def _push_undo(self, key: str | None = None, window: float = 0.9) -> None:
        self.history.push(self.anim.to_dict(), key, window)
        self._dirty = True

    def _mark_changed(self) -> None:
        self._dirty = True
        self.preview.set_animation(self.anim)
        self._update_title()
        self._update_history_buttons()

    def _set_attr(self, attr: str, value, key: str) -> None:
        self._push_undo(key)
        setattr(self.anim, attr, value)
        self.anim.normalize()
        self._mark_changed()
        self.preview.set_progress(self._progress)

    def _set_grid_values(self) -> None:
        if self._updating:
            return
        self.anim.pos = self.grid.values()
        self._mark_changed()

    def _on_grid_changed(self) -> None:
        self._set_grid_values()

    def _on_name_edited(self, text: str) -> None:
        if self._updating:
            return
        cleaned = " ".join(text.split())[:60]
        if not cleaned or cleaned == self.project.name:
            return
        self.project.name = cleaned
        self.project.normalize()
        self._dirty = True
        self.preview.set_animation(self.anim)
        self._update_title()

    def _commit_project_name(self) -> None:
        if self._updating:
            return
        self._ensure_project_name()
        self._updating = True
        try:
            self.name_edit.setText(self.project.name)
        finally:
            self._updating = False
        self._update_title()

    def _ensure_project_name(self) -> None:
        if not self.project.name.strip():
            self.project.name = "Untitled project"
        self.project.normalize()

    def _on_author_edited(self, text: str) -> None:
        if self._updating:
            return
        self._push_undo("author")
        self.anim.author = text.strip()[:60]

    def _on_description_edited(self, text: str) -> None:
        if self._updating:
            return
        self._push_undo("description")
        self.anim.description = text.strip()[:300]

    def _on_duration_changed(self, value: float) -> None:
        if self._updating:
            return
        self._push_undo("duration")
        self.anim.duration = float(value)
        self._mark_changed()
        self._set_progress(self._progress)

    def _on_ease_changed(self, text: str) -> None:
        if self._updating or not text:
            return
        self._push_undo()
        self.anim.ease = text
        self._mark_changed()
        self.preview.set_progress(self._progress)

    def _on_direction_changed(self, index: int) -> None:
        if self._updating or index < 0:
            return
        direction = str(self.direction_combo.itemData(index))
        if direction == self.anim.direction:
            return
        self._push_undo("direction")
        self.anim.direction = direction
        self.anim.normalize()
        self.grid.set_direction(self.anim.direction)
        self._sync_direction_ui()
        self._mark_changed()
        self._set_progress(self._progress)
        label = anim_lib.direction_label(self.anim.direction).lower()
        self.show_status(
            f"Direction — the Pos grid now moves {label} across the stage"
        )

    def _on_fade_changed(self, enabled: bool) -> None:
        if self._updating:
            return
        self._push_undo()
        self.anim.fade = bool(enabled)
        self._mark_changed()
        self.preview.set_progress(self._progress)

    def _on_loop_toggled(self, enabled: bool) -> None:
        self._loop = bool(enabled)

    def _on_scrub(self, raw: int) -> None:
        if self._updating:
            return
        self._set_progress(raw / 1000.0, update_slider=False)

    def _switch_section(self, role: str) -> None:
        role = anim_lib.ROLE_OUTRO if role == anim_lib.ROLE_OUTRO else anim_lib.ROLE_INTRO
        if role == self._role and self.project.slot(role) is not None:
            self._sync_role_ui()
            return
        self._stop_playback()
        target = self.project.slot(role)
        if target is None:
            target = self._starter_animation(role)
            self.project.set_slot(role, target)
            self._dirty = True
        self._role = role
        self.anim = target
        self.history.clear()
        self._sync_controls()
        self._update_history_buttons()
        self._update_title()
        if role == anim_lib.ROLE_OUTRO:
            self.show_status(
                "Editing the ending — it plays the path in reverse before the clip leaves"
            )
        else:
            self.show_status(
                "Editing the intro — it runs forward when the clip starts"
            )

    def _sync_direction_ui(self) -> None:
        if self.anim.direction == anim_lib.DIRECTION_LEFT_RIGHT:
            axis = "left/right (top = left)"
        elif self.anim.direction == anim_lib.DIRECTION_RIGHT_LEFT:
            axis = "right/left (top = right)"
        else:
            axis = "up/down (top = up)"
        self.grid_hint.setText(
            f"Columns are time · rows {axis} · click or drag to paint · "
            "right-click clears"
        )
        self.grid.setToolTip(
            f"Pos grid — map where the animation sits at each moment. Rows run {axis}; "
            "the middle row is centre."
        )

    def _sync_role_ui(self) -> None:
        ending = self.anim.role == anim_lib.ROLE_OUTRO
        self.intro_role_button.setText(
            "Intro · plays first" if self.project.intro is not None else "Intro · empty"
        )
        self.outro_role_button.setText(
            "Ending · plays last" if self.project.outro is not None else "Ending · empty"
        )
        self.intro_role_button.setChecked(not ending)
        self.outro_role_button.setChecked(ending)
        if ending:
            self.role_badge.setText("ENDING")
            self.role_badge.setStyleSheet(
                "QLabel { background: #221b38; border: 1px solid #4a3a78;"
                " border-radius: 7px; color: #b9a6ff; font-size: 8px;"
                " font-weight: 700; padding: 0 8px; }"
            )
            self.role_badge.setToolTip("This motion plays as the clip finishes")
            self.fade_check.setText("Fade out with the motion")
            self.fade_check.setToolTip(
                "Fade the clip out as the ending motion runs"
            )
            self.duration_spin.setToolTip("How long the exit motion lasts, measured from the clip end")
        else:
            self.role_badge.setText("INTRO")
            self.role_badge.setStyleSheet(
                "QLabel { background: #3a1c27; border: 1px solid #7a2f43;"
                " border-radius: 7px; color: #ff9ab3; font-size: 8px;"
                " font-weight: 700; padding: 0 8px; }"
            )
            self.role_badge.setToolTip("This motion plays when a clip starts")
            self.fade_check.setText("Fade in with the motion")
            self.fade_check.setToolTip(
                "Multiply the clip's opacity by the motion progress"
            )
            self.duration_spin.setToolTip("How long the entrance motion lasts")

    def _set_progress(self, progress: float, update_slider: bool = True) -> None:
        self._progress = max(0.0, min(1.0, float(progress)))
        self.preview.set_progress(self._progress)
        self.grid.set_playhead(
            1.0 - self._progress
            if self.anim.role == anim_lib.ROLE_OUTRO
            else self._progress
        )
        if update_slider:
            self._updating = True
            try:
                self.progress_slider.setValue(int(round(self._progress * 1000)))
            finally:
                self._updating = False
        elapsed = self._progress * self.anim.duration
        self.time_label.setText(f"{elapsed:.2f} / {self.anim.duration:.2f} s")

    def _sync_controls(self, reset_progress: bool = True) -> None:
        self._updating = True
        try:
            self.name_edit.setText(self.project.name)
            self.author_edit.setText(self.anim.author)
            self.description_edit.setText(self.anim.description)
            self.duration_spin.setValue(self.anim.duration)
            index = self.ease_combo.findText(self.anim.ease)
            self.ease_combo.setCurrentIndex(index if index >= 0 else 0)
            direction_index = self.direction_combo.findData(self.anim.direction)
            self.direction_combo.setCurrentIndex(
                direction_index if direction_index >= 0 else 0
            )
            self.fade_check.setChecked(self.anim.fade)

            def put(slider: QSlider, label: QLabel, value: float, low, high, fmt) -> None:
                share = 0.0 if high <= low else (value - low) / (high - low)
                slider.setValue(int(round(max(0.0, min(1.0, share)) * 1000)))
                label.setText(fmt(value))

            put(self.travel_slider, self.travel_value, self.anim.travel, 0.0, 1.0,
                lambda value: f"{value * 100:.0f}%")
            put(self.xfrom_slider, self.xfrom_value, self.anim.x_from, -1.0, 1.0,
                lambda value: f"{value * 100:+.0f}%")
            put(self.xto_slider, self.xto_value, self.anim.x_to, -1.0, 1.0,
                lambda value: f"{value * 100:+.0f}%")
            put(self.zoom_slider, self.zoom_value, self.anim.zoom_from, 0.2, 2.5,
                lambda value: f"{value * 100:.0f}%")
            put(self.spin_slider, self.spin_value, self.anim.spin_from, -180.0,
                180.0, lambda value: f"{value:+.0f}°")

            self.preview.set_animation(self.anim)
            self.grid.cell = max(16, min(30, 680 // max(1, self.anim.cols)))
            self.grid.set_animation(self.anim, self.anim.pos)
            self._sync_direction_ui()
            self._sync_role_ui()
            if reset_progress:
                self._progress = 0.0
            self._set_progress(self._progress)
        finally:
            self._updating = False

    # -- undo / redo -----------------------------------------------------
    def undo(self) -> None:
        state = self.history.undo(self.anim.to_dict())
        if state is None:
            self.show_status("Nothing to undo")
            return
        self.anim = anim_lib.Animation.from_dict(state)
        self.project.set_slot(self._role, self.anim)
        self._sync_controls(reset_progress=False)
        self._dirty = True
        self._update_title()
        self._update_history_buttons()
        self.show_status("Undo")

    def redo(self) -> None:
        state = self.history.redo(self.anim.to_dict())
        if state is None:
            self.show_status("Nothing to redo")
            return
        self.anim = anim_lib.Animation.from_dict(state)
        self.project.set_slot(self._role, self.anim)
        self._sync_controls(reset_progress=False)
        self._dirty = True
        self._update_title()
        self._update_history_buttons()
        self.show_status("Redo")

    def _update_history_buttons(self) -> None:
        self.undo_button.setEnabled(self.history.can_undo)
        self.redo_button.setEnabled(self.history.can_redo)

    # -- playback --------------------------------------------------------
    def toggle_play(self) -> None:
        if self._playing:
            self._stop_playback()
            return
        if self._progress >= 0.999:
            self._set_progress(0.0)
        self._playing = True
        self.play_button.setIcon(make_icon("pause", "#14141b"))
        self.play_button.setToolTip("Pause the preview (Space)")
        self._timer.start()
        self.show_status("Playing the preview")

    def _stop_playback(self) -> None:
        self._timer.stop()
        self._playing = False
        self.play_button.setIcon(make_icon("play", "#14141b"))
        self.play_button.setToolTip("Play the preview (Space)")

    def _rewind(self) -> None:
        self._stop_playback()
        self._set_progress(0.0)

    def _tick(self) -> None:
        duration = max(0.1, self.anim.duration)
        self._set_progress(self._progress + 0.033 / duration)
        if self._progress >= 1.0:
            if self._loop:
                self._set_progress(0.0)
            else:
                self._set_progress(1.0)
                self._stop_playback()

    # -- grid tools ------------------------------------------------------
    def grid_clear(self) -> None:
        self.grid.clear()

    def grid_reverse(self) -> None:
        self.grid.reverse()

    def grid_mirror(self) -> None:
        self.grid.mirror()

    def grid_random(self) -> None:
        self.grid.randomize()

    def _apply_grid_values(self, values: list[int], message: str) -> None:
        self._push_undo("grid")
        self.grid.set_values(values)
        self.anim.pos = self.grid.values()
        self._mark_changed()
        self._set_progress(self._progress)
        self.show_status(message)

    def grid_even_out(self) -> None:
        values = self.grid.values()
        filled = [index for index, value in enumerate(values) if value >= 0]
        if len(filled) < 2:
            self.show_status("Paint at least two columns before evening out the path")
            return
        first, last = filled[0], filled[-1]
        start, end = values[first], values[last]
        rows = max(1, self.anim.rows - 1)
        ramp = [
            max(0, min(rows, round(start + (end - start) * (col - first) / (last - first))))
            for col in range(len(values))
        ]
        self._apply_grid_values(ramp, "Evened out the path")

    def grid_smooth(self) -> None:
        values = self.grid.values()
        smoothed = list(values)
        for col in range(1, len(values) - 1):
            window = values[col - 1 : col + 2]
            if any(value < 0 for value in window):
                continue
            smoothed[col] = round(sum(window) / 3)
        if smoothed == values:
            self.show_status("Nothing to smooth — clear a step in the path first")
            return
        self._apply_grid_values(smoothed, "Smoothed the path")

    def grid_lift(self) -> None:
        values = self.grid.values()
        lifted = [-1 if value < 0 else max(0, value - 1) for value in values]
        if lifted == values:
            self.show_status("The path is already at the top")
            return
        self._apply_grid_values(lifted, "Lifted the path one row")

    def grid_drop(self) -> None:
        values = self.grid.values()
        bottom = max(0, self.anim.rows - 1)
        dropped = [-1 if value < 0 else min(bottom, value + 1) for value in values]
        if dropped == values:
            self.show_status("The path is already at the bottom")
            return
        self._apply_grid_values(dropped, "Dropped the path one row")

    # -- project files ---------------------------------------------------
    def _default_project_path(self) -> Path:
        if self._project_path is not None:
            return self._project_path
        return anim_lib.projects_dir() / (
            anim_lib.safe_stem(self.project.name) + AUTHOR_PROJECT_EXTENSION
        )

    def save_project(self) -> bool:
        self._ensure_project_name()
        target = self._default_project_path()
        try:
            saved = anim_lib.save_project(self.project, target)
        except OSError as exc:
            QMessageBox.warning(self, "Save project", str(exc))
            return False
        self._project_path = saved
        self._last_dir = saved.parent
        self._dirty = False
        self._update_title()
        self._refresh_projects()
        self.show_status(f"Saved project “{self.project.name}”")
        return True

    def save_project_as(self) -> bool:
        self._ensure_project_name()
        default = self._default_project_path()
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save project as",
            str(default),
            AUTHOR_PROJECT_FILTER,
        )
        if not path:
            return False
        target = Path(path)
        if target.suffix.lower() != AUTHOR_PROJECT_EXTENSION:
            target = target.with_suffix(AUTHOR_PROJECT_EXTENSION)
        try:
            saved = anim_lib.save_project(self.project, target)
        except OSError as exc:
            QMessageBox.warning(self, "Save project", str(exc))
            return False
        self._project_path = saved
        self._last_dir = saved.parent
        self._dirty = False
        self._update_title()
        self._refresh_projects()
        self.show_status(f"Saved project “{self.project.name}”")
        return True

    def build_project(self) -> bool:
        if not hasattr(self, "_stack") or self._stack.currentWidget() is self._start_page:
            return False
        self._stop_playback()
        self._ensure_project_name()
        target = self._default_project_path()
        try:
            saved = anim_lib.save_project(self.project, target)
        except OSError as exc:
            QMessageBox.warning(self, "Build project", str(exc))
            return False
        self._project_path = saved
        self._last_dir = saved.parent
        try:
            for animation in self.project.motions():
                anim_lib.install_animation(animation)
        except OSError as exc:
            QMessageBox.warning(self, "Build project", str(exc))
            return False
        self._dirty = False
        self._refresh_library()
        self._refresh_projects()
        self._show_start()
        roles = " and ".join(
            anim_lib.role_label(animation.role).lower()
            for animation in self.project.motions()
        )
        self.show_status(
            f"Built “{self.project.name}” — saved the project and installed the {roles}"
        )
        return True

    def open_project(self) -> None:
        if self._stack.currentWidget() is self._editor_page and not self.maybe_save():
            return
        start = self._last_dir if self._last_dir.exists() else anim_lib.projects_dir()
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open project",
            str(start),
            AUTHOR_PROJECT_FILTER + ";;JSON (*.json);;All files (*.*)",
        )
        if not path:
            return
        self._open_project_path(Path(path), ask_save=False)

    def _open_project_path(self, path: Path, ask_save: bool = True) -> bool:
        if (
            ask_save
            and self._stack.currentWidget() is self._editor_page
            and not self.maybe_save()
        ):
            return False
        try:
            project = anim_lib.load_project(path)
        except ValueError as exc:
            QMessageBox.warning(self, "Open project", str(exc))
            return False
        self.project = project
        self._role = (
            anim_lib.ROLE_INTRO if project.intro is not None else anim_lib.ROLE_OUTRO
        )
        self.anim = project.slot(self._role)
        self._project_path = Path(path)
        self._last_dir = self._project_path.parent
        self._dirty = False
        self.history.clear()
        self._sync_controls()
        self._update_history_buttons()
        self._show_editor()
        self.show_status(f"Opened project “{self.project.name}”")
        return True

    def import_animation(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Import motion",
            str(self._last_anim_dir),
            ANIM_FILTER + ";;JSON (*.json);;All files (*.*)",
        )
        if not path:
            return
        try:
            animation = anim_lib.load_animation(path)
        except ValueError as exc:
            QMessageBox.warning(self, "Import motion", str(exc))
            return
        label = animation.name
        self._push_undo("import")
        self.project.set_slot(self._role, animation)
        self.anim = self.project.slot(self._role)
        self._last_anim_dir = Path(path).parent
        self._dirty = True
        self._sync_controls()
        self._update_history_buttons()
        self._show_editor()
        self.show_status(
            f"Imported “{label}” into the {anim_lib.role_label(self._role).lower()}"
        )

    def load_preset(self, preset: anim_lib.Animation) -> None:
        if preset.role != self._role:
            self._switch_section(preset.role)
        self._push_undo("preset")
        author = self.anim.author
        clone = preset.clone()
        clone.author = author
        self.project.set_slot(self._role, clone)
        self.anim = self.project.slot(self._role)
        self._dirty = True
        self._sync_controls()
        self._show_editor()
        self.show_status(
            f"Loaded {anim_lib.role_label(self._role).lower()} preset "
            f"“{preset.name}” into this project"
        )

    def maybe_save(self) -> bool:
        if not self._dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("Unsaved project")
        box.setText("Save your project before leaving?")
        box.setStandardButtons(
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        box.setDefaultButton(QMessageBox.StandardButton.Save)
        answer = box.exec()
        if answer == QMessageBox.StandardButton.Cancel:
            return False
        if answer == QMessageBox.StandardButton.Save:
            return self.save_project()
        return True

    def _refresh_library(self) -> None:
        selected = self.library_combo.currentData()
        self.library_combo.clear()
        for path, animation in anim_lib.list_animation_files():
            self.library_combo.addItem(
                f"{anim_lib.display_name(animation)} · {animation.duration:.2f} s",
                str(path),
            )
        if self.library_combo.count() == 0:
            self.library_combo.addItem("No installed animations yet", "")
        if selected:
            index = self.library_combo.findData(selected)
            if index >= 0:
                self.library_combo.setCurrentIndex(index)
        self._update_start_note()

    def refresh_library(self) -> None:
        self._refresh_library()
        self.show_status("Library refreshed")

    def load_library_item(self) -> None:
        path_text = self.library_combo.currentData()
        if not path_text:
            return
        path = Path(str(path_text))
        try:
            animation = anim_lib.load_animation(path)
        except ValueError as exc:
            QMessageBox.warning(self, "Load animation", str(exc))
            return
        label = animation.name
        self._push_undo("library")
        self.project.set_slot(self._role, animation)
        self.anim = self.project.slot(self._role)
        self._dirty = True
        self._sync_controls()
        self._update_history_buttons()
        self._show_editor()
        self.show_status(
            f"Loaded “{label}” into the {anim_lib.role_label(self._role).lower()}"
        )

    # -- window ----------------------------------------------------------
    def _update_title(self) -> None:
        suffix = " *" if self._dirty else ""
        if hasattr(self, "_stack") and self._stack.currentWidget() is self._start_page:
            self.setWindowTitle(
                f"{APP_NAME} — Editor Authors — Animation projects"
            )
            return
        role = anim_lib.role_label(self._role)
        self.setWindowTitle(
            f"{APP_NAME} — Editor Authors — {self.project.name}{suffix} — {role}"
        )

    def show_status(self, message: str) -> None:
        self.status_label.setText(message)

    def _show_shortcuts(self) -> None:
        rows = [
            ("Play / pause", "Space"),
            ("Stop and rewind", "Esc"),
            ("Undo / redo", "Ctrl + Z / Ctrl + Shift + Z"),
            ("Projects menu", "Ctrl + Shift + N"),
            ("New / open project", "Ctrl + N / Ctrl + O"),
            ("Save / save as", "Ctrl + S / Ctrl + Shift + S"),
            ("Build project", "Ctrl + B"),
            ("Import motion into this section", "Ctrl + I"),
            ("Switch intro / ending", "Project sections"),
            ("Role and extra grid tools", "Grid tools"),
        ]
        text = "\n".join(f"{key:>30}    {action}" for action, key in rows)
        box = QMessageBox(self)
        box.setWindowTitle("Keyboard shortcuts")
        box.setText("Editor Authors shortcuts")
        box.setInformativeText(text)
        box.exec()

    def _about(self) -> None:
        QMessageBox.about(
            self,
            "About Editor Authors",
            f"<b>Editor Authors</b> v{VERSION}<br><br>"
            "Each project holds an intro that plays when a clip appears and an "
            "ending that plays as it leaves. Paint both on the Pos grid, preview "
            "them on a 16:9 stage, then press <b>Build</b> to save the project "
            "and install both motions as <code>.cmanim</code> files.<br><br>"
            "The Pos grid maps time (columns) against position (rows); easing, "
            "drift, zoom, spin and fade finish the move. Endings sample the same "
            "path in reverse near the end of a clip.<br><br>"
            "Projects folder:<br><code>"
            f"{anim_lib.projects_dir()}</code><br><br>"
            "Animations folder:<br><code>"
            f"{anim_lib.animations_dir()}</code>",
        )

    def keyPressEvent(self, event) -> None:  # noqa: N802 - Qt override
        if hasattr(self, "_stack") and self._stack.currentWidget() is self._start_page:
            return super().keyPressEvent(event)
        focus = QApplication.focusWidget()
        editing = isinstance(
            focus, (QLineEdit, QDoubleSpinBox, QComboBox, QSlider)
        )
        if not editing:
            if event.key() == Qt.Key.Key_Space:
                self.toggle_play()
                return
            if event.key() == Qt.Key.Key_Escape:
                self._rewind()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._stop_playback()
        if self.maybe_save():
            event.accept()
        else:
            event.ignore()