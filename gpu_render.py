"""OpenCL compositing and filter path for FrameRenderer.

Every pixel operation here runs on the GPU through OpenCV UMat when GPU mode
is active. Frames still have to be uploaded (decoded frames arrive as CPU
arrays) and read back once per rendered frame, which is unavoidable because
the exporter pipes raw frames to FFmpeg.
"""
from __future__ import annotations

import math
import threading
from typing import Any

import numpy as np
from PIL import Image

from . import accel

try:
    import cv2
except Exception:  # pragma: no cover - exercised only without OpenCV
    cv2 = None

_mask_cache: dict[tuple[int, int, int], Any] = {}
_mask_lock = threading.Lock()


def available() -> bool:
    return cv2 is not None and accel.gpu_enabled() and accel.opencl_ready()


def blank(width: int, height: int, color: tuple[int, int, int, int]):
    r, g, b = color[0], color[1], color[2]
    try:
        return cv2.UMat(height, width, cv2.CV_8UC3, (b, g, r))
    except Exception:
        array = np.empty((height, width, 3), dtype=np.uint8)
        array[..., 0] = b
        array[..., 1] = g
        array[..., 2] = r
        return cv2.UMat(array)


def layer(
    source: Image.Image,
    target: tuple[int, int],
    flip_h: bool,
    flip_v: bool,
    filters: dict[str, Any],
    scale: float,
):
    rgba = cv2.UMat(np.asarray(source.convert("RGBA")))
    if source.size != target:
        shrinking = target[0] < source.width or target[1] < source.height
        interp = cv2.INTER_AREA if shrinking else cv2.INTER_LINEAR
        rgba = cv2.resize(rgba, target, interpolation=interp)
    if flip_h:
        rgba = cv2.flip(rgba, 1)
    if flip_v:
        rgba = cv2.flip(rgba, 0)
    alpha = cv2.split(rgba)[3]
    bgr = cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGR)
    bgr = filter_bgr(bgr, filters, scale, target)
    return cv2.merge([*cv2.split(bgr), alpha])


def apply_opacity(bgra, opacity: float):
    if opacity >= 0.999:
        return bgra
    if opacity <= 0.001:
        return None
    b, g, r, a = cv2.split(bgra)
    a = cv2.convertScaleAbs(a, alpha=opacity, beta=0)
    return cv2.merge([b, g, r, a])


def rotate(bgra, size: tuple[int, int], degrees: float):
    width, height = size
    matrix = cv2.getRotationMatrix2D((width / 2.0, height / 2.0), degrees, 1.0)
    cos = abs(matrix[0, 0])
    sin = abs(matrix[0, 1])
    new_w = max(1, int(height * sin + width * cos))
    new_h = max(1, int(height * cos + width * sin))
    matrix[0, 2] += new_w / 2.0 - width / 2.0
    matrix[1, 2] += new_h / 2.0 - height / 2.0
    out = cv2.warpAffine(
        bgra,
        matrix,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    return out, (new_w, new_h)


def place(canvas, bgra, size: tuple[int, int], x: int, y: int, canvas_size: tuple[int, int]):
    width, height = size
    canvas_w, canvas_h = canvas_size
    if x >= canvas_w or y >= canvas_h or x + width <= 0 or y + height <= 0:
        return canvas
    if x == 0 and y == 0 and size == canvas_size:
        return composite(canvas, bgra)
    matrix = np.array([[1.0, 0.0, float(x)], [0.0, 1.0, float(y)]], dtype=np.float64)
    placed = cv2.warpAffine(
        bgra,
        matrix,
        (canvas_w, canvas_h),
        flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0, 0, 0, 0),
    )
    return composite(canvas, placed)


def from_image(image: Image.Image):
    return cv2.cvtColor(cv2.UMat(np.asarray(image.convert("RGBA"))), cv2.COLOR_RGBA2BGRA)


