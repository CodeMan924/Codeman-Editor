"""Background MP4 exporter: raw frames to ffmpeg plus timeline audio mixing."""
from __future__ import annotations

import math
import os
import subprocess
import tempfile
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .gpu import encoder_args, label_for, resolve as resolve_encoder
from .media import NO_WINDOW, ffmpeg_path
from .model import Project
from .render import FrameRenderer


class ExportError(Exception):
    pass


def _atempo_chain(speed: float) -> str:
    parts: list[str] = []
    speed = max(0.05, min(speed, 20.0))
    while speed > 2.0:
        parts.append("atempo=2.0")
        speed /= 2.0
    while speed < 0.5:
        parts.append("atempo=0.5")
        speed /= 0.5
    parts.append(f"atempo={speed:.4f}")
    return ",".join(parts)


def collect_audio(project: Project) -> list[dict]:
    specs: list[dict] = []
    for track in project.tracks:
        if track.kind == "text" or track.muted:
            continue
        for clip in track.clips:
            if clip.volume <= 0.001:
                continue
            if clip.kind not in ("video", "audio"):
                continue
            media = project.media.get(clip.media_id or "")
            if media is None or media.missing or not media.has_audio:
                continue
            src_start = max(0.0, clip.source_in)
            src_end = max(src_start + 0.02, clip.source_in + clip.duration * clip.speed)
            specs.append(
                {
                    "path": media.path,
                    "start": max(0.0, clip.start),
                    "src_start": src_start,
                    "src_end": src_end,
                    "speed": max(0.1, clip.speed),
                    "volume": max(0.0, min(2.0, clip.volume)),
                    "duration": max(0.02, clip.duration),
                    "fade_in": max(0.0, float(clip.filters.get("fade_in", 0.0) or 0.0)),
                    "fade_out": max(0.0, float(clip.filters.get("fade_out", 0.0) or 0.0)),
                }
            )
    specs.sort(key=lambda spec: (spec["start"], spec["path"]))
    return specs


def _audio_chain(spec: dict) -> list[str]:
    """Filter chain that trims, retimes and places one audio clip."""
    chain = [
        f"atrim=start={spec['src_start']:.6f}:end={spec['src_end']:.6f}",
        "asetpts=PTS-STARTPTS",
    ]
    if abs(spec["speed"] - 1.0) > 0.001:
        chain.append(_atempo_chain(spec["speed"]))
    chain.append(f"volume={spec['volume']:.4f}")
    if spec["fade_in"] > 0.001:
        chain.append(f"afade=t=in:st=0:d={min(spec['fade_in'], spec['duration']):.4f}")
    if spec["fade_out"] > 0.001:
        fade_start = max(0.0, spec["duration"] - spec["fade_out"])
        chain.append(
            f"afade=t=out:st={fade_start:.4f}:d={min(spec['fade_out'], spec['duration']):.4f}"
        )
    chain.append("aresample=48000")
    if spec["start"] > 0.0005:
        chain.append(f"adelay={int(round(spec['start'] * 1000))}:all=1")
    return chain


