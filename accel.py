"""Session acceleration mode plus GPU-assisted image scaling (OpenCL)."""
from __future__ import annotations

import threading

import numpy as np
from PIL import Image

_mode: str | None = None
_lock = threading.Lock()
_cv2 = None
_opencl_checked = False
_opencl_ok = False


def set_mode(mode: str | None) -> None:
    global _mode
    _mode = mode if mode in ("cpu", "gpu") else None


def mode() -> str | None:
    return _mode


def gpu_enabled() -> bool:
    return _mode == "gpu"


def _opencv():
    global _cv2
    if _cv2 is None:
        try:
            import cv2

            _cv2 = cv2
        except Exception:
            _cv2 = False
    return _cv2 or None


def opencl_ready() -> bool:
    """True when OpenCV's OpenCL backend is available and switched on."""
    global _opencl_checked, _opencl_ok
    with _lock:
        if _opencl_checked:
            return _opencl_ok
        cv2 = _opencv()
        try:
            _opencl_ok = bool(cv2 is not None and cv2.ocl.haveOpenCL())
            if _opencl_ok:
                cv2.ocl.setUseOpenCL(True)
                _opencl_ok = bool(cv2.ocl.useOpenCL())
        except Exception:
            _opencl_ok = False
        _opencl_checked = True
        return _opencl_ok


def resize(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize through OpenCL when GPU mode is active, else PIL LANCZOS."""
    size = (max(1, int(size[0])), max(1, int(size[1])))
    if image.size == size:
        return image
    if gpu_enabled() and opencl_ready():
        cv2 = _opencv()
        try:
            array = np.asarray(image)
            shrinking = size[0] < image.width or size[1] < image.height
            interp = cv2.INTER_AREA if shrinking else cv2.INTER_LINEAR
            result = cv2.resize(cv2.UMat(array), size, interpolation=interp)
            converted = result.get()
            if converted.shape[:2] == (size[1], size[0]):
                return Image.fromarray(converted)
        except Exception:
            pass
    return image.resize(size, Image.LANCZOS)