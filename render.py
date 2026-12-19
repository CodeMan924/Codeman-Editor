"""PIL based frame compositor shared by the preview and the exporter."""
from __future__ import annotations

import math
import os
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from . import accel, gpu_render
from .animations import Motion, resolve
from .media import VideoReader
from .model import Clip, Project, TextStyle

FONT_FAMILIES = [
    "Arial",
    "Impact",
    "Georgia",
    "Times New Roman",
    "Courier New",
    "Segoe UI",
    "Verdana",
    "Comic Sans MS",
    "Trebuchet MS",
]

_FONT_FILES = {
    ("Arial", False, False): "arial.ttf",
    ("Arial", True, False): "arialbd.ttf",
    ("Arial", False, True): "ariali.ttf",
    ("Arial", True, True): "arialbi.ttf",
    ("Impact", False, False): "impact.ttf",
    ("Impact", True, False): "impact.ttf",
    ("Impact", False, True): "impact.ttf",
    ("Impact", True, True): "impact.ttf",
    ("Georgia", False, False): "georgia.ttf",
    ("Georgia", True, False): "georgiab.ttf",
    ("Georgia", False, True): "georgiai.ttf",
    ("Georgia", True, True): "georgiaz.ttf",
    ("Times New Roman", False, False): "times.ttf",
    ("Times New Roman", True, False): "timesbd.ttf",
    ("Times New Roman", False, True): "timesi.ttf",
    ("Times New Roman", True, True): "timesbi.ttf",
    ("Courier New", False, False): "cour.ttf",
    ("Courier New", True, False): "courbd.ttf",
    ("Courier New", False, True): "couri.ttf",
    ("Courier New", True, True): "courbi.ttf",
    ("Segoe UI", False, False): "segoeui.ttf",
    ("Segoe UI", True, False): "segoeuib.ttf",
    ("Segoe UI", False, True): "segoeuii.ttf",
    ("Segoe UI", True, True): "segoeuiz.ttf",
    ("Verdana", False, False): "verdana.ttf",
    ("Verdana", True, False): "verdanab.ttf",
    ("Verdana", False, True): "verdanai.ttf",
    ("Verdana", True, True): "verdanaz.ttf",
    ("Comic Sans MS", False, False): "comic.ttf",
    ("Comic Sans MS", True, False): "comicbd.ttf",
    ("Comic Sans MS", False, True): "comici.ttf",
    ("Comic Sans MS", True, True): "comicbi.ttf",
    ("Trebuchet MS", False, False): "trebuc.ttf",
    ("Trebuchet MS", True, False): "trebucbd.ttf",
    ("Trebuchet MS", False, True): "trebucit.ttf",
    ("Trebuchet MS", True, True): "trebucbi.ttf",
}

_FONT_DIRS = [
    Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
    Path("/usr/share/fonts/truetype/dejavu"),
]

_font_cache: dict[tuple[str, int, bool, bool], ImageFont.FreeTypeFont] = {}
_vignette_cache: dict[tuple[int, int], np.ndarray] = {}


def parse_rgba(value: str, alpha: int = 255) -> tuple[int, int, int, int]:
    try:
        raw = str(value).strip().lstrip("#")
        if len(raw) == 6:
            return (int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16), alpha)
        if len(raw) == 8:
            return (
                int(raw[0:2], 16),
                int(raw[2:4], 16),
                int(raw[4:6], 16),
                int(raw[6:8], 16),
            )
    except (ValueError, TypeError):
        pass
    return (255, 255, 255, alpha)


def _font_file(family: str, bold: bool, italic: bool) -> str | None:
    name = _FONT_FILES.get((family, bold, italic))
    if name is None:
        name = _FONT_FILES.get((family, False, False))
    if name is None:
        name = "arial.ttf"
    for directory in _FONT_DIRS:
        candidate = directory / name
        if candidate.exists():
            return str(candidate)
    try:
        ImageFont.truetype(name, 12)
        return name
    except Exception:
        pass
    return None


