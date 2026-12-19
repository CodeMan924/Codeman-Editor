"""Media probing, thumbnails and video frame access."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import accel
from .config import (
    AUDIO_EXTS,
    CACHE_DIR,
    DEFAULT_IMAGE_DURATION,
    IMAGE_EXTS,
    THUMB_DIR,
    VIDEO_EXTS,
)
from .model import MediaItem, new_id

try:
    import cv2
except Exception:  # pragma: no cover - optional at runtime
    cv2 = None

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

_ffmpeg_path: str | None = None
_hw_decode_failed = False


class MediaProbeError(Exception):
    pass


def kind_for_path(path: str | Path) -> str | None:
    suffix = Path(path).suffix.lower()
    if suffix in VIDEO_EXTS:
        return "video"
    if suffix in IMAGE_EXTS:
        return "image"
    if suffix in AUDIO_EXTS:
        return "audio"
    return None


def ffmpeg_path() -> str | None:
    """Locate an ffmpeg binary: env override, PATH, then imageio-ffmpeg."""
    global _ffmpeg_path
    if _ffmpeg_path:
        return _ffmpeg_path
    override = os.environ.get("CODEMANS_FFMPEG")
    if override and Path(override).is_file():
        _ffmpeg_path = override
        return _ffmpeg_path
    found = shutil.which("ffmpeg")
    if found:
        _ffmpeg_path = found
        return _ffmpeg_path
    try:
        import imageio_ffmpeg

        candidate = imageio_ffmpeg.get_ffmpeg_exe()
        if candidate and Path(candidate).is_file():
            _ffmpeg_path = candidate
    except Exception:
        pass
    return _ffmpeg_path


def _ffmpeg_metadata(path: str) -> tuple[float, bool, bool, int, int]:
    """Return (duration, has_audio, has_video, width, height) parsed from ffmpeg."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return 0.0, False, False, 0, 0
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=45,
            creationflags=NO_WINDOW,
        )
        text = proc.stderr or ""
    except Exception:
        return 0.0, False, False, 0, 0

    duration = 0.0
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if match:
        duration = (
            int(match.group(1)) * 3600
            + int(match.group(2)) * 60
            + float(match.group(3))
        )
    has_audio = "Audio:" in text
    has_video = "Video:" in text
    width = height = 0
    video_line = re.search(r"Video:.*", text)
    if video_line:
        dims = re.search(r"\b(\d{2,5})x(\d{2,5})\b", video_line.group(0))
        if dims:
            width, height = int(dims.group(1)), int(dims.group(2))
    return duration, has_audio, has_video, width, height


def probe_media(path: str | Path) -> MediaItem:
    path = Path(path)
    if not path.exists():
        raise MediaProbeError(f"File not found:\n{path}")
    kind = kind_for_path(path)
    if kind is None:
        raise MediaProbeError(f"Unsupported file type: {path.suffix or '(none)'}")

    if kind == "image":
        try:
            with Image.open(path) as img:
                img = ImageOps.exif_transpose(img)
                width, height = img.size
        except Exception as exc:
            raise MediaProbeError(f"Could not read image:\n{path.name}\n({exc})")
        return MediaItem(
            id=new_id(),
            path=str(path),
            name=path.name,
            kind="image",
            duration=DEFAULT_IMAGE_DURATION,
            width=width,
            height=height,
            fps=30.0,
            has_audio=False,
        )

    duration, has_audio, has_video, meta_w, meta_h = _ffmpeg_metadata(str(path))
    meta_ok = duration > 0 or has_audio or has_video

    if kind == "video":
        width, height, fps = meta_w, meta_h, 30.0
        frame_count = 0
        if cv2 is not None:
            cap = cv2.VideoCapture(str(path))
            try:
                if cap.isOpened():
                    cap_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
                    cap_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
                    cap_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
                    frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                    if cap_w and cap_h:
                        width, height = cap_w, cap_h
                    if cap_fps > 0.01:
                        fps = cap_fps
            finally:
                cap.release()
        if duration <= 0 and frame_count > 0 and fps > 0:
            duration = frame_count / fps
        if duration <= 0:
            duration = 5.0
        if not width or not height:
            width, height = 1920, 1080
        return MediaItem(
            id=new_id(),
            path=str(path),
            name=path.name,
            kind="video",
            duration=duration,
            width=width,
            height=height,
            fps=round(fps, 3),
            has_audio=has_audio if meta_ok else True,
        )

    # audio
    if duration <= 0:
        duration = 30.0
    return MediaItem(
        id=new_id(),
        path=str(path),
        name=path.name,
        kind="audio",
        duration=duration,
        width=0,
        height=0,
        fps=0.0,
        has_audio=True,
    )


def _cache_digest(item: MediaItem, height: int) -> str:
    stamp = ""
    try:
        stamp = f"|{os.path.getmtime(item.path):.3f}"
    except OSError:
        pass
    key = f"{item.path}|{height}{stamp}"
    return hashlib.md5(key.encode("utf-8", "replace")).hexdigest()