def overlay(canvas, image: Image.Image):
    return composite(canvas, from_image(image))


def composite(canvas, bgra):
    """Straight src-over onto an opaque BGR canvas."""
    sb, sg, sr, sa = cv2.split(bgra)
    inv = cv2.bitwise_not(sa)
    cb, cg, cr = cv2.split(canvas)
    out = []
    for src_c, dst_c in ((sb, cb), (sg, cg), (sr, cr)):
        p1 = cv2.multiply(src_c, sa, scale=1.0 / 255.0)
        p2 = cv2.multiply(dst_c, inv, scale=1.0 / 255.0)
        out.append(cv2.add(p1, p2))
    return cv2.merge(out)


def filter_bgr(bgr, filters: dict[str, Any], scale: float, size: tuple[int, int]):
    if not filters:
        return bgr

    if filters.get("grayscale"):
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        bgr = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    brightness = float(filters.get("brightness", 1.0) or 1.0)
    if abs(brightness - 1.0) > 0.005:
        bgr = cv2.convertScaleAbs(bgr, alpha=max(0.0, brightness), beta=0)

    contrast = float(filters.get("contrast", 1.0) or 1.0)
    if abs(contrast - 1.0) > 0.005:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        try:
            mean = float(cv2.mean(gray)[0])
        except Exception:
            mean = 128.0
        beta = mean * (1.0 - contrast)
        bgr = cv2.convertScaleAbs(bgr, alpha=max(0.0, contrast), beta=beta)

    saturation = float(filters.get("saturation", 1.0) or 1.0)
    if abs(saturation - 1.0) > 0.005:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        gray3 = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        amount = max(0.0, saturation)
        bgr = cv2.addWeighted(gray3, 1.0 - amount, bgr, amount, 0.0)

    warmth = float(filters.get("warmth", 0.0) or 0.0)
    if abs(warmth) > 0.005:
        shift = warmth * 42.0
        b, g, r = cv2.split(bgr)
        r = cv2.add(r, float(shift))
        b = cv2.subtract(b, float(shift))
        bgr = cv2.merge([b, g, r])

    sharpness = float(filters.get("sharpness", 1.0) or 1.0)
    if abs(sharpness - 1.0) > 0.005:
        blurred = cv2.GaussianBlur(bgr, (0, 0), 2.0)
        amount = max(0.0, sharpness)
        bgr = cv2.addWeighted(bgr, amount, blurred, 1.0 - amount, 0.0)

    blur = float(filters.get("blur", 0.0) or 0.0) * scale
    if blur > 0.35:
        bgr = cv2.GaussianBlur(bgr, (0, 0), blur)

    vignette = float(filters.get("vignette", 0.0) or 0.0)
    if vignette > 0.005:
        mask = _vignette_mask(size[0], size[1], vignette)
        bgr = cv2.multiply(bgr, mask, scale=1.0 / 255.0)

    return bgr


def _vignette_mask(width: int, height: int, vignette: float):
    key = (width, height, int(round(min(1.0, vignette) * 100)))
    with _mask_lock:
        cached = _mask_cache.get(key)
    if cached is not None:
        return cached
    ys = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
    xs = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    dist = np.sqrt(xs * xs + ys * ys) / math.sqrt(2.0)
    level = np.clip((dist - 0.35) / 0.65, 0.0, 1.0)
    mask = level * level * (3.0 - 2.0 * level)
    values = 255.0 * (1.0 - 0.9 * min(1.0, vignette) * mask)
    gray = np.clip(values, 0.0, 255.0).astype(np.uint8)
    umat = cv2.cvtColor(cv2.UMat(gray), cv2.COLOR_GRAY2BGR)
    with _mask_lock:
        if len(_mask_cache) >= 8:
            _mask_cache.clear()
        _mask_cache[key] = umat
    return umat


def to_image(canvas) -> Image.Image:
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB).get()
    return Image.fromarray(rgb)