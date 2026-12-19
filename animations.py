"""Pos-grid animation format (.cmanim) shared by the editor and Editor Authors.

An animation is a grid of columns (time) and rows (position along the chosen
direction) plus a handful of start/end settings. Clips and text layers can
reference one by name with ``anim:<name>``.
"""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import (
    ANIMATIONS_DIR,
    ANIM_EXTENSION,
    AUTHOR_PROJECTS_DIR,
    AUTHOR_PROJECT_EXTENSION,
)

FORMAT = "codeman-anim"
FORMAT_VERSION = 1
PROJECT_FORMAT = "codeman-anim-project"
PROJECT_FORMAT_VERSION = 1
DEFAULT_COLS = 12
DEFAULT_ROWS = 7
MAX_COLS = 32
MAX_ROWS = 15

EASES = (
    "Linear",
    "Ease in",
    "Ease out",
    "Ease in-out",
    "Smooth",
    "Back out",
    "Elastic",
)

ROLE_INTRO = "intro"
ROLE_OUTRO = "outro"
ROLES = (ROLE_INTRO, ROLE_OUTRO)

DIRECTION_UP_DOWN = "up-down"
DIRECTION_LEFT_RIGHT = "left-right"
DIRECTION_RIGHT_LEFT = "right-left"
DIRECTIONS = (DIRECTION_UP_DOWN, DIRECTION_LEFT_RIGHT, DIRECTION_RIGHT_LEFT)
_DIRECTION_ALIASES = {
    "up": DIRECTION_UP_DOWN,
    "updown": DIRECTION_UP_DOWN,
    "up-down": DIRECTION_UP_DOWN,
    "vertical": DIRECTION_UP_DOWN,
    "left": DIRECTION_LEFT_RIGHT,
    "left-right": DIRECTION_LEFT_RIGHT,
    "leftright": DIRECTION_LEFT_RIGHT,
    "left to right": DIRECTION_LEFT_RIGHT,
    "ltr": DIRECTION_LEFT_RIGHT,
    "→": DIRECTION_LEFT_RIGHT,
    "right": DIRECTION_RIGHT_LEFT,
    "right-left": DIRECTION_RIGHT_LEFT,
    "rightleft": DIRECTION_RIGHT_LEFT,
    "right to left": DIRECTION_RIGHT_LEFT,
    "rtl": DIRECTION_RIGHT_LEFT,
    "←": DIRECTION_RIGHT_LEFT,
}


def role_label(value: str | None) -> str:
    return "Ending" if (value or "").strip().lower() == ROLE_OUTRO else "Intro"


def _direction(value: Any) -> str:
    key = str(value or "").strip().lower().replace("_", "-")
    return _DIRECTION_ALIASES.get(key, DIRECTION_UP_DOWN)


def direction_label(value: str | None) -> str:
    key = _direction(value)
    if key == DIRECTION_LEFT_RIGHT:
        return "Left → right"
    if key == DIRECTION_RIGHT_LEFT:
        return "Right → left"
    return "Up / down"


def is_horizontal(value: str | None) -> bool:
    return _direction(value) in (DIRECTION_LEFT_RIGHT, DIRECTION_RIGHT_LEFT)


def display_name(animation: "Animation") -> str:
    return f"{animation.name} ({role_label(animation.role).lower()})"


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def ease_value(kind: str, t: float) -> float:
    """Map linear time to eased time; the result is clamped to 0..1."""
    t = clamp01(t)
    key = (kind or "").strip().lower()
    if key == "ease in":
        return t * t * t
    if key == "ease in-out":
        if t < 0.5:
            return 4.0 * t * t * t
        return 1.0 - pow(-2.0 * t + 2.0, 3) / 2.0
    if key == "smooth":
        return t * t * (3.0 - 2.0 * t)
    if key == "back out":
        c1 = 1.70158
        c3 = c1 + 1.0
        u = t - 1.0
        return 1.0 + c3 * u * u * u + c1 * u * u
    if key == "elastic":
        if t in (0.0, 1.0):
            return t
        c4 = (2.0 * math.pi) / 3.0
        return pow(2.0, -10.0 * t) * math.sin((t * 10.0 - 0.75) * c4) + 1.0
    if key == "linear":
        return t
    return 1.0 - pow(1.0 - t, 3)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, float(value)))


def _text(value: Any, fallback: str, limit: int) -> str:
    if not isinstance(value, str):
        return fallback
    text = " ".join(value.split()).strip()
    return text[:limit] if text else fallback


