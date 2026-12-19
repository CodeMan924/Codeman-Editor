"""Project media bin with thumbnails, double-click and drag-to-timeline."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw
from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QDesktopServices, QDrag, QIcon
from PySide6.QtCore import QUrl
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..config import MIME_MEDIA
from ..media import media_thumbnail
from ..model import MediaItem, Project
from ..render import get_font
from ..utils import fmt_duration
from .icons import make_icon
from .qt_utils import pil_to_pixmap


class MediaList(QListWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setViewMode(QListWidget.ViewMode.IconMode)
        self.setIconSize(QSize(160, 90))
        self.setGridSize(QSize(178, 136))
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setMovement(QListWidget.Movement.Static)
        self.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.setSpacing(3)
        self.setWordWrap(True)
        self.setDragEnabled(True)
        self.setUniformItemSizes(True)

    def startDrag(self, supported_actions) -> None:  # noqa: N802 - Qt override
        item = self.currentItem()
        if item is None:
            return
        media_id = item.data(Qt.ItemDataRole.UserRole)
        if not media_id:
            return
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_MEDIA, str(media_id).encode("utf-8"))
        drag.setMimeData(mime)
        pixmap = item.icon().pixmap(QSize(150, 84))
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(pixmap.width() // 2, pixmap.height() // 2))
        drag.exec(Qt.DropAction.CopyAction)


class MediaPool(QWidget):
    importRequested = Signal()
    mediaActivated = Signal(str)
    addRequested = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(False)
        self._project: Project | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 8)
        root.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(2, 0, 2, 0)
        title = QLabel("MEDIA")
        title.setObjectName("PanelTitle")
        self.count_label = QLabel("0 items")
        self.count_label.setObjectName("Muted")
        add_button = QToolButton()
        add_button.setIcon(make_icon("plus"))
        add_button.setIconSize(QSize(16, 16))
        add_button.setToolTip("Import video, images or audio")
        add_button.clicked.connect(self.importRequested.emit)
        header.addWidget(title)
        header.addSpacing(6)
        header.addWidget(self.count_label)
        header.addStretch(1)
        header.addWidget(add_button)
        root.addLayout(header)

        self.list = MediaList()
        self.list.itemDoubleClicked.connect(self._on_double_click)
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._on_context_menu)
        root.addWidget(self.list, 1)

        self.empty_label = QLabel(
            "No media yet.\n\nClick + to import video,\nimages or audio."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setObjectName("Muted")
        self.empty_label.setWordWrap(True)
        self.empty_label.setMinimumHeight(160)
        root.addWidget(self.empty_label, 1)

        hint = QLabel("Drag onto the timeline or double-click to add.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        root.addWidget(hint)

        self._update_empty_state(0)

    # -- data --------------------------------------------------------------
    def refresh(self, project: Project) -> None:
        self._project = project
        current = self.list.currentItem()
        selected_id = current.data(Qt.ItemDataRole.UserRole) if current else None
        self.list.clear()
        for media in project.media.values():
            item = QListWidgetItem()
            item.setText(media.name)
            item.setIcon(self._make_icon(media))
            item.setData(Qt.ItemDataRole.UserRole, media.id)
            item.setToolTip(self._tooltip(media))
            if media.missing:
                item.setForeground(Qt.GlobalColor.gray)
            self.list.addItem(item)
            if media.id == selected_id:
                self.list.setCurrentItem(item)
        self.count_label.setText(
            f"{len(project.media)} item{'s' if len(project.media) != 1 else ''}"
        )
        self._update_empty_state(len(project.media))

    def _update_empty_state(self, count: int) -> None:
        self.list.setVisible(count > 0)
        self.empty_label.setVisible(count == 0)

    def _tooltip(self, media: MediaItem) -> str:
        if media.kind == "audio":
            details = f"Audio · {fmt_duration(media.duration)}"
        else:
            details = (
                f"{media.kind.title()} · {media.width}×{media.height} · "
                f"{fmt_duration(media.duration)}"
            )
        if media.missing:
            details += "\nFile is missing"
        return f"{media.name}\n{details}\n{media.path}"

    def _make_icon(self, media: MediaItem) -> QIcon:
        canvas = Image.new("RGB", (160, 90), (13, 13, 17))
        thumb = media_thumbnail(media, 82)
        if thumb is None:
            draw = ImageDraw.Draw(canvas)
            font = get_font("Segoe UI", 12, True, False)
            draw.text((80, 45), "OFFLINE", font=font, anchor="mm", fill=(255, 110, 120))
            return QIcon(pil_to_pixmap(canvas))

        thumb.thumbnail((158, 86), Image.LANCZOS)
        canvas.paste(thumb, ((160 - thumb.width) // 2, (90 - thumb.height) // 2))

        base = canvas.convert("RGBA")
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        if media.kind == "image":
            badge = "IMG"
        else:
            seconds = max(0, int(round(media.duration)))
            badge = f"{seconds // 60}:{seconds % 60:02d}"
        font = get_font("Segoe UI", 11, True, False)
        bbox = draw.textbbox((0, 0), badge, font=font)
        text_w = bbox[2] - bbox[0]
        text_h = bbox[3] - bbox[1]
        pad_x, pad_y = 6, 3
        rect = (160 - text_w - pad_x * 2 - 4, 90 - text_h - pad_y * 2 - 3,
                160 - 4, 90 - 3)
        draw.rounded_rectangle(rect, radius=4, fill=(6, 6, 10, 185))
        draw.text(
            (rect[0] + pad_x, rect[1] + pad_y - bbox[1] + 1),
            badge,
            font=font,
            fill=(240, 240, 250, 255),
        )
        return QIcon(pil_to_pixmap(Image.alpha_composite(base, overlay).convert("RGB")))

    # -- interactions ------------------------------------------------------
    def _on_double_click(self, item: QListWidgetItem) -> None:
        media_id = item.data(Qt.ItemDataRole.UserRole)
        if media_id:
            self.mediaActivated.emit(str(media_id))

    def _on_context_menu(self, pos: QPoint) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        media_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        media = self._project.media.get(media_id) if self._project else None
        menu = QMenu(self)
        add_action = menu.addAction("Add to timeline")
        menu.addSeparator()
        reveal_action = menu.addAction("Reveal in Explorer")
        chosen = menu.exec(self.list.mapToGlobal(pos))
        if chosen is add_action and media_id:
            self.addRequested.emit(media_id)
        elif chosen is reveal_action and media:
            path = Path(media.path)
            if path.exists():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent)))