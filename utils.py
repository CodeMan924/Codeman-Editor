"""Small shared helpers."""
from __future__ import annotations

import re


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fmt_timecode(seconds: float, millis: bool = True) -> str:
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    if millis:
        return f"{hours:02d}:{minutes:02d}:{secs:06.3f}"
    return f"{hours:02d}:{minutes:02d}:{int(secs):02d}"


def fmt_clock(seconds: float) -> str:
    """Compact mm:ss.cc chip used in the transport bar."""
    seconds = max(0.0, float(seconds))
    minutes = int(seconds // 60)
    secs = seconds % 60
    return f"{minutes:02d}:{secs:05.2f}"


def fmt_duration(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    return f"{minutes}m {int(seconds % 60):02d}s"


def safe_filename(name: str, fallback: str = "project") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned or fallback


def format_file_size(num_bytes: int) -> str:
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} GB"


def ruler_label(seconds: float, step: float) -> str:
    if seconds < 0:
        seconds = 0.0
    if step < 1:
        return f"{seconds:.1f}s"
    minutes = int(seconds // 60)
    secs = int(round(seconds % 60))
    if minutes >= 60:
        hours = minutes // 60
        return f"{hours}:{minutes % 60:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"