def _audio_thumbnail(height: int) -> Image.Image:
    width = int(height * 1.7)
    img = Image.new("RGB", (width, height), (18, 20, 26))
    draw = ImageDraw.Draw(img)
    bars = 9
    gap = width / (bars + 2)
    for index in range(bars):
        bar_h = int(height * (0.22 + 0.5 * abs(np.sin(index * 1.7 + 0.6))))
        x = int(gap * (index + 1))
        draw.rounded_rectangle(
            (x, (height - bar_h) // 2, x + max(2, int(gap * 0.45)), (height + bar_h) // 2),
            radius=2,
            fill=(90, 220, 190),
        )
    return img


def media_thumbnail(item: MediaItem, height: int = 72) -> Image.Image | None:
    """Small cached preview image for media bins and timeline clips."""
    height = max(16, int(height))
    cache_path = THUMB_DIR / f"{_cache_digest(item, height)}.jpg"
    if cache_path.exists():
        try:
            with Image.open(cache_path) as cached:
                return cached.convert("RGB")
        except Exception:
            pass

    if item.missing:
        return None
    if item.kind == "audio":
        thumb = _audio_thumbnail(height)
    else:
        source: Image.Image | None = None
        try:
            if item.kind == "image":
                with Image.open(item.path) as img:
                    source = ImageOps.exif_transpose(img).convert("RGB").copy()
            else:
                reader = VideoReader(item.path)
                try:
                    t = min(1.0, max(0.0, item.duration * 0.25))
                    frame = reader.frame(t)
                    source = frame.convert("RGB") if frame else None
                finally:
                    reader.close()
        except Exception:
            source = None
        if source is None:
            source = Image.new("RGB", (int(height * 1.6), height), (22, 22, 28))
        source.thumbnail((height * 2, height), Image.LANCZOS)
        thumb = Image.new("RGB", source.size, (14, 14, 18))
        thumb.paste(source, (0, 0))

    try:
        thumb.save(cache_path, quality=88)
    except OSError:
        pass
    return thumb


class VideoReader:
    """Sequential-friendly cv2 frame reader. Not thread safe on its own."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.cap = None
        self.fps = 30.0
        self.last_pos: float | None = None
        self.last_frame: Image.Image | None = None
        self.failed = False
        self.hw = False
        self._hw_retried = False

    def _open(self) -> bool:
        if self.cap is not None:
            return True
        if self.failed or cv2 is None:
            self.failed = True
            return False
        cap = None
        if accel.gpu_enabled() and not _hw_decode_failed:
            try:
                cap = cv2.VideoCapture(
                    self.path,
                    cv2.CAP_FFMPEG,
                    [
                        cv2.CAP_PROP_HW_ACCELERATION,
                        cv2.VIDEO_ACCELERATION_ANY,
                    ],
                )
                if cap.isOpened():
                    self.hw = True
                else:
                    cap.release()
                    cap = None
            except Exception:
                cap = None
        try:
            if cap is None:
                cap = cv2.VideoCapture(self.path)
                self.hw = False
            if not cap.isOpened():
                cap.release()
                self.failed = True
                return False
            self.cap = cap
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
            self.fps = fps if fps > 0.01 else 30.0
            return True
        except Exception:
            self.failed = True
            return False

    def frame(self, t: float) -> Image.Image | None:
        if not self._open():
            return None
        assert self.cap is not None
        t = max(0.0, float(t))
        cap = self.cap
        try:
            if self.last_pos is None or t < self.last_pos - 0.04 or t > self.last_pos + 1.25:
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                self.last_pos = t
            else:
                guard = 0
                while (
                    self.last_pos is not None
                    and self.last_pos + 1.0 / self.fps < t - 0.001
                    and guard < 240
                ):
                    if not cap.grab():
                        break
                    self.last_pos += 1.0 / self.fps
                    guard += 1
            ok, frame = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
                self.last_pos = t
                ok, frame = cap.read()
            if not ok and self.hw and not self._hw_retried:
                return self._retry_cpu(t)
            if not ok or frame is None:
                return self.last_frame
            self.last_pos = max(self.last_pos or t, t) + 1.0 / self.fps
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            self.last_frame = image
            return image
        except Exception:
            return self.last_frame

    def _retry_cpu(self, t: float) -> Image.Image | None:
        global _hw_decode_failed
        _hw_decode_failed = True
        self._hw_retried = True
        self.hw = False
        self.close()
        if not self._open():
            return self.last_frame
        assert self.cap is not None
        try:
            self.cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            self.last_pos = t
            ok, frame = self.cap.read()
            if ok and frame is not None:
                self.last_pos = t + 1.0 / self.fps
                image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                self.last_frame = image
                return image
        except Exception:
            pass
        return self.last_frame

    def close(self) -> None:
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
            self.cap = None


def purge_thumbnail_cache() -> int:
    removed = 0
    for thumb in THUMB_DIR.glob("*.jpg"):
        try:
            thumb.unlink()
            removed += 1
        except OSError:
            pass
    return removed