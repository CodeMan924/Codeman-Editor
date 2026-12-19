"""Text-to-speech through the Microsoft voices installed in Windows."""
from __future__ import annotations

import base64
import hashlib
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

from .config import CACHE_DIR
from .media import NO_WINDOW, ffmpeg_path

VOICE_DIR = CACHE_DIR / "voices"
try:
    VOICE_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

POWERSHELL = shutil.which("powershell") or shutil.which("pwsh") or "powershell"

_voices_cache: list["Voice"] | None = None


class TTSError(Exception):
    pass


@dataclass(frozen=True)
class Voice:
    name: str
    culture: str
    gender: str

    @property
    def label(self) -> str:
        parts = [self.name]
        if self.culture:
            parts.append(self.culture)
        if self.gender:
            parts.append(self.gender)
        return " · ".join(parts)


@dataclass(frozen=True)
class VoiceStyle:
    """A character layered on top of any installed Microsoft voice."""

    key: str
    label: str
    pitch: int
    rate: int
    description: str

    @property
    def label_with_hint(self) -> str:
        return f"{self.label} ({self.description})"


VOICE_STYLES = (
    VoiceStyle("natural", "Natural", 0, 0, "the installed voice, untouched"),
    VoiceStyle("deep", "Deep", -18, -7, "lower and slower"),
    VoiceStyle("bright", "Bright", 14, 4, "lighter and quicker"),
    VoiceStyle("trailer", "Movie trailer", -25, -12, "big, slow narration"),
    VoiceStyle("warm", "Warm", -8, -3, "soft and friendly"),
    VoiceStyle("excited", "Excited", 18, 10, "energetic delivery"),
    VoiceStyle("chipmunk", "Chipmunk", 36, 8, "high, playful squeak"),
)

_STYLE_BY_KEY = {style.key: style for style in VOICE_STYLES}


def style_options() -> list[VoiceStyle]:
    return list(VOICE_STYLES)


def voice_style(key: str | None) -> VoiceStyle:
    return _STYLE_BY_KEY.get((key or "").strip().lower(), VOICE_STYLES[0])


def style_label(key: str | None) -> str:
    return voice_style(key).label


def _run_powershell(script: str, timeout: float = 60.0) -> subprocess.CompletedProcess:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        return subprocess.run(
            [
                POWERSHELL,
                "-NoProfile",
                "-NonInteractive",
                "-EncodedCommand",
                encoded,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
        )
    except FileNotFoundError as exc:
        raise TTSError("Windows PowerShell was not found, so Microsoft voices are unavailable.") from exc
    except subprocess.TimeoutExpired as exc:
        raise TTSError("The Microsoft speech engine took too long to respond.") from exc


def list_voices(force: bool = False) -> list[Voice]:
    """Installed and enabled Microsoft speech voices (cached per session)."""
    global _voices_cache
    if _voices_cache is not None and not force:
        return list(_voices_cache)
    script = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
try {
  Add-Type -AssemblyName System.Speech
  $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
} catch {
  exit 1
}
foreach ($voice in $synth.GetInstalledVoices()) {
  if ($voice.Enabled) {
    $info = $voice.VoiceInfo
    Write-Output ($info.Name + '|' + $info.Culture.Name + '|' + $info.Gender)
  }
}
$synth.Dispose()
"""
    try:
        result = _run_powershell(script, timeout=40.0)
    except TTSError:
        _voices_cache = []
        return []
    voices: list[Voice] = []
    if result.returncode == 0:
        for line in (result.stdout or "").splitlines():
            parts = [part.strip() for part in line.strip().split("|")]
            if len(parts) >= 1 and parts[0]:
                voices.append(
                    Voice(
                        parts[0],
                        parts[1] if len(parts) > 1 else "",
                        parts[2] if len(parts) > 2 else "",
                    )
                )
    _voices_cache = voices
    return list(voices)


def available() -> bool:
    return bool(list_voices())


def default_voice(voices: list[Voice] | None = None) -> str:
    options = voices if voices is not None else list_voices()
    if not options:
        return ""
    for voice in options:
        if voice.culture.lower().startswith("en"):
            return voice.name
    return options[0].name


def voice_label(name: str, voices: list[Voice] | None = None) -> str:
    for voice in voices if voices is not None else list_voices():
        if voice.name == name:
            return voice.label
    return name


def _cache_key(text: str, voice: str, rate: int, volume: int, style: str) -> str:
    raw = f"{voice}|{rate}|{volume}|{style}|{text}"
    return hashlib.md5(raw.encode("utf-8", "replace")).hexdigest()


def wav_duration(path: str | Path) -> float:
    try:
        with wave.open(str(path), "rb") as source:
            rate = source.getframerate() or 1
            return source.getnframes() / float(rate)
    except Exception:
        return 0.0


def _normalize(source: Path, target: Path) -> None:
    ffmpeg = ffmpeg_path()
    if ffmpeg:
        try:
            result = subprocess.run(
                [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-i",
                    str(source),
                    "-ac",
                    "1",
                    "-ar",
                    "48000",
                    "-c:a",
                    "pcm_s16le",
                    str(target),
                ],
                capture_output=True,
                creationflags=NO_WINDOW,
            )
            if result.returncode == 0 and target.exists() and target.stat().st_size > 44:
                return
        except OSError:
            pass
    try:
        if target.exists():
            target.unlink()
        shutil.move(str(source), str(target))
    except OSError as exc:
        raise TTSError(f"Could not prepare the voice audio:\n{exc}") from exc


def synthesize(
    text: str,
    voice: str | None = None,
    rate: int = 0,
    volume: int = 100,
    style: str | None = "natural",
) -> tuple[Path, float]:
    """Render text with a Microsoft voice plus a character and return (wav, duration)."""
    text = (text or "").strip()
    if not text:
        raise TTSError("Type some text first — there is nothing to speak.")
    chosen = (voice or "").strip() or default_voice()
    if not chosen:
        raise TTSError(
            "No Microsoft speech voices are installed on this PC.\n"
            "Add one under Windows Settings → Time & language → Speech."
        )
    character = voice_style(style)
    rate = max(-10, min(10, int(rate) + character.rate))
    volume = max(0, min(100, int(volume)))

    try:
        VOICE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TTSError(f"Could not create the voiceover cache folder:\n{exc}") from exc

    digest = _cache_key(text, chosen, rate, volume, character.key)
    final_path = VOICE_DIR / f"{digest}.wav"
    if final_path.exists() and final_path.stat().st_size > 44:
        return final_path, wav_duration(final_path)

    raw = VOICE_DIR / f".{digest}.raw.wav"
    try:
        if raw.exists():
            raw.unlink()
    except OSError:
        pass

    text_b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    path_b64 = base64.b64encode(str(raw).encode("utf-8")).decode("ascii")
    safe_voice = chosen.replace("'", "''")
    speak = (
        "$escaped = [System.Security.SecurityElement]::Escape($text)\n"
        f"$ssml = '<speak version=\"1.0\" xmlns=\"http://www.w3.org/2001/10/synthesis\" "
        f"xml:lang=\"en-US\"><prosody pitch=\"{character.pitch:+d}%\">' + $escaped + "
        "'</prosody></speak>'\n"
        "try { $synth.SpeakSsml($ssml) } catch { $synth.Speak($text) }"
        if character.pitch
        else "$synth.Speak($text)"
    )
    script = f"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'Stop'
$text = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{text_b64}'))
$path = [System.Text.Encoding]::UTF8.GetString([System.Convert]::FromBase64String('{path_b64}'))
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = {rate}
$synth.Volume = {volume}
try {{
  $synth.SelectVoice('{safe_voice}')
}} catch {{
  $synth.Dispose()
  Write-Error ('The voice "' + '{safe_voice}' + '" is not available: ' + $_.Exception.Message)
  exit 2
}}
$synth.SetOutputToWaveFile($path)
{speak}
$synth.Dispose()
"""
    try:
        result = _run_powershell(script, timeout=180.0)
        if result.returncode != 0 or not raw.exists():
            detail = (result.stderr or result.stdout or "").strip().splitlines()
            message = detail[-1] if detail else "The Microsoft speech engine failed."
            raise TTSError(f"Voiceover failed.\n{message}")
        _normalize(raw, final_path)
    finally:
        try:
            if raw.exists():
                raw.unlink()
        except OSError:
            pass

    duration = wav_duration(final_path)
    if duration <= 0:
        raise TTSError("The Microsoft speech engine produced an empty voice audio file.")
    return final_path, duration