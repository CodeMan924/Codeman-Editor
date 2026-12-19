"""Hardware H.264 encoder detection and launch arguments.

The bundled ffmpeg build exposes several vendor encoders, but a listed
encoder can still fail to open (missing driver, no matching GPU, headless
session). Every candidate is therefore verified with a short real encode
before it is used.
"""
from __future__ import annotations

import subprocess
import threading

from .media import NO_WINDOW, ffmpeg_path

# Ordered by typical reliability on Windows laptops.
ENCODERS: tuple[tuple[str, str], ...] = (
    ("h264_nvenc", "NVIDIA NVENC"),
    ("h264_qsv", "Intel Quick Sync"),
    ("h264_amf", "AMD AMF"),
)

_PROBE_WIDTH = 640
_PROBE_HEIGHT = 360
_PROBE_FRAMES = 6

_lock = threading.Lock()
_listed: set[str] | None = None
_verified: dict[str, bool] = {}


def _run_encoders_listing() -> set[str]:
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return set()
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=20,
            creationflags=NO_WINDOW,
        )
    except Exception:
        return set()
    names: set[str] = set()
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            names.add(parts[1])
    return names


def listed_encoders() -> set[str]:
    """Hardware H.264 encoders advertised by ffmpeg (fast, cached)."""
    global _listed
    with _lock:
        if _listed is None:
            _listed = _run_encoders_listing()
        return set(_listed)


def encoder_args(codec: str | None, crf: int) -> list[str]:
    """ffmpeg output options for the chosen codec (libx264 when None)."""
    quality = str(int(crf))
    if codec == "h264_nvenc":
        return [
            "-c:v", codec,
            "-preset", "p5",
            "-tune", "hq",
            "-rc", "vbr",
            "-cq", quality,
            "-b:v", "0",
            "-pix_fmt", "yuv420p",
        ]
    if codec == "h264_qsv":
        return [
            "-c:v", codec,
            "-preset", "medium",
            "-global_quality", quality,
            "-vf", "format=nv12",
        ]
    if codec == "h264_amf":
        return [
            "-c:v", codec,
            "-quality", "balanced",
            "-rc", "cqp",
            "-qp_i", quality,
            "-qp_p", quality,
            "-pix_fmt", "yuv420p",
        ]
    return [
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-crf", quality,
        "-pix_fmt", "yuv420p",
    ]


def label_for(codec: str | None) -> str:
    if not codec:
        return "CPU (libx264)"
    for name, label in ENCODERS:
        if name == codec:
            return f"GPU ({label})"
    return codec


def probe(codec: str, timeout: float = 30.0) -> bool:
    """Run a few real frames through the encoder to prove it works here."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return False
    with _lock:
        cached = _verified.get(codec)
    if cached is not None:
        return cached

    frame = bytes((48, 96, 180))
    data = frame * (_PROBE_WIDTH * _PROBE_HEIGHT * _PROBE_FRAMES)
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{_PROBE_WIDTH}x{_PROBE_HEIGHT}",
        "-r", "30",
        "-i", "-",
        "-frames:v", str(_PROBE_FRAMES),
        *encoder_args(codec, 23),
        "-f", "null",
        "-",
    ]
    try:
        result = subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
        ok = result.returncode == 0
    except Exception:
        ok = False
    with _lock:
        _verified[codec] = ok
    return ok


def resolve(preference: str = "auto") -> str | None:
    """Pick a working hardware encoder, or None for the CPU path."""
    if preference == "cpu":
        return None
    listed = listed_encoders()
    if preference and preference != "auto":
        candidates = [preference] if preference in listed else []
    else:
        candidates = [name for name, _label in ENCODERS if name in listed]
    for name in candidates:
        if probe(name):
            return name
    return None


def status_text() -> str:
    """Short description for the export dialog, without running encodes."""
    listed = listed_encoders()
    found = [label for name, label in ENCODERS if name in listed]
    if found:
        return "Hardware encoder detected: " + ", ".join(found) + ". Verified on export."
    return "No hardware H.264 encoder found — exports use the CPU."