def build_audio_mix(
    project: Project, out_path: str, cancel: threading.Event | None = None
) -> bool:
    """Render the timeline audio to a PCM WAV for preview playback."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        return False
    specs = collect_audio(project)
    if not specs:
        return False
    total = max(0.1, project.duration)
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    for spec in specs:
        cmd += ["-i", spec["path"]]
    filters: list[str] = []
    labels: list[str] = []
    for index, spec in enumerate(specs):
        filters.append(
            f"[{index}:a]" + ",".join(_audio_chain(spec)) + f"[a{index}]"
        )
        labels.append(f"[a{index}]")
    if len(labels) == 1:
        filters.append(f"{labels[0]}apad,atrim=0:{total:.6f}[aout]")
    else:
        filters.append(
            "".join(labels)
            + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0"
            + f",apad,atrim=0:{total:.6f}[aout]"
        )
    cmd += [
        "-filter_complex",
        ";".join(filters),
        "-map",
        "[aout]",
        "-ac",
        "2",
        "-ar",
        "48000",
        "-c:a",
        "pcm_s16le",
        out_path,
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
    except OSError:
        return False
    return_code: int | None = None
    try:
        while True:
            try:
                return_code = proc.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if cancel is not None and cancel.is_set():
                    return False
    finally:
        if proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
    return return_code == 0 and Path(out_path).exists()


class AudioMixJob(QThread):
    """Builds the preview audio mix off the GUI thread."""

    ready = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        project_data: dict,
        out_path: str,
        signature: tuple,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project_data = project_data
        self.out_path = str(out_path)
        self.signature = signature
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def _discard(self) -> None:
        try:
            target = Path(self.out_path)
            if target.exists():
                target.unlink()
        except OSError:
            pass

    def run(self) -> None:
        try:
            project = Project.from_dict(self.project_data)
            ok = build_audio_mix(project, self.out_path, self._cancel)
        except Exception as exc:  # report to the UI
            self._discard()
            self.failed.emit(str(exc).strip() or exc.__class__.__name__)
            return
        if self._cancel.is_set():
            self._discard()
            return
        if ok:
            self.ready.emit(self.out_path)
        else:
            self._discard()
            self.failed.emit("Could not prepare the audio preview")


def build_export_command(
    project: Project,
    out_path: str,
    width: int,
    height: int,
    fps: float,
    crf: int,
    codec: str | None = None,
    fmt: str = "mp4",
) -> tuple[list[str], float, list[dict]]:
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise ExportError(
            "FFmpeg was not found. Re-run setup or install it with:\n"
            "  pip install imageio-ffmpeg"
        )
    width = max(2, int(width) // 2 * 2)
    height = max(2, int(height) // 2 * 2)
    fps = max(1.0, float(fps))
    total = max(0.1, project.duration)
    specs = collect_audio(project)

    cmd = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        f"{fps:g}",
        "-i",
        "-",
    ]
    if fmt == "gif":
        cmd += [
            "-vf",
            "split[a][b];[a]palettegen=stats_mode=diff[p];"
            "[b][p]paletteuse=dither=bayer:bayer_scale=3",
            "-loop",
            "0",
            "-t",
            f"{total:.6f}",
            str(out_path),
        ]
        return cmd, total, []

    for spec in specs:
        cmd += ["-i", spec["path"]]

    if specs:
        filters: list[str] = []
        labels: list[str] = []
        for index, spec in enumerate(specs, start=1):
            filters.append(
                f"[{index}:a]" + ",".join(_audio_chain(spec)) + f"[a{index}]"
            )
            labels.append(f"[a{index}]")
        if len(labels) == 1:
            filters.append(f"{labels[0]}apad,atrim=0:{total:.6f}[aout]")
        else:
            filters.append(
                "".join(labels)
                + f"amix=inputs={len(labels)}:duration=longest:dropout_transition=0:normalize=0"
                + f",apad,atrim=0:{total:.6f}[aout]"
            )
        cmd += [
            "-filter_complex",
            ";".join(filters),
            "-map",
            "0:v:0",
            "-map",
            "[aout]",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
        ]
    else:
        cmd += ["-an"]

    cmd += [
        *encoder_args(codec, crf),
        "-movflags",
        "+faststart",
        "-t",
        f"{total:.6f}",
        str(out_path),
    ]
    return cmd, total, specs


class ExportJob(QThread):
    progress = Signal(int)
    status = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(
        self,
        project_data: dict,
        out_path: str,
        width: int,
        height: int,
        fps: float,
        crf: int,
        encoder: str = "auto",
        fmt: str = "mp4",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.project_data = project_data
        self.out_path = str(out_path)
        self.width = width
        self.height = height
        self.fps = float(fps)
        self.crf = int(crf)
        self.encoder = encoder
        self.fmt = fmt
        self._cancel = threading.Event()
        self.cancelled = False

    def cancel(self) -> None:
        self._cancel.set()

    def _read_error(self, error_file) -> str:
        try:
            error_file.seek(0)
            return error_file.read().decode("utf-8", "replace")
        except Exception:
            return ""

    def run(self) -> None:
        try:
            project = Project.from_dict(self.project_data)
            codec = None if self.fmt == "gif" else resolve_encoder(self.encoder)
            if codec:
                self.status.emit(f"Hardware encode: {label_for(codec)}")
            try:
                self._encode(project, codec)
            except ExportError:
                if codec is None or self._cancel.is_set():
                    raise
                self._cleanup_partial()
                self.progress.emit(0)
                self.status.emit(
                    f"{label_for(codec)} is unavailable right now — "
                    "continuing with the CPU encoder…"
                )
                self._encode(project, None)
            self.progress.emit(100)
            self.finished_ok.emit(self.out_path)
        except Exception as exc:  # report to the UI
            self._cleanup_partial()
            if self.cancelled or self._cancel.is_set():
                self.failed.emit("Export cancelled.")
            else:
                message = str(exc).strip() or exc.__class__.__name__
                self.failed.emit(message)

    def _encode(self, project: Project, codec: str | None) -> None:
        cmd, total, _specs = build_export_command(
            project, self.out_path, self.width, self.height, self.fps, self.crf, codec,
            self.fmt,
        )
        Path(self.out_path).parent.mkdir(parents=True, exist_ok=True)
        error_file = tempfile.TemporaryFile()
        proc: subprocess.Popen | None = None
        renderer: FrameRenderer | None = None
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=error_file,
                creationflags=NO_WINDOW,
            )
            renderer = FrameRenderer(project, self.width, self.height)
            frames = max(1, int(math.ceil(total * self.fps)))
            target_label = "GIF" if self.fmt == "gif" else label_for(codec)
            self.status.emit(f"Rendering frames · {target_label}")
            self.progress.emit(0)

            for index in range(frames):
                if self._cancel.is_set():
                    self.cancelled = True
                    raise ExportError("Export cancelled.")
                frame = renderer.render(index / self.fps)
                data = frame.tobytes()
                try:
                    assert proc.stdin is not None
                    proc.stdin.write(data)
                except (BrokenPipeError, OSError) as exc:
                    raise ExportError(
                        "FFmpeg stopped while encoding.\n" + self._read_error(error_file)[-1200:]
                    ) from exc
                if index % 4 == 0 or index == frames - 1:
                    self.progress.emit(int(index * 100 / frames))

            if self._cancel.is_set():
                self.cancelled = True
                raise ExportError("Export cancelled.")

            assert proc.stdin is not None
            try:
                proc.stdin.close()
            except OSError:
                pass
            self.status.emit("Finishing GIF…" if self.fmt == "gif" else "Finishing MP4…")
            return_code = proc.wait(timeout=1800)
            error_text = self._read_error(error_file)

            if return_code != 0:
                tail = "\n".join(error_text.strip().splitlines()[-10:]) or "(no ffmpeg output)"
                raise ExportError(f"FFmpeg exited with code {return_code}.\n\n{tail}")
        finally:
            if renderer is not None:
                renderer.close()
            if proc is not None and proc.poll() is None:
                try:
                    proc.kill()
                    proc.wait(timeout=10)
                except Exception:
                    pass
            try:
                error_file.close()
            except Exception:
                pass

    def _cleanup_partial(self) -> None:
        try:
            if Path(self.out_path).exists():
                os.remove(self.out_path)
        except OSError:
            pass