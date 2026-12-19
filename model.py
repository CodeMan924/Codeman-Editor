"""Project data model: media items, tracks, clips, undo history."""
from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .utils import clamp


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def default_filters() -> dict[str, Any]:
    return {
        "brightness": 1.0,
        "contrast": 1.0,
        "saturation": 1.0,
        "warmth": 0.0,
        "sharpness": 1.0,
        "blur": 0.0,
        "grayscale": False,
        "vignette": 0.0,
        "fade_in": 0.0,
        "fade_out": 0.0,
    }


def _f(data: dict, key: str, default: float) -> float:
    try:
        return float(data.get(key, default))
    except (TypeError, ValueError):
        return default


def _b(data: dict, key: str, default: bool) -> bool:
    value = data.get(key, default)
    return bool(value)


def _s(data: dict, key: str, default: str) -> str:
    value = data.get(key, default)
    return value if isinstance(value, str) else default


@dataclass
class Grade:
    """Project-wide color grade, applied to the whole video or a time range."""

    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    warmth: float = 0.0
    sharpness: float = 1.0
    vignette: float = 0.0
    grayscale: bool = False
    scope: str = "full"  # full | range
    start: float = 0.0
    end: float = 0.0  # 0 = until the end of the video

    def filter_values(self) -> dict[str, Any]:
        return {
            "brightness": self.brightness,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "warmth": self.warmth,
            "sharpness": self.sharpness,
            "vignette": self.vignette,
            "grayscale": self.grayscale,
        }

    def active_at(self, t: float) -> bool:
        if self.scope != "range":
            return True
        if t < self.start - 1e-9:
            return False
        return self.end <= 0.0 or t < self.end - 1e-9

    def is_neutral(self) -> bool:
        return (
            abs(self.brightness - 1.0) < 0.005
            and abs(self.contrast - 1.0) < 0.005
            and abs(self.saturation - 1.0) < 0.005
            and abs(self.warmth) < 0.005
            and abs(self.sharpness - 1.0) < 0.005
            and self.vignette < 0.005
            and not self.grayscale
        )

    def reset(self) -> None:
        defaults = Grade()
        self.brightness = defaults.brightness
        self.contrast = defaults.contrast
        self.saturation = defaults.saturation
        self.warmth = defaults.warmth
        self.sharpness = defaults.sharpness
        self.vignette = defaults.vignette
        self.grayscale = defaults.grayscale

    def to_dict(self) -> dict[str, Any]:
        return {
            "brightness": self.brightness,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "warmth": self.warmth,
            "sharpness": self.sharpness,
            "vignette": self.vignette,
            "grayscale": self.grayscale,
            "scope": self.scope,
            "start": self.start,
            "end": self.end,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Grade":
        if not isinstance(data, dict):
            return cls()
        scope = _s(data, "scope", "full")
        return cls(
            brightness=clamp(_f(data, "brightness", 1.0), 0.0, 2.0),
            contrast=clamp(_f(data, "contrast", 1.0), 0.0, 2.0),
            saturation=clamp(_f(data, "saturation", 1.0), 0.0, 2.0),
            warmth=clamp(_f(data, "warmth", 0.0), -1.0, 1.0),
            sharpness=clamp(_f(data, "sharpness", 1.0), 0.0, 2.0),
            vignette=clamp(_f(data, "vignette", 0.0), 0.0, 1.0),
            grayscale=_b(data, "grayscale", False),
            scope=scope if scope in ("full", "range") else "full",
            start=max(0.0, _f(data, "start", 0.0)),
            end=max(0.0, _f(data, "end", 0.0)),
        )


@dataclass
class MediaItem:
    id: str
    path: str
    name: str
    kind: str  # video | image | audio
    duration: float
    width: int = 0
    height: int = 0
    fps: float = 30.0
    has_audio: bool = False
    missing: bool = False

    @property
    def is_visual(self) -> bool:
        return self.kind in ("video", "image")

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "name": self.name,
            "kind": self.kind,
            "duration": self.duration,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "has_audio": self.has_audio,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MediaItem":
        path = _s(data, "path", "")
        return cls(
            id=_s(data, "id", new_id()),
            path=path,
            name=_s(data, "name", Path(path).name if path else "Media"),
            kind=_s(data, "kind", "video"),
            duration=max(0.0, _f(data, "duration", 0.0)),
            width=int(_f(data, "width", 0)),
            height=int(_f(data, "height", 0)),
            fps=max(1.0, _f(data, "fps", 30.0)),
            has_audio=_b(data, "has_audio", False),
            missing=bool(path) and not Path(path).exists(),
        )


@dataclass
class TextStyle:
    text: str = "Your text here"
    font: str = "Arial"
    size: int = 84
    color: str = "#FFFFFF"
    bold: bool = True
    italic: bool = False
    stroke_color: str = "#000000"
    stroke_width: int = 0
    align: str = "center"  # left | center | right
    animation: str = "none"  # none | fade | slide | pop | anim:<name>
    shadow: bool = False
    x: float = 0.5
    y: float = 0.5
    voice: str = ""
    voice_rate: int = 0
    voice_style: str = "natural"
    voice_volume: float = 1.0
    voice_clip_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "font": self.font,
            "size": self.size,
            "color": self.color,
            "bold": self.bold,
            "italic": self.italic,
            "stroke_color": self.stroke_color,
            "stroke_width": self.stroke_width,
            "align": self.align,
            "animation": self.animation,
            "shadow": self.shadow,
            "x": self.x,
            "y": self.y,
            "voice": self.voice,
            "voice_rate": self.voice_rate,
            "voice_style": self.voice_style,
            "voice_volume": self.voice_volume,
            "voice_clip_id": self.voice_clip_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "TextStyle":
        if not data:
            return cls()
        animation = _s(data, "animation", "none")
        if animation not in ("none", "fade", "slide", "pop") and not animation.startswith(
            "anim:"
        ):
            animation = "none"
        return cls(
            text=_s(data, "text", "Your text here"),
            font=_s(data, "font", "Arial"),
            size=int(_f(data, "size", 84)),
            color=_s(data, "color", "#FFFFFF"),
            bold=_b(data, "bold", True),
            italic=_b(data, "italic", False),
            stroke_color=_s(data, "stroke_color", "#000000"),
            stroke_width=int(_f(data, "stroke_width", 0)),
            align=_s(data, "align", "center"),
            animation=animation,
            shadow=_b(data, "shadow", False),
            x=clamp(_f(data, "x", 0.5), 0.0, 1.0),
            y=clamp(_f(data, "y", 0.5), 0.0, 1.0),
            voice=_s(data, "voice", ""),
            voice_rate=int(clamp(_f(data, "voice_rate", 0), -10, 10)),
            voice_style=_s(data, "voice_style", "natural"),
            voice_volume=clamp(_f(data, "voice_volume", 1.0), 0.0, 2.0),
            voice_clip_id=(
                data.get("voice_clip_id")
                if isinstance(data.get("voice_clip_id"), str)
                else None
            ),
        )

    def clone(self) -> "TextStyle":
        return TextStyle.from_dict(self.to_dict())


@dataclass
class Clip:
    id: str
    kind: str  # video | image | text | audio
    start: float
    duration: float
    media_id: str | None = None
    name: str = ""
    source_in: float = 0.0
    speed: float = 1.0
    volume: float = 1.0
    opacity: float = 1.0
    scale: float = 1.0
    pos_x: float = 0.0
    pos_y: float = 0.0
    rotation: float = 0.0
    flip_h: bool = False
    flip_v: bool = False
    fill: bool = False
    filters: dict[str, Any] = field(default_factory=default_filters)
    text: TextStyle | None = None
    animation: str = "none"  # none | anim:<name>
    anim_pos: list[int] = field(default_factory=list)
    anim_direction: str = "auto"  # auto | up-down | left-right | right-left

    @property
    def end(self) -> float:
        return self.start + self.duration

    @property
    def is_visual(self) -> bool:
        return self.kind in ("video", "image", "text")

    def clone(self, **overrides: Any) -> "Clip":
        data = self.to_dict()
        data.update(overrides)
        if "text" in overrides and isinstance(overrides["text"], TextStyle):
            data["text"] = overrides["text"].to_dict()
        return Clip.from_dict(data)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "start": self.start,
            "duration": self.duration,
            "media_id": self.media_id,
            "name": self.name,
            "source_in": self.source_in,
            "speed": self.speed,
            "volume": self.volume,
            "opacity": self.opacity,
            "scale": self.scale,
            "pos_x": self.pos_x,
            "pos_y": self.pos_y,
            "rotation": self.rotation,
            "flip_h": self.flip_h,
            "flip_v": self.flip_v,
            "fill": self.fill,
            "filters": dict(self.filters),
            "text": self.text.to_dict() if self.text else None,
            "animation": self.animation,
            "anim_pos": list(self.anim_pos),
            "anim_direction": self.anim_direction,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Clip":
        filters = default_filters()
        raw_filters = data.get("filters")
        if isinstance(raw_filters, dict):
            filters.update(raw_filters)
        filters["grayscale"] = bool(filters.get("grayscale", False))
        text = TextStyle.from_dict(data.get("text")) if data.get("text") else None
        animation = _s(data, "animation", "none")
        if animation != "none" and not animation.startswith("anim:"):
            animation = "none"
        anim_pos: list[int] = []
        raw_pos = data.get("anim_pos")
        if isinstance(raw_pos, list):
            for value in raw_pos[:64]:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    anim_pos.append(-1)
                else:
                    anim_pos.append(max(-1, min(31, int(value))))
        anim_direction = _s(data, "anim_direction", "auto")
        if anim_direction not in ("auto", "up-down", "left-right", "right-left"):
            anim_direction = "auto"
        return cls(
            id=_s(data, "id", new_id()),
            kind=_s(data, "kind", "video"),
            start=max(0.0, _f(data, "start", 0.0)),
            duration=max(0.05, _f(data, "duration", 1.0)),
            media_id=data.get("media_id") if isinstance(data.get("media_id"), str) else None,
            name=_s(data, "name", ""),
            source_in=max(0.0, _f(data, "source_in", 0.0)),
            speed=clamp(_f(data, "speed", 1.0), 0.1, 10.0),
            volume=clamp(_f(data, "volume", 1.0), 0.0, 2.0),
            opacity=clamp(_f(data, "opacity", 1.0), 0.0, 1.0),
            scale=clamp(_f(data, "scale", 1.0), 0.05, 4.0),
            pos_x=clamp(_f(data, "pos_x", 0.0), -2.0, 2.0),
            pos_y=clamp(_f(data, "pos_y", 0.0), -2.0, 2.0),
            rotation=_f(data, "rotation", 0.0),
            flip_h=_b(data, "flip_h", False),
            flip_v=_b(data, "flip_v", False),
            fill=_b(data, "fill", False),
            filters=filters,
            text=text,
            animation=animation,
            anim_pos=anim_pos,
            anim_direction=anim_direction,
        )


@dataclass
class Track:
    id: str
    name: str
    kind: str  # video | text | audio
    clips: list[Clip] = field(default_factory=list)
    muted: bool = False
    locked: bool = False
    hidden: bool = False

    def add_clip(self, clip: Clip) -> None:
        self.clips.append(clip)
        self.clips.sort(key=lambda c: (c.start, c.id))

    def sort(self) -> None:
        self.clips.sort(key=lambda c: (c.start, c.id))

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "clips": [c.to_dict() for c in self.clips],
            "muted": self.muted,
            "locked": self.locked,
            "hidden": self.hidden,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Track":
        clips = [Clip.from_dict(c) for c in data.get("clips", []) if isinstance(c, dict)]
        clips.sort(key=lambda c: (c.start, c.id))
        return cls(
            id=_s(data, "id", new_id()),
            name=_s(data, "name", "Track"),
            kind=_s(data, "kind", "video"),
            clips=clips,
            muted=_b(data, "muted", False),
            locked=_b(data, "locked", False),
            hidden=_b(data, "hidden", False),
        )


def overlaps(a_start: float, a_end: float, b_start: float, b_end: float) -> bool:
    return a_start < b_end - 1e-6 and b_start < a_end - 1e-6


def find_free_start(
    track: Track,
    desired_start: float,
    duration: float,
    exclude_clip_id: str | None = None,
) -> float:
    """Nudge a placement to the right until it no longer overlaps clips."""
    start = max(0.0, desired_start)
    for _ in range(500):
        collision = None
        for clip in track.clips:
            if clip.id == exclude_clip_id:
                continue
            if overlaps(start, start + duration, clip.start, clip.end):
                collision = clip
                break
        if collision is None:
            return start
        start = collision.end
    return start


def clip_max_duration(project: "Project", clip: Clip) -> float:
    if clip.kind in ("image", "text"):
        return 1e9
    media = project.media.get(clip.media_id or "")
    if media and media.duration > 0:
        remaining = max(0.05, media.duration - clip.source_in)
        return remaining / max(clip.speed, 0.01)
    return 1e9


@dataclass
class Project:
    name: str = "Untitled project"
    width: int = 1920
    height: int = 1080
    fps: int = 30
    background: str = "#000000"
    tracks: list[Track] = field(default_factory=list)
    media: dict[str, MediaItem] = field(default_factory=dict)
    grade: Grade = field(default_factory=Grade)
    markers: list[float] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.tracks:
            self.tracks = [
                Track(new_id(), "Video 1", "video"),
                Track(new_id(), "Text 1", "text"),
                Track(new_id(), "Audio 1", "audio"),
            ]

    # -- queries ---------------------------------------------------------
    @property
    def duration(self) -> float:
        end = 0.0
        for track in self.tracks:
            for clip in track.clips:
                end = max(end, clip.end)
        return end

    def track(self, track_id: str | None) -> Track | None:
        if not track_id:
            return None
        for track in self.tracks:
            if track.id == track_id:
                return track
        return None

    def find_clip(self, clip_id: str) -> tuple[Track, Clip] | None:
        for track in self.tracks:
            for clip in track.clips:
                if clip.id == clip_id:
                    return track, clip
        return None

    def tracks_of_kind(self, kind: str) -> list[Track]:
        return [t for t in self.tracks if t.kind == kind]

    def first_track_of_kind(self, kind: str) -> Track | None:
        for track in self.tracks:
            if track.kind == kind:
                return track
        return None

    def display_tracks(self) -> list[Track]:
        videos = [t for t in self.tracks if t.kind == "video"]
        texts = [t for t in self.tracks if t.kind == "text"]
        audios = [t for t in self.tracks if t.kind == "audio"]
        return list(reversed(videos)) + list(reversed(texts)) + audios

    def composite_tracks(self) -> list[Track]:
        videos = [t for t in self.tracks if t.kind == "video"]
        texts = [t for t in self.tracks if t.kind == "text"]
        return videos + texts

    # -- mutations -------------------------------------------------------
    def add_track(self, kind: str, name: str | None = None) -> Track:
        count = len(self.tracks_of_kind(kind)) + 1
        labels = {"video": "Video", "text": "Text", "audio": "Audio"}
        track = Track(new_id(), name or f"{labels.get(kind, 'Track')} {count}", kind)
        # keep track groups together so z-order stays predictable
        insert_at = len(self.tracks)
        last_kind_index = None
        for index, existing in enumerate(self.tracks):
            if existing.kind == kind:
                last_kind_index = index
        if last_kind_index is not None:
            insert_at = last_kind_index + 1
        else:
            order = {"video": 0, "text": 1, "audio": 2}
            rank = order.get(kind, 3)
            insert_at = 0
            for index, existing in enumerate(self.tracks):
                if order.get(existing.kind, 3) <= rank:
                    insert_at = index + 1
        self.tracks.insert(insert_at, track)
        return track

    def remove_clip(self, clip_id: str) -> tuple[Track, Clip] | None:
        found = self.find_clip(clip_id)
        if not found:
            return None
        track, clip = found
        track.clips.remove(clip)
        return track, clip

    # -- serialization ---------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "codemans-editor",
            "version": 1,
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "fps": self.fps,
            "background": self.background,
            "tracks": [t.to_dict() for t in self.tracks],
            "media": {k: v.to_dict() for k, v in self.media.items()},
            "grade": self.grade.to_dict(),
            "markers": sorted(self.markers),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Project":
        if not isinstance(data, dict):
            raise ValueError("Invalid project data.")
        media: dict[str, MediaItem] = {}
        raw_media = data.get("media", {})
        if isinstance(raw_media, dict):
            for key, value in raw_media.items():
                if isinstance(value, dict):
                    item = MediaItem.from_dict(value)
                    media[key] = item
        tracks = [
            Track.from_dict(t)
            for t in data.get("tracks", [])
            if isinstance(t, dict)
        ]
        markers: list[float] = []
        raw_markers = data.get("markers", [])
        if isinstance(raw_markers, list):
            for value in raw_markers:
                try:
                    moment = float(value)
                except (TypeError, ValueError):
                    continue
                if 0.0 <= moment < 36000.0:
                    markers.append(round(moment, 3))
        markers = sorted(set(markers))
        return cls(
            name=_s(data, "name", "Untitled project"),
            width=max(16, int(_f(data, "width", 1920))),
            height=max(16, int(_f(data, "height", 1080))),
            fps=int(_f(data, "fps", 30)),
            background=_s(data, "background", "#000000"),
            tracks=tracks,
            media=media,
            grade=Grade.from_dict(data.get("grade")),
            markers=markers,
        )


class History:
    """Snapshot-based undo stack with light coalescing for slider drags."""

    def __init__(self, limit: int = 80) -> None:
        self.limit = limit
        self.undo_stack: list[dict[str, Any]] = []
        self.redo_stack: list[dict[str, Any]] = []
        self._last_key: str | None = None
        self._last_time = 0.0

    def clear(self) -> None:
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._last_key = None
        self._last_time = 0.0

    def push(self, state: dict[str, Any], key: str | None = None, window: float = 0.9) -> bool:
        now = time.monotonic()
        if key is not None and key == self._last_key and now - self._last_time < window:
            self._last_time = now
            return False
        self.undo_stack.append(state)
        if len(self.undo_stack) > self.limit:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self._last_key = key
        self._last_time = now
        return True

    @property
    def can_undo(self) -> bool:
        return bool(self.undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    def undo(self, current: dict[str, Any]) -> dict[str, Any] | None:
        if not self.undo_stack:
            return None
        state = self.undo_stack.pop()
        self.redo_stack.append(copy.deepcopy(current))
        self._last_key = None
        return state

    def redo(self, current: dict[str, Any]) -> dict[str, Any] | None:
        if not self.redo_stack:
            return None
        state = self.redo_stack.pop()
        self.undo_stack.append(copy.deepcopy(current))
        self._last_key = None
        return state