def _num(value: Any, fallback: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return fallback
    return number if math.isfinite(number) else fallback


def _flag(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return fallback


def _role(value: Any) -> str:
    key = str(value or "").strip().lower()
    if key in ("outro", "ending", "end"):
        return ROLE_OUTRO
    return ROLE_INTRO


@dataclass
class Motion:
    """One sampled pose. Offsets are fractions of the half canvas."""

    x: float = 0.0
    y: float = 0.0
    scale: float = 1.0
    rotate: float = 0.0
    opacity: float = 1.0


@dataclass
class Animation:
    name: str = "Untitled motion"
    author: str = ""
    description: str = ""
    duration: float = 0.8
    ease: str = "Ease out"
    cols: int = DEFAULT_COLS
    rows: int = DEFAULT_ROWS
    pos: list[int] = field(default_factory=lambda: [-1] * DEFAULT_COLS)
    travel: float = 0.5
    x_from: float = 0.0
    x_to: float = 0.0
    fade: bool = True
    zoom_from: float = 1.0
    spin_from: float = 0.0
    role: str = ROLE_INTRO
    direction: str = DIRECTION_UP_DOWN

    def __post_init__(self) -> None:
        self.normalize()

    # -- data -------------------------------------------------------------
    def normalize(self) -> None:
        self.name = _text(self.name, "Untitled motion", 60)
        self.author = (self.author or "").strip()[:60]
        self.description = (self.description or "").strip()[:300]
        self.role = _role(self.role)
        self.duration = _clamp(_num(self.duration, 0.8), 0.1, 10.0)
        self.ease = self.ease if self.ease in EASES else "Ease out"
        self.cols = int(_clamp(int(_num(self.cols, DEFAULT_COLS)), 4, MAX_COLS))
        self.rows = int(_clamp(int(_num(self.rows, DEFAULT_ROWS)), 3, MAX_ROWS))
        values = list(self.pos) if isinstance(self.pos, (list, tuple)) else []
        cleaned: list[int] = []
        for index in range(self.cols):
            raw = values[index] if index < len(values) else -1
            try:
                row = int(raw)
            except (TypeError, ValueError):
                row = -1
            cleaned.append(row if 0 <= row < self.rows else -1)
        self.pos = cleaned
        self.travel = _clamp(_num(self.travel, 0.5), 0.0, 1.0)
        self.x_from = _clamp(_num(self.x_from, 0.0), -1.5, 1.5)
        self.x_to = _clamp(_num(self.x_to, 0.0), -1.5, 1.5)
        self.fade = _flag(self.fade, True)
        self.zoom_from = _clamp(_num(self.zoom_from, 1.0), 0.2, 2.5)
        self.spin_from = _clamp(_num(self.spin_from, 0.0), -360.0, 360.0)
        self.direction = _direction(self.direction)

    def clone(self) -> "Animation":
        return Animation.from_dict(self.to_dict())

    def row_value(self, row: int) -> float:
        center = (self.rows - 1) / 2.0
        span = max(1.0, center)
        return (float(row) - center) / span

    def value_at(self, pos: list[int] | None, column: float) -> float:
        values = pos if pos is not None and len(pos) == self.cols else self.pos
        known: list[tuple[int, float]] = [
            (index, self.row_value(values[index]))
            for index in range(self.cols)
            if 0 <= int(values[index]) < self.rows
        ]
        if not known:
            return 0.0
        if column <= known[0][0]:
            return known[0][1]
        if column >= known[-1][0]:
            return known[-1][1]
        for (left, value_a), (right, value_b) in zip(known, known[1:]):
            if left <= column <= right:
                if right == left:
                    return value_b
                blend = (column - left) / (right - left)
                return value_a + (value_b - value_a) * blend
        return known[-1][1]

    def column_values(self, pos: list[int] | None = None) -> list[float]:
        return [self.value_at(pos, float(index)) for index in range(self.cols)]

    def sample(
        self,
        progress: float,
        pos: list[int] | None = None,
        direction: str | None = None,
    ) -> Motion:
        eased = clamp01(ease_value(self.ease, progress))
        column = eased * (self.cols - 1)
        value = self.value_at(pos, column)
        flow = (
            self.direction
            if not direction or str(direction).strip().lower() == "auto"
            else _direction(direction)
        )
        drift = self.x_from + (self.x_to - self.x_from) * eased
        path = value * self.travel
        if flow == DIRECTION_LEFT_RIGHT:
            x, y = drift + path, 0.0
        elif flow == DIRECTION_RIGHT_LEFT:
            x, y = drift - path, 0.0
        else:
            x, y = drift, path
        return Motion(
            x=x,
            y=y,
            scale=self.zoom_from + (1.0 - self.zoom_from) * eased,
            rotate=self.spin_from * (1.0 - eased),
            opacity=eased if self.fade else 1.0,
        )

    def summary(self) -> str:
        return f"{self.duration:.2f} s · {self.ease} · {self.cols}×{self.rows} grid"

    # -- files ------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "format": FORMAT,
            "version": FORMAT_VERSION,
            "name": self.name,
            "author": self.author,
            "description": self.description,
            "duration": self.duration,
            "ease": self.ease,
            "cols": self.cols,
            "rows": self.rows,
            "grid": {"pos": list(self.pos)},
            "travel": self.travel,
            "x_from": self.x_from,
            "x_to": self.x_to,
            "fade": self.fade,
            "zoom_from": self.zoom_from,
            "spin_from": self.spin_from,
            "role": self.role,
            "direction": self.direction,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Animation":
        if not isinstance(data, dict):
            raise ValueError("This file doesn't contain a Codeman animation.")
        marker = data.get("format")
        if marker is not None and str(marker) != FORMAT:
            raise ValueError("This file is not a Codeman animation.")
        grid = data.get("grid") if isinstance(data.get("grid"), dict) else {}
        raw_pos = data.get("pos")
        if not isinstance(raw_pos, list):
            raw_pos = grid.get("pos")
        if not isinstance(raw_pos, list):
            raise ValueError("The animation has no Pos grid.")
        cols = data.get("cols", len(raw_pos))
        if not isinstance(cols, int) or cols < 4:
            cols = max(4, min(MAX_COLS, len(raw_pos)))
        rows = data.get("rows", DEFAULT_ROWS)
        if not isinstance(rows, int) or rows < 3:
            rows = DEFAULT_ROWS
        return cls(
            name=_text(data.get("name"), "Untitled motion", 60),
            author=_text(data.get("author"), "", 60),
            description=_text(data.get("description"), "", 300),
            duration=_num(data.get("duration"), 0.8),
            ease=str(data.get("ease", "Ease out")),
            cols=cols,
            rows=rows,
            pos=raw_pos,
            travel=_num(data.get("travel"), 0.5),
            x_from=_num(data.get("x_from"), 0.0),
            x_to=_num(data.get("x_to"), 0.0),
            fade=_flag(data.get("fade"), True),
            zoom_from=_num(data.get("zoom_from"), 1.0),
            spin_from=_num(data.get("spin_from"), 0.0),
            role=_role(data.get("role")),
            direction=_direction(data.get("direction")),
        )


@dataclass
class AnimationProject:
    """One authoring project holding an intro slot and an ending slot."""

    name: str = "Untitled project"
    intro: Animation | None = None
    outro: Animation | None = None

    def __post_init__(self) -> None:
        self.normalize()

    def normalize(self) -> None:
        self.name = _text(self.name, "Untitled project", 60)
        for role, animation in self.slots():
            if animation is None:
                continue
            animation.role = role
            animation.name = self.motion_name(role)
            animation.normalize()

    def motion_name(self, role: str) -> str:
        suffix = " ending" if _role(role) == ROLE_OUTRO else " intro"
        base = self.name[: 60 - len(suffix)].rstrip()
        return f"{base}{suffix}"

    def slots(self) -> tuple[tuple[str, Animation | None], ...]:
        return ((ROLE_INTRO, self.intro), (ROLE_OUTRO, self.outro))

    def slot(self, role: str) -> Animation | None:
        return self.outro if _role(role) == ROLE_OUTRO else self.intro

    def set_slot(self, role: str, animation: Animation | None) -> Animation | None:
        if _role(role) == ROLE_OUTRO:
            self.outro = animation
        else:
            self.intro = animation
        if animation is not None:
            animation.role = _role(role)
            animation.name = self.motion_name(role)
            animation.normalize()
        return animation

    def motions(self) -> list[Animation]:
        return [animation for _role_name, animation in self.slots() if animation]

    def to_dict(self) -> dict[str, Any]:
        self.normalize()
        return {
            "format": PROJECT_FORMAT,
            "version": PROJECT_FORMAT_VERSION,
            "name": self.name,
            "intro": self.intro.to_dict() if self.intro is not None else None,
            "outro": self.outro.to_dict() if self.outro is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AnimationProject":
        if not isinstance(data, dict):
            raise ValueError("This file doesn't contain a Codeman animation project.")
        marker = data.get("format")
        if marker is not None and str(marker) != PROJECT_FORMAT:
            raise ValueError("This file is not a Codeman animation project.")
        slots: dict[str, Animation | None] = {}
        for key in (ROLE_INTRO, ROLE_OUTRO):
            raw = data.get(key)
            if not isinstance(raw, dict) or not raw:
                slots[key] = None
                continue
            try:
                slots[key] = Animation.from_dict(raw)
            except ValueError as exc:
                raise ValueError(
                    f"The project's {role_label(key).lower()} motion is invalid: {exc}"
                ) from exc
        if not any(slots.values()):
            raise ValueError("The project doesn't contain an intro or an ending.")
        return cls(
            name=_text(data.get("name"), "Untitled project", 60),
            intro=slots[ROLE_INTRO],
            outro=slots[ROLE_OUTRO],
        )


# -- built-in library ------------------------------------------------------
_NONE = [-1] * 12


def _builtin(
    name: str,
    description: str,
    pos: list[int],
    **options: Any,
) -> Animation:
    return Animation(name=name, description=description, pos=pos, **options)


_BUILTINS: list[Animation] = [
    _builtin(
        "Soft fade",
        "A gentle fade in with no movement.",
        _NONE,
        duration=0.7,
    ),
    _builtin(
        "Pop in",
        "Scales up from small while fading in.",
        _NONE,
        duration=0.55,
        zoom_from=0.55,
    ),
    _builtin(
        "Glide up",
        "Rises from below and settles in place.",
        [6, 6, 5, 5, 4, 4, 3, 3, 3, 3, 3, 3],
        duration=0.9,
        travel=0.5,
    ),
    _builtin(
        "Drop in",
        "Falls from the top with a soft bounce.",
        [0, 0, 1, 2, 3, 4, 3, 2, 3, 3, 3, 3],
        duration=0.95,
        travel=0.6,
        ease="Smooth",
    ),
    _builtin(
        "Drift from left",
        "Slides in from the left edge.",
        _NONE,
        duration=0.9,
        x_from=-0.9,
    ),
    _builtin(
        "Drift from right",
        "Slides in from the right edge.",
        _NONE,
        duration=0.9,
        x_from=0.9,
    ),
    _builtin(
        "Zoom punch",
        "Snaps into place from an oversized start.",
        _NONE,
        duration=0.6,
        zoom_from=1.6,
    ),
    _builtin(
        "Wiggle",
        "A quick shake that lands dead centre.",
        [3, 1, 5, 2, 4, 3, 3, 3, 3, 3, 3, 3],
        duration=0.85,
        travel=0.35,
        fade=False,
        ease="Linear",
    ),
    _builtin(
        "Swoop in",
        "Swoops down from the top-right corner.",
        [0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3],
        duration=1.0,
        travel=0.55,
        x_from=0.8,
    ),
    _builtin(
        "Glide in left",
        "Sweeps in from the left edge and settles in place.",
        [0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 3, 3],
        duration=0.9,
        travel=0.65,
        x_from=-0.35,
        direction=DIRECTION_LEFT_RIGHT,
    ),
    _builtin(
        "Glide in right",
        "Sweeps in from the right edge and settles in place.",
        [0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 3, 3],
        duration=0.9,
        travel=0.65,
        x_from=0.35,
        direction=DIRECTION_RIGHT_LEFT,
    ),
    _builtin(
        "Fade away",
        "A calm fade to nothing at the end of the clip.",
        _NONE,
        duration=0.65,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Sink away",
        "Sinks below the frame and fades out.",
        [6, 6, 6, 6, 6, 6, 5, 5, 4, 4, 3, 3],
        duration=0.8,
        travel=0.45,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Drift away",
        "Slides off toward the right edge while fading.",
        _NONE,
        duration=0.8,
        x_from=0.95,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Glide out left",
        "Sweeps off toward the left edge while fading out.",
        [0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 3, 3],
        duration=0.85,
        travel=0.65,
        x_from=-0.35,
        direction=DIRECTION_LEFT_RIGHT,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Glide out right",
        "Sweeps off toward the right edge while fading out.",
        [0, 0, 1, 1, 2, 2, 3, 3, 3, 3, 3, 3],
        duration=0.85,
        travel=0.65,
        x_from=0.35,
        direction=DIRECTION_RIGHT_LEFT,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Zoom away",
        "Grows and dissolves for a punchy exit.",
        _NONE,
        duration=0.65,
        zoom_from=1.7,
        role=ROLE_OUTRO,
    ),
    _builtin(
        "Spin away",
        "Turns while fading out to close the scene.",
        _NONE,
        duration=0.8,
        spin_from=200.0,
        role=ROLE_OUTRO,
    ),
]


def builtin_animations() -> list[Animation]:
    return [animation.clone() for animation in _BUILTINS]


# -- library and cache -----------------------------------------------------
_file_cache: dict[str, tuple[float, int, Animation]] = {}
_library_cache: tuple[float, dict[str, Animation]] | None = None
_LIBRARY_TTL = 1.2


def animations_dir() -> Path:
    return Path(ANIMATIONS_DIR)


def projects_dir() -> Path:
    return Path(AUTHOR_PROJECTS_DIR)


def load_project(path: str | Path) -> AnimationProject:
    file_path = Path(path)
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{file_path.name}: could not read the project.") from exc
    return AnimationProject.from_dict(data)


def list_project_files() -> list[tuple[Path, AnimationProject]]:
    found: list[tuple[Path, AnimationProject]] = []
    try:
        paths = sorted(
            projects_dir().glob("*" + AUTHOR_PROJECT_EXTENSION),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )
    except OSError:
        return found
    for path in paths:
        try:
            found.append((path, load_project(path)))
        except (OSError, ValueError):
            continue
    return found


def save_project(project: AnimationProject, path: str | Path) -> Path:
    file_path = Path(path)
    if file_path.suffix.lower() != AUTHOR_PROJECT_EXTENSION:
        file_path = file_path.with_suffix(AUTHOR_PROJECT_EXTENSION)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(project.to_dict(), indent=2, ensure_ascii=False) + "\n"
    temp = file_path.with_name(file_path.name + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    os.replace(temp, file_path)
    return file_path


def load_animation(path: str | Path) -> Animation:
    file_path = Path(path)
    try:
        data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"{file_path.name}: could not read the animation.") from exc
    return Animation.from_dict(data)


def list_animation_files() -> list[tuple[Path, Animation]]:
    found: list[tuple[Path, Animation]] = []
    try:
        paths = sorted(animations_dir().glob("*" + ANIM_EXTENSION))
    except OSError:
        return found
    for path in paths:
        try:
            stat = path.stat()
            cached = _file_cache.get(str(path))
            if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
                anim = cached[2]
            else:
                anim = load_animation(path)
                _file_cache[str(path)] = (stat.st_mtime, stat.st_size, anim)
            found.append((path, anim))
        except (OSError, ValueError):
            continue
    return found


def installed_animations(force: bool = False) -> dict[str, Animation]:
    """Built-in presets plus every installed .cmanim file, keyed by name."""
    global _library_cache
    now = time.monotonic()
    if not force and _library_cache is not None:
        if now - _library_cache[0] < _LIBRARY_TTL:
            return _library_cache[1]
    merged: dict[str, Animation] = {anim.name: anim for anim in _BUILTINS}
    for _path, anim in list_animation_files():
        merged[anim.name] = anim
    _library_cache = (now, merged)
    return merged


def resolve(value: str | None) -> Animation | None:
    name = (value or "").strip()
    if not name.startswith("anim:"):
        return None
    return installed_animations().get(name[5:].strip())


def safe_stem(name: str) -> str:
    cleaned = "".join(
        "_" if char in '<>:"/\\|?*' else char for char in (name or "").strip()
    )
    cleaned = " ".join(cleaned.split()).strip(" .")
    return cleaned[:60] or "animation"


def save_animation(anim: Animation, path: str | Path) -> Path:
    file_path = Path(path)
    if file_path.suffix.lower() != ANIM_EXTENSION:
        file_path = file_path.with_suffix(ANIM_EXTENSION)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(anim.to_dict(), indent=2, ensure_ascii=False) + "\n"
    temp = file_path.with_name(file_path.name + ".tmp")
    temp.write_text(payload, encoding="utf-8")
    os.replace(temp, file_path)
    return file_path


def install_animation(anim: Animation) -> Path:
    global _library_cache
    path = animations_dir() / (safe_stem(anim.name) + ANIM_EXTENSION)
    saved = save_animation(anim, path)
    _library_cache = None
    return saved