def get_font(family: str, size: int, bold: bool = False, italic: bool = False):
    key = (family, size, bold, italic)
    cached = _font_cache.get(key)
    if cached is not None:
        return cached
    path = _font_file(family, bold, italic)
    font = None
    if path:
        try:
            font = ImageFont.truetype(path, max(6, int(size)))
        except Exception:
            font = None
    if font is None:
        try:
            font = ImageFont.load_default(size=max(6, int(size)))
        except TypeError:
            font = ImageFont.load_default()
    if len(_font_cache) > 300:
        _font_cache.clear()
    _font_cache[key] = font
    return font


def _vignette_mask(width: int, height: int) -> np.ndarray:
    mask = _vignette_cache.get((width, height))
    if mask is not None:
        return mask
    ys = np.linspace(-1.0, 1.0, height, dtype=np.float32)[:, None]
    xs = np.linspace(-1.0, 1.0, width, dtype=np.float32)[None, :]
    dist = np.sqrt(xs * xs + ys * ys) / math.sqrt(2.0)
    level = np.clip((dist - 0.35) / 0.65, 0.0, 1.0)
    mask = (level * level * (3.0 - 2.0 * level)).astype(np.float32)
    if len(_vignette_cache) >= 2:
        _vignette_cache.clear()
    _vignette_cache[(width, height)] = mask
    return mask


def apply_filters(image: Image.Image, filters: dict, scale: float) -> Image.Image:
    """Apply color/effects filters while preserving the source alpha."""
    alpha = image.getchannel("A")
    rgb = image.convert("RGB")

    if filters.get("grayscale"):
        rgb = ImageOps.grayscale(rgb).convert("RGB")

    brightness = float(filters.get("brightness", 1.0) or 1.0)
    if abs(brightness - 1.0) > 0.005:
        rgb = ImageEnhance.Brightness(rgb).enhance(max(0.0, brightness))
    contrast = float(filters.get("contrast", 1.0) or 1.0)
    if abs(contrast - 1.0) > 0.005:
        rgb = ImageEnhance.Contrast(rgb).enhance(max(0.0, contrast))
    saturation = float(filters.get("saturation", 1.0) or 1.0)
    if abs(saturation - 1.0) > 0.005:
        rgb = ImageEnhance.Color(rgb).enhance(max(0.0, saturation))
    warmth = float(filters.get("warmth", 0.0) or 0.0)
    if abs(warmth) > 0.005:
        arr = np.asarray(rgb, dtype=np.float32)
        shift = warmth * 42.0
        arr[..., 0] = np.clip(arr[..., 0] + shift, 0.0, 255.0)
        arr[..., 2] = np.clip(arr[..., 2] - shift, 0.0, 255.0)
        rgb = Image.fromarray(arr.astype(np.uint8), "RGB")
    sharpness = float(filters.get("sharpness", 1.0) or 1.0)
    if abs(sharpness - 1.0) > 0.005:
        rgb = ImageEnhance.Sharpness(rgb).enhance(max(0.0, sharpness))

    blur = float(filters.get("blur", 0.0) or 0.0) * scale
    if blur > 0.35:
        rgb = rgb.filter(ImageFilter.GaussianBlur(radius=blur))

    vignette = float(filters.get("vignette", 0.0) or 0.0)
    if vignette > 0.005:
        arr = np.asarray(rgb, dtype=np.float32)
        mask = _vignette_mask(rgb.width, rgb.height)
        arr *= (1.0 - 0.9 * min(1.0, vignette) * mask)[..., None]
        rgb = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))

    result = rgb.convert("RGBA")
    result.putalpha(alpha)
    return result


def apply_opacity(image: Image.Image, opacity: float) -> Image.Image:
    if opacity >= 0.999:
        return image
    if opacity <= 0.001:
        out = image.copy()
        out.putalpha(Image.new("L", out.size, 0))
        return out
    alpha = image.getchannel("A").point(lambda value: int(value * opacity))
    out = image.copy()
    out.putalpha(alpha)
    return out


def composite_at(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    left = max(0, x)
    top = max(0, y)
    right = min(dst.width, x + src.width)
    bottom = min(dst.height, y + src.height)
    if right <= left or bottom <= top:
        return
    crop = src.crop((left - x, top - y, right - x, bottom - y))
    dst.alpha_composite(crop, (left, top))


def fade_envelope(clip: Clip, t: float) -> float:
    local = t - clip.start
    envelope = 1.0
    fade_in = float(clip.filters.get("fade_in", 0.0) or 0.0)
    fade_out = float(clip.filters.get("fade_out", 0.0) or 0.0)
    if fade_in > 0.001:
        envelope = min(envelope, max(0.0, local / fade_in))
    if fade_out > 0.001:
        envelope = min(envelope, max(0.0, (clip.duration - local) / fade_out))
    return max(0.0, min(1.0, envelope))


def animation_phase(animation, clip: Clip, t: float) -> float:
    """0..1 authored time: intros run forward at the start, endings backward at the end."""
    span = max(0.05, min(animation.duration, clip.duration))
    if animation.role == "outro":
        return clamp01((clip.end - t) / span)
    return clamp01((t - clip.start) / span)


def clip_motion(clip: Clip, t: float) -> Motion:
    animation = resolve(getattr(clip, "animation", "none"))
    if animation is None:
        return Motion()
    raw = animation_phase(animation, clip, t)
    override = getattr(clip, "anim_pos", None)
    direction = getattr(clip, "anim_direction", "auto")
    return animation.sample(
        raw,
        override if override else None,
        direction if direction and direction != "auto" else None,
    )


def render_text_layer(
    style: TextStyle,
    clip: Clip,
    canvas_width: int,
    canvas_height: int,
    project_height: int,
    opacity: float,
    progress: float = 1.0,
    motion: Motion | None = None,
) -> Image.Image:
    layer = Image.new("RGBA", (canvas_width, canvas_height), (0, 0, 0, 0))
    progress = clamp01(progress)
    motion = motion or Motion()
    opacity *= motion.opacity
    animation = getattr(style, "animation", "none")
    if animation == "fade":
        opacity *= progress
    font_factor = 0.8 + 0.2 * progress if animation == "pop" else 1.0
    font_factor *= motion.scale
    if animation == "pop":
        opacity *= progress
    if not style.text.strip() or opacity <= 0.001:
        return layer

    scale = canvas_height / max(1, project_height)
    font_size = max(6, int(round(style.size * scale * font_factor)))
    font = get_font(style.font, font_size, style.bold, style.italic)
    draw = ImageDraw.Draw(layer)
    lines = style.text.split("\n") or [""]
    try:
        ascent, descent = font.getmetrics()
    except Exception:
        ascent, descent = font_size, int(font_size * 0.25)
    spacing = max(1, int(font_size * 0.18))
    line_height = ascent + descent + spacing
    total_height = line_height * len(lines) - spacing

    base_x = style.x * canvas_width + motion.x * canvas_width / 2.0
    base_y = style.y * canvas_height + motion.y * canvas_height / 2.0
    if animation == "slide":
        base_y += (1.0 - progress) * canvas_height * 0.14
        opacity *= progress
    start_y = base_y - total_height / 2.0
    stroke = max(0, int(round(style.stroke_width * scale)))
    fill = parse_rgba(style.color)
    stroke_fill = parse_rgba(style.stroke_color)
    shadow_offset = max(2, int(round(font_size * 0.055))) if style.shadow else 0
    shadow_color = (0, 0, 0, 170)

    for index, line in enumerate(lines):
        center_y = start_y + index * line_height + (ascent + descent) / 2.0
        if style.align == "left":
            pos = (base_x, center_y)
            anchor = "lm"
        elif style.align == "right":
            pos = (base_x, center_y)
            anchor = "rm"
        else:
            pos = (base_x, center_y)
            anchor = "mm"

        def _draw(point: tuple[float, float], color, with_stroke: bool) -> None:
            try:
                draw.text(
                    point,
                    line,
                    font=font,
                    fill=color,
                    anchor=anchor,
                    stroke_width=stroke if with_stroke else 0,
                    stroke_fill=stroke_fill,
                )
            except (TypeError, ValueError, OSError):
                draw.text((point[0], point[1]), line, font=font, fill=color)

        if shadow_offset:
            _draw((pos[0] + shadow_offset, pos[1] + shadow_offset), shadow_color, True)
        _draw(pos, fill, True)

    if abs(motion.rotate) > 0.05:
        layer = layer.rotate(
            -motion.rotate,
            resample=Image.BICUBIC,
            center=(base_x, base_y),
        )
    return apply_opacity(layer, clamp01(opacity))


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


class FrameRenderer:
    """Renders a composited RGBA frame for one point in time."""

    _IMAGE_BUDGET = 256 * 1024 * 1024

    def __init__(self, project: Project, width: int, height: int) -> None:
        self.project = project
        self.width = max(2, int(width))
        self.height = max(2, int(height))
        self._readers: dict[str, VideoReader] = {}
        self._images: OrderedDict[str, Image.Image] = OrderedDict()
        self._image_bytes = 0
        self._gpu_failed = False

    def close(self) -> None:
        for reader in self._readers.values():
            reader.close()
        self._readers.clear()
        self._images.clear()
        self._image_bytes = 0

    # -- source access ---------------------------------------------------
    def _image_source(self, media) -> Image.Image | None:
        cached = self._images.get(media.id)
        if cached is not None:
            self._images.move_to_end(media.id)
            return cached
        try:
            with Image.open(media.path) as img:
                image = ImageOps.exif_transpose(img).convert("RGBA")
        except Exception:
            return None
        limit = max(self.width, self.height) * 2
        if image.width > limit or image.height > limit:
            if image.width >= image.height:
                size = (limit, max(1, round(image.height * limit / image.width)))
            else:
                size = (max(1, round(image.width * limit / image.height)), limit)
            image = accel.resize(image, size)
        wsize = image.width * image.height * 4
        self._images[media.id] = image
        self._image_bytes += wsize
        while self._image_bytes > self._IMAGE_BUDGET and len(self._images) > 1:
            _, evicted = self._images.popitem(last=False)
            self._image_bytes -= evicted.width * evicted.height * 4
        return image

    def _video_source(self, media, t: float) -> Image.Image | None:
        reader = self._readers.get(media.id)
        if reader is None:
            reader = VideoReader(media.path)
            self._readers[media.id] = reader
        frame = reader.frame(t)
        if frame is None:
            return None
        return frame.convert("RGBA")

    # -- layers ------------------------------------------------------------
    def _missing_banner(self) -> tuple[Image.Image, int, int]:
        banner_w = int(self.width * 0.55)
        banner_h = max(40, int(self.height * 0.12))
        layer = Image.new("RGBA", (banner_w, banner_h), (48, 12, 18, 220))
        draw = ImageDraw.Draw(layer)
        font = get_font("Arial", max(12, int(banner_h * 0.34)), True, False)
        draw.text(
            (banner_w // 2, banner_h // 2),
            "Media offline",
            font=font,
            anchor="mm",
            fill=(255, 120, 130, 255),
        )
        return (
            layer,
            (self.width - banner_w) // 2,
            (self.height - banner_h) // 2,
        )

    def _missing_layer(self, canvas: Image.Image) -> None:
        layer, x, y = self._missing_banner()
        composite_at(canvas, layer, x, y)

    def _fit_source(self, source: Image.Image, clip: Clip) -> Image.Image:
        if not clip.fill:
            return source
        canvas_ratio = self.width / max(1, self.height)
        source_ratio = source.width / max(1, source.height)
        if source_ratio > canvas_ratio + 1e-6:
            crop_w = max(1, int(round(source.height * canvas_ratio)))
            left = (source.width - crop_w) // 2
            return source.crop((left, 0, left + crop_w, source.height))
        if source_ratio < canvas_ratio - 1e-6:
            crop_h = max(1, int(round(source.width / canvas_ratio)))
            top = (source.height - crop_h) // 2
            return source.crop((0, top, source.width, top + crop_h))
        return source

    def _media_layer(self, clip: Clip, t: float) -> Image.Image | None:
        media = self.project.media.get(clip.media_id or "")
        if media is None or media.missing:
            return None
        local = t - clip.start
        if media.kind == "image":
            source = self._image_source(media)
        else:
            source = self._video_source(media, clip.source_in + local * clip.speed)
        if source is None:
            return None

        source = self._fit_source(source, clip)
        motion = clip_motion(clip, t)

        scale_factor = self.height / 1080.0
        fit = min(self.width / max(1, source.width), self.height / max(1, source.height))
        draw_scale = fit * max(0.05, clip.scale * motion.scale)
        target_w = max(1, int(round(source.width * draw_scale)))
        target_h = max(1, int(round(source.height * draw_scale)))
        # Downscale below the draw size so filters run on display-level pixels,
        # not on the full source resolution (saves large amounts of memory and CPU).
        if source.width > target_w or source.height > target_h:
            source = accel.resize(source, (target_w, target_h))
        if clip.flip_h:
            source = ImageOps.mirror(source)
        if clip.flip_v:
            source = ImageOps.flip(source)

        processed = apply_filters(source, clip.filters, scale_factor)
        if processed.size != (target_w, target_h):
            processed = accel.resize(processed, (target_w, target_h))

        rotation = clip.rotation + motion.rotate
        if abs(rotation) > 0.01:
            processed = processed.rotate(
                -rotation, expand=True, resample=Image.BICUBIC
            )

        opacity = clamp01(clip.opacity * motion.opacity) * fade_envelope(clip, t)
        processed = apply_opacity(processed, opacity)

        layer = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        center_x = self.width / 2.0 + (clip.pos_x + motion.x) * self.width / 2.0
        center_y = self.height / 2.0 + (clip.pos_y + motion.y) * self.height / 2.0
        composite_at(
            layer,
            processed,
            int(round(center_x - processed.width / 2.0)),
            int(round(center_y - processed.height / 2.0)),
        )
        return layer

    def _media_layer_gpu(self, clip: Clip, t: float):
        media = self.project.media.get(clip.media_id or "")
        if media is None or media.missing:
            return None
        local = t - clip.start
        if media.kind == "image":
            source = self._image_source(media)
        else:
            source = self._video_source(media, clip.source_in + local * clip.speed)
        if source is None:
            return None
        source = self._fit_source(source, clip)
        motion = clip_motion(clip, t)

        scale_factor = self.height / 1080.0
        fit = min(self.width / max(1, source.width), self.height / max(1, source.height))
        draw_scale = fit * max(0.05, clip.scale * motion.scale)
        target_w = max(1, int(round(source.width * draw_scale)))
        target_h = max(1, int(round(source.height * draw_scale)))

        bgra = gpu_render.layer(
            source,
            (target_w, target_h),
            clip.flip_h,
            clip.flip_v,
            clip.filters,
            scale_factor,
        )
        size = (target_w, target_h)
        rotation = clip.rotation + motion.rotate
        if abs(rotation) > 0.01:
            bgra, size = gpu_render.rotate(bgra, size, -rotation)

        opacity = clamp01(clip.opacity * motion.opacity) * fade_envelope(clip, t)
        bgra = gpu_render.apply_opacity(bgra, opacity)
        if bgra is None:
            return (None, size, 0, 0)

        center_x = self.width / 2.0 + (clip.pos_x + motion.x) * self.width / 2.0
        center_y = self.height / 2.0 + (clip.pos_y + motion.y) * self.height / 2.0
        x = int(round(center_x - size[0] / 2.0))
        y = int(round(center_y - size[1] / 2.0))
        return bgra, size, x, y

    def _text_layer(self, clip: Clip, t: float) -> Image.Image | None:
        if clip.text is None:
            return None
        opacity = clamp01(clip.opacity) * fade_envelope(clip, t)
        progress = 1.0
        motion = Motion()
        animation = getattr(clip.text, "animation", "none")
        if animation.startswith("anim:"):
            preset = resolve(animation)
            if preset is not None:
                raw = animation_phase(preset, clip, t)
                override = getattr(clip, "anim_pos", None)
                direction = getattr(clip, "anim_direction", "auto")
                motion = preset.sample(
                    raw,
                    override if override else None,
                    direction if direction and direction != "auto" else None,
                )
        elif animation != "none":
            intro = min(0.5, max(0.15, clip.duration * 0.4))
            raw = clamp01((t - clip.start) / intro)
            progress = 1.0 - (1.0 - raw) ** 3
        return render_text_layer(
            clip.text,
            clip,
            self.width,
            self.height,
            self.project.height,
            opacity,
            progress,
            motion,
        )

    # -- public ------------------------------------------------------------
    def render(self, t: float) -> Image.Image:
        if not self._gpu_failed and gpu_render.available():
            try:
                return self._render_gpu(t)
            except Exception:
                self._gpu_failed = True
        return self._render_cpu(t)

    def _render_gpu(self, t: float) -> Image.Image:
        t = max(0.0, float(t))
        canvas_size = (self.width, self.height)
        canvas = gpu_render.blank(
            self.width, self.height, parse_rgba(self.project.background)
        )

        for track in self.project.tracks:
            if track.kind == "audio" or track.hidden:
                continue
            for clip in track.clips:
                if not (clip.start <= t < clip.end - 1e-9):
                    continue
                if clip.kind == "text":
                    layer = self._text_layer(clip, t)
                    if layer is not None:
                        canvas = gpu_render.overlay(canvas, layer)
                    continue
                packed = self._media_layer_gpu(clip, t)
                if packed is None:
                    banner, bx, by = self._missing_banner()
                    canvas = gpu_render.place(
                        canvas,
                        gpu_render.from_image(banner),
                        banner.size,
                        bx,
                        by,
                        canvas_size,
                    )
                    continue
                bgra, size, x, y = packed
                if bgra is None:
                    continue
                canvas = gpu_render.place(canvas, bgra, size, x, y, canvas_size)

        grade = getattr(self.project, "grade", None)
        if (
            grade is not None
            and not grade.is_neutral()
            and grade.active_at(t)
        ):
            canvas = gpu_render.filter_bgr(
                canvas, grade.filter_values(), self.height / 1080.0, canvas_size
            )

        return gpu_render.to_image(canvas)

    def _render_cpu(self, t: float) -> Image.Image:
        t = max(0.0, float(t))
        canvas = Image.new(
            "RGBA", (self.width, self.height), parse_rgba(self.project.background)
        )

        for track in self.project.tracks:
            if track.kind == "audio" or track.hidden:
                continue
            for clip in track.clips:
                if not (clip.start <= t < clip.end - 1e-9):
                    continue
                if clip.kind == "text":
                    layer = self._text_layer(clip, t)
                else:
                    layer = self._media_layer(clip, t)
                    if layer is None:
                        self._missing_layer(canvas)
                        continue
                if layer is not None:
                    canvas.alpha_composite(layer)

        grade = getattr(self.project, "grade", None)
        if (
            grade is not None
            and not grade.is_neutral()
            and grade.active_at(t)
        ):
            canvas = apply_filters(canvas, grade.filter_values(), self.height / 1080.0)

        return canvas.convert("RGB")