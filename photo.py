"""Non-destructive photo editing model and PIL rendering pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageColor, ImageFilter, ImageOps

from .model import Clip, TextStyle
from .render import apply_filters, clamp01, render_text_layer
from .utils import clamp

# One-tap looks. Applying a preset overwrites the manual adjustments.
PRESETS: dict[str, dict[str, Any]] = {
    "None": {},
    "Vivid": {
        "saturation": 1.35,
        "contrast": 1.12,
        "brightness": 1.03,
        "sharpness": 1.15,
    },
    "Warm": {
        "warmth": 0.28,
        "brightness": 1.03,
        "saturation": 1.08,
    },
    "Cool": {
        "warmth": -0.30,
        "contrast": 1.05,
        "saturation": 1.03,
    },
    "Golden": {
        "warmth": 0.45,
        "brightness": 1.05,
        "contrast": 1.08,
        "saturation": 1.18,
        "vignette": 0.18,
    },
    "Mono": {
        "grayscale": True,
        "contrast": 1.12,
    },
    "Noir": {
        "grayscale": True,
        "contrast": 1.40,
        "brightness": 0.95,
        "vignette": 0.35,
        "grain": 0.28,
    },
    "Vintage": {
        "warmth": 0.16,
        "contrast": 0.90,
        "saturation": 0.82,
        "brightness": 1.02,
        "vignette": 0.28,
        "fade": 0.30,
        "grain": 0.12,
    },
    "Fade": {
        "contrast": 0.85,
        "saturation": 0.90,
        "brightness": 1.08,
        "fade": 0.22,
    },
    "Matte": {
        "contrast": 0.88,
        "brightness": 1.04,
        "saturation": 0.95,
        "warmth": 0.08,
    },
    "Portrait": {
        "exposure": 0.16,
        "highlights": -0.12,
        "shadows": 0.20,
        "warmth": 0.12,
        "saturation": 1.06,
        "sharpness": 1.12,
        "vignette": 0.10,
    },
    "Film": {
        "contrast": 1.06,
        "saturation": 0.92,
        "warmth": 0.10,
        "fade": 0.34,
        "grain": 0.24,
        "highlights": -0.08,
    },
    "Sunset": {
        "exposure": 0.10,
        "warmth": 0.46,
        "tint": 0.12,
        "saturation": 1.20,
        "contrast": 1.08,
        "vignette": 0.16,
    },
    "Forest": {
        "tint": -0.22,
        "shadows": 0.14,
        "saturation": 1.12,
        "contrast": 1.05,
        "vignette": 0.16,
    },
    "Candy": {
        "brightness": 1.06,
        "saturation": 1.45,
        "tint": 0.16,
        "fade": 0.16,
    },
    "Cyber": {
        "contrast": 1.22,
        "saturation": 1.30,
        "tint": 0.34,
        "highlights": 0.10,
        "vignette": 0.30,
    },
    "Sepia": {
        "grayscale": True,
        "warmth": 0.45,
        "contrast": 1.05,
        "brightness": 1.02,
        "fade": 0.06,
        "grain": 0.10,
        "vignette": 0.18,
    },
    "Dream": {
        "brightness": 1.08,
        "contrast": 0.92,
        "saturation": 1.06,
        "warmth": 0.08,
        "clarity": 0.12,
        "fade": 0.20,
        "vignette": 0.05,
    },
    "Punch": {
        "contrast": 1.18,
        "saturation": 1.50,
        "brightness": 1.02,
        "sharpness": 1.20,
        "clarity": 0.50,
    },
    "Retro": {
        "warmth": 0.24,
        "contrast": 1.02,
        "saturation": 0.80,
        "tint": 0.04,
        "fade": 0.38,
        "grain": 0.30,
        "vignette": 0.30,
    },
}

ASPECTS: dict[str, float | None] = {
    "original": None,
    "1:1": 1.0,
    "4:5": 4.0 / 5.0,
    "2:3": 2.0 / 3.0,
    "3:4": 3.0 / 4.0,
    "3:2": 3.0 / 2.0,
    "4:3": 4.0 / 3.0,
    "5:4": 5.0 / 4.0,
    "16:9": 16.0 / 9.0,
    "9:16": 9.0 / 16.0,
    "21:9": 21.0 / 9.0,
}

IMAGE_EXTS = {
    ".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp",
    ".tif", ".tiff", ".jp2", ".heic",
}

_TEXT_CLIP = Clip(id="photo-text", kind="text", start=0.0, duration=1.0)


@dataclass
class PhotoText:
    style: TextStyle = field(default_factory=TextStyle)
    opacity: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {"style": self.style.to_dict(), "opacity": self.opacity}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhotoText":
        if not isinstance(data, dict):
            return cls()
        opacity = data.get("opacity", 1.0)
        try:
            opacity = float(opacity)
        except (TypeError, ValueError):
            opacity = 1.0
        return cls(
            style=TextStyle.from_dict(data.get("style")),
            opacity=clamp(opacity, 0.0, 1.0),
        )


@dataclass
class PhotoState:
    source: str = ""
    name: str = "Untitled photo"
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    warmth: float = 0.0
    sharpness: float = 1.0
    vignette: float = 0.0
    grayscale: bool = False
    exposure: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    tint: float = 0.0
    fade: float = 0.0
    grain: float = 0.0
    clarity: float = 0.0
    auto_levels: bool = False
    auto_balance: bool = False
    rotation: int = 0
    flip_h: bool = False
    flip_v: bool = False
    aspect: str = "original"
    crop_x: float = 0.5
    crop_y: float = 0.5
    frame: float = 0.0
    frame_color: str = "#FFFFFF"
    preset: str = "None"
    texts: list[PhotoText] = field(default_factory=list)

    # -- helpers -----------------------------------------------------------
    def reset_adjustments(self) -> None:
        self.brightness = 1.0
        self.contrast = 1.0
        self.saturation = 1.0
        self.warmth = 0.0
        self.sharpness = 1.0
        self.vignette = 0.0
        self.grayscale = False
        self.exposure = 0.0
        self.highlights = 0.0
        self.shadows = 0.0
        self.tint = 0.0
        self.fade = 0.0
        self.grain = 0.0
        self.clarity = 0.0
        self.auto_levels = False
        self.auto_balance = False
        self.preset = "None"

    def apply_preset(self, name: str) -> None:
        values = PRESETS.get(name)
        if values is None:
            return
        self.reset_adjustments()
        for key, value in values.items():
            setattr(self, key, value)
        self.preset = name

    def reset_transform(self) -> None:
        self.rotation = 0
        self.flip_h = False
        self.flip_v = False
        self.aspect = "original"
        self.crop_x = 0.5
        self.crop_y = 0.5

    def reset_frame(self) -> None:
        self.frame = 0.0
        self.frame_color = "#FFFFFF"

    def has_edits(self) -> bool:
        return (
            abs(self.brightness - 1.0) > 0.005
            or abs(self.contrast - 1.0) > 0.005
            or abs(self.saturation - 1.0) > 0.005
            or abs(self.warmth) > 0.005
            or abs(self.sharpness - 1.0) > 0.005
            or self.vignette > 0.005
            or self.grayscale
            or abs(self.exposure) > 0.005
            or abs(self.highlights) > 0.005
            or abs(self.shadows) > 0.005
            or abs(self.tint) > 0.005
            or self.fade > 0.005
            or self.grain > 0.005
            or self.clarity > 0.005
            or self.auto_levels
            or self.auto_balance
            or self.rotation % 360 != 0
            or self.flip_h
            or self.flip_v
            or self.aspect != "original"
            or self.frame > 0.0005
            or bool(self.texts)
        )

    # -- serialization -----------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "format": "codemans-photo",
            "version": 3,
            "source": self.source,
            "name": self.name,
            "brightness": self.brightness,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "warmth": self.warmth,
            "sharpness": self.sharpness,
            "vignette": self.vignette,
            "grayscale": self.grayscale,
            "exposure": self.exposure,
            "highlights": self.highlights,
            "shadows": self.shadows,
            "tint": self.tint,
            "fade": self.fade,
            "grain": self.grain,
            "clarity": self.clarity,
            "auto_levels": self.auto_levels,
            "auto_balance": self.auto_balance,
            "rotation": self.rotation,
            "flip_h": self.flip_h,
            "flip_v": self.flip_v,
            "aspect": self.aspect,
            "crop_x": self.crop_x,
            "crop_y": self.crop_y,
            "frame": self.frame,
            "frame_color": self.frame_color,
            "preset": self.preset,
            "texts": [item.to_dict() for item in self.texts],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PhotoState":
        if not isinstance(data, dict):
            raise ValueError("Invalid photo state.")

        def _num(key: str, default: float) -> float:
            try:
                return float(data.get(key, default))
            except (TypeError, ValueError):
                return default

        aspect = data.get("aspect", "original")
        if aspect not in ASPECTS:
            aspect = "original"
        rotation = int(round(_num("rotation", 0.0) / 90.0)) * 90 % 360
        texts = [
            PhotoText.from_dict(item)
            for item in data.get("texts", [])
            if isinstance(item, dict)
        ]
        return cls(
            source=str(data.get("source", "")),
            name=str(data.get("name", "Untitled photo")),
            brightness=clamp(_num("brightness", 1.0), 0.0, 2.0),
            contrast=clamp(_num("contrast", 1.0), 0.0, 2.0),
            saturation=clamp(_num("saturation", 1.0), 0.0, 2.0),
            warmth=clamp(_num("warmth", 0.0), -1.0, 1.0),
            sharpness=clamp(_num("sharpness", 1.0), 0.0, 2.0),
            vignette=clamp(_num("vignette", 0.0), 0.0, 1.0),
            grayscale=bool(data.get("grayscale", False)),
            exposure=clamp(_num("exposure", 0.0), -2.0, 2.0),
            highlights=clamp(_num("highlights", 0.0), -1.0, 1.0),
            shadows=clamp(_num("shadows", 0.0), -1.0, 1.0),
            tint=clamp(_num("tint", 0.0), -1.0, 1.0),
            fade=clamp(_num("fade", 0.0), 0.0, 1.0),
            grain=clamp(_num("grain", 0.0), 0.0, 1.0),
            clarity=clamp(_num("clarity", 0.0), 0.0, 1.0),
            auto_levels=bool(data.get("auto_levels", False)),
            auto_balance=bool(data.get("auto_balance", False)),
            rotation=rotation,
            flip_h=bool(data.get("flip_h", False)),
            flip_v=bool(data.get("flip_v", False)),
            aspect=aspect,
            crop_x=clamp(_num("crop_x", 0.5), 0.0, 1.0),
            crop_y=clamp(_num("crop_y", 0.5), 0.0, 1.0),
            frame=clamp(_num("frame", 0.0), 0.0, 0.15),
            frame_color=str(data.get("frame_color", "#FFFFFF")),
            preset=str(data.get("preset", "None")),
            texts=texts,
        )


def load_photo(path: str | Path) -> Image.Image:
    with Image.open(path) as img:
        return ImageOps.exif_transpose(img).convert("RGBA")


def crop_to_aspect(
    image: Image.Image,
    aspect: str,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> Image.Image:
    ratio = ASPECTS.get(aspect)
    if not ratio:
        return image
    width, height = image.size
    current = width / max(1, height)
    if abs(current - ratio) < 1e-6:
        return image
    focus_x = clamp(float(focus_x), 0.0, 1.0)
    focus_y = clamp(float(focus_y), 0.0, 1.0)
    if current > ratio:
        new_w = max(1, int(round(height * ratio)))
        left = int(round((width - new_w) * focus_x))
        return image.crop((left, 0, left + new_w, height))
    new_h = max(1, int(round(width / ratio)))
    top = int(round((height - new_h) * focus_y))
    return image.crop((0, top, width, top + new_h))


def cropped_size(size: tuple[int, int], aspect: str) -> tuple[int, int]:
    """Dimensions after a center crop without copying pixels."""
    width, height = size
    ratio = ASPECTS.get(aspect)
    if not ratio:
        return width, height
    current = width / max(1, height)
    if abs(current - ratio) < 1e-6:
        return width, height
    if current > ratio:
        return max(1, int(round(height * ratio))), height
    return width, max(1, int(round(width / ratio)))


def apply_warmth(image: Image.Image, warmth: float) -> Image.Image:
    if abs(warmth) < 0.005:
        return image
    arr = np.asarray(image, dtype=np.float32)
    shift = float(warmth) * 42.0
    arr[..., 0] = np.clip(arr[..., 0] + shift, 0.0, 255.0)
    arr[..., 2] = np.clip(arr[..., 2] - shift, 0.0, 255.0)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def auto_correct(
    image: Image.Image,
    levels: bool = True,
    balance: bool = True,
) -> Image.Image:
    """Stretch the tonal range and neutralize colour casts in one pass."""
    if not levels and not balance:
        return image
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    rgb = rgba.convert("RGB")
    if levels:
        rgb = ImageOps.autocontrast(rgb, cutoff=0.5)
    if balance:
        arr = np.asarray(rgb, dtype=np.float32)
        means = arr.reshape(-1, 3).mean(axis=0)
        target = float(means.mean())
        gains = np.clip(target / np.maximum(means, 1.0), 0.82, 1.18)
        arr *= gains
        rgb = Image.fromarray(np.clip(arr, 0.0, 255.0).astype(np.uint8), "RGB")
    result = rgb.convert("RGBA")
    result.putalpha(alpha)
    return result


def apply_light(
    image: Image.Image,
    exposure: float,
    highlights: float,
    shadows: float,
    tint: float,
    fade: float,
    grain: float,
) -> Image.Image:
    """Exposure, highlight/shadow recovery, tint, fade and film grain."""
    if (
        abs(exposure) < 0.005
        and abs(highlights) < 0.005
        and abs(shadows) < 0.005
        and abs(tint) < 0.005
        and fade < 0.005
        and grain < 0.005
    ):
        return image
    arr = np.asarray(image, dtype=np.float32).copy()
    rgb = arr[..., :3]
    if abs(exposure) > 0.005:
        rgb *= float(2.0**exposure)
        np.clip(rgb, 0.0, 255.0, out=rgb)
    if abs(highlights) > 0.005 or abs(shadows) > 0.005:
        luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
        if abs(highlights) > 0.005:
            mask = np.clip((luma - 110.0) / 145.0, 0.0, 1.0)[..., None]
            rgb += float(highlights) * 58.0 * mask
        if abs(shadows) > 0.005:
            mask = np.clip((110.0 - luma) / 110.0, 0.0, 1.0)[..., None]
            rgb += float(shadows) * 52.0 * mask
        np.clip(rgb, 0.0, 255.0, out=rgb)
    if abs(tint) > 0.005:
        shift = float(tint) * 34.0
        rgb[..., 0] += shift * 0.40
        rgb[..., 1] -= shift
        rgb[..., 2] += shift * 0.40
        np.clip(rgb, 0.0, 255.0, out=rgb)
    if fade >= 0.005:
        rgb += (150.0 - rgb) * (0.32 * float(fade))
        np.clip(rgb, 0.0, 255.0, out=rgb)
    if grain >= 0.005:
        rng = np.random.default_rng(1337)
        noise = rng.normal(0.0, 1.0, rgb.shape[:2]).astype(np.float32)
        rgb += (noise * (float(grain) * 34.0))[..., None]
        np.clip(rgb, 0.0, 255.0, out=rgb)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def frame_padding(size: tuple[int, int], frame: float) -> int:
    if frame <= 0.0005:
        return 0
    return max(1, int(round(min(size) * clamp(float(frame), 0.0, 0.15))))


def framed_size(size: tuple[int, int], frame: float) -> tuple[int, int]:
    border = frame_padding(size, frame)
    return size[0] + border * 2, size[1] + border * 2


def _frame_rgba(color: str) -> tuple[int, int, int, int]:
    try:
        red, green, blue = ImageColor.getrgb(color)[:3]
        return red, green, blue, 255
    except (ValueError, AttributeError):
        return 255, 255, 255, 255


def oriented_size(state: PhotoState, size: tuple[int, int]) -> tuple[int, int]:
    """Dimensions after crop + quarter-turn rotation."""
    width, height = size
    if state.rotation % 180:
        width, height = height, width
    return width, height


def render_photo(
    state: PhotoState,
    source: Image.Image,
    max_dim: int | None = None,
    show_edits: bool = True,
) -> Image.Image:
    """Render the edited photo. ``max_dim`` caps the long edge for previews."""
    if source.mode != "RGBA":
        source = source.convert("RGBA")
    image = (
        crop_to_aspect(source, state.aspect, state.crop_x, state.crop_y)
        if show_edits
        else source
    )
    full_w, full_h = image.size
    out_w, out_h = oriented_size(state, (full_w, full_h))

    scale = 1.0
    if max_dim and max(full_w, full_h) > max_dim:
        scale = max_dim / float(max(full_w, full_h))
        image = image.resize(
            (max(1, int(round(full_w * scale))), max(1, int(round(full_h * scale)))),
            Image.LANCZOS,
        )

    if show_edits:
        if state.auto_levels or state.auto_balance:
            image = auto_correct(image, state.auto_levels, state.auto_balance)
        filters = {
            "brightness": state.brightness,
            "contrast": state.contrast,
            "saturation": state.saturation,
            "sharpness": state.sharpness,
            "blur": 0.0,
            "grayscale": state.grayscale,
            "vignette": state.vignette,
        }
        image = apply_filters(image, filters, 1.0)
        image = apply_light(
            image,
            state.exposure,
            state.highlights,
            state.shadows,
            state.tint,
            state.fade,
            state.grain,
        )
        image = apply_warmth(image, state.warmth)
        if state.clarity > 0.005:
            radius = max(1.0, min(image.size) * 0.008)
            image = image.filter(
                ImageFilter.UnsharpMask(
                    radius=radius,
                    percent=int(30 + 200 * state.clarity),
                    threshold=2,
                )
            )
        if state.rotation % 360:
            image = image.rotate(-state.rotation, expand=True)
        if state.flip_h:
            image = ImageOps.mirror(image)
        if state.flip_v:
            image = ImageOps.flip(image)

    canvas = Image.new("RGBA", image.size, (0, 0, 0, 0))
    canvas.alpha_composite(image)

    if show_edits:
        for item in state.texts:
            if item.opacity <= 0.001 or not item.style.text.strip():
                continue
            layer = render_text_layer(
                item.style,
                _TEXT_CLIP,
                canvas.width,
                canvas.height,
                out_h,
                clamp01(item.opacity),
            )
            canvas.alpha_composite(layer)

        border = frame_padding(canvas.size, state.frame)
        if border > 0:
            framed = Image.new(
                "RGBA",
                (canvas.width + border * 2, canvas.height + border * 2),
                _frame_rgba(state.frame_color),
            )
            framed.alpha_composite(canvas, (border, border))
            canvas = framed

    return canvas


def preset_thumbnail(
    state: PhotoState, source: Image.Image, name: str, size: int = 96
) -> Image.Image:
    """Small square preview used by the filter tiles."""
    probe = PhotoState()
    probe.apply_preset(name)
    rendered = render_photo(probe, source, max_dim=size)
    width, height = rendered.size
    side = min(width, height)
    left = (width - side) // 2
    top = (height - side) // 2
    thumb = rendered.crop((left, top, left + side, top + side))
    return thumb.convert("RGB").resize((size, size), Image.LANCZOS)


def save_photo(
    image: Image.Image,
    path: str | Path,
    fmt: str,
    quality: int = 90,
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    rgb = image.convert("RGB")
    if fmt.lower() in ("jpg", "jpeg"):
        rgb.save(target, "JPEG", quality=int(clamp(quality, 30, 100)), optimize=True)
    else:
        rgb.save(target, "PNG", optimize=True)
    return target