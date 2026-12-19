"""Global constants, file locations and shared configuration."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Codeman's Editor"
VERSION = "1.0.0"
TAGLINE = "Cut. Blend. Create."

PACKAGE_DIR = Path(__file__).resolve().parent
ROOT_DIR = PACKAGE_DIR.parent

_local_appdata = os.environ.get("LOCALAPPDATA")
CACHE_DIR = (
    Path(_local_appdata) / "CodemanEditor"
    if _local_appdata
    else Path.home() / ".codeman-editor"
)
THUMB_DIR = CACHE_DIR / "thumbs"

DOCUMENTS_DIR = Path.home() / "Documents"
APP_DOCUMENTS_DIR = DOCUMENTS_DIR / "Codeman's Editor"
PROJECTS_DIR = APP_DOCUMENTS_DIR / "projects"
EXPORTS_DIR = APP_DOCUMENTS_DIR / "exports"
AUTOSAVE_DIR = APP_DOCUMENTS_DIR / "Auto-Save"
AUTOSAVE_FILE = AUTOSAVE_DIR / "recovery.cmed"
SONGS_DIR = APP_DOCUMENTS_DIR / "songs"
ANIMATIONS_DIR = APP_DOCUMENTS_DIR / "animations"
AUTHOR_PROJECTS_DIR = APP_DOCUMENTS_DIR / "author projects"

for _directory in (
    CACHE_DIR,
    THUMB_DIR,
    PROJECTS_DIR,
    EXPORTS_DIR,
    AUTOSAVE_DIR,
    SONGS_DIR,
    ANIMATIONS_DIR,
    AUTHOR_PROJECTS_DIR,
):
    try:
        _directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass

VIDEO_EXTS = {
    ".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm", ".wmv",
    ".flv", ".mpg", ".mpeg", ".mts", ".m2ts", ".3gp", ".ogv",
}
IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp",
    ".tif", ".tiff", ".jp2", ".heic",
}
AUDIO_EXTS = {
    ".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg",
    ".opus", ".wma", ".aiff", ".aif",
}

PREVIEW_MAX_DIM = 720
PREVIEW_FAST_MAX_DIM = 480
CPU_GPU_DOCS_URL = (
    "https://sites.google.com/view/codemanseditor/cpugpu-documentation"
)
ACCELERATION_LOADING_MS = 1300
MIN_CLIP_DURATION = 0.1
DEFAULT_IMAGE_DURATION = 5.0
DEFAULT_TEXT_DURATION = 3.0

TRACK_HEIGHTS = {"video": 62, "text": 46, "audio": 46}
TRACK_GAP = 6
TIMELINE_HEADER_WIDTH = 150
TIMELINE_RULER_HEIGHT = 26
TIMELINE_MIN_SPAN = 30.0

MIME_MEDIA = "application/x-codeman-media"

PROJECT_EXTENSION = ".cmed"
PROJECT_FILTER = "Codeman's Editor project (*.cmed)"

SONG_EXTENSION = ".cmsong"
SONG_FILTER = "Codeman's song (*.cmsong)"

ANIM_EXTENSION = ".cmanim"
ANIM_FILTER = "Codeman's animation (*.cmanim)"

AUTHOR_PROJECT_EXTENSION = ".cmanimproj"
AUTHOR_PROJECT_FILTER = "Codeman's animation project (*.cmanimproj)"

SUPPORTED_FILTER = (
    "All supported media (*.mp4 *.mov *.m4v *.mkv *.avi *.webm *.wmv *.flv *.mpg "
    "*.mpeg *.mts *.m2ts *.3gp *.ogv *.png *.jpg *.jpeg *.bmp *.gif *.webp "
    "*.tif *.tiff *.jp2 *.heic *.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus "
    "*.wma *.aiff *.aif);;"
    "Video (*.mp4 *.mov *.m4v *.mkv *.avi *.webm *.wmv *.flv *.mpg *.mpeg *.mts *.m2ts *.3gp *.ogv);;"
    "Images (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff *.jp2 *.heic);;"
    "Audio (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma *.aiff *.aif);;"
    "All files (*.*)"
)

# Cosmetic palette used by the timeline and custom painters.
COLOR_BG = "#0c0c11"
COLOR_PANEL = "#14141b"
COLOR_PANEL_ALT = "#17171f"
COLOR_BORDER = "#252533"
COLOR_TEXT = "#e9e9f2"
COLOR_MUTED = "#8d8da2"
COLOR_ACCENT = "#7b61ff"
COLOR_ACCENT_SOFT = "#9d8cff"
COLOR_PLAYHEAD = "#ffffff"
COLOR_SNAP = "#ffd166"
CLIP_COLORS = {
    "video": ("#2c3350", "#3b4570"),
    "image": ("#2f3348", "#41496b"),
    "text": ("#3c2a55", "#563b78"),
    "audio": ("#1d3a35", "#2a554b"),
}