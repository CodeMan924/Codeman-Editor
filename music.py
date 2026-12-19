"""Song engine for the music creator: notes, drums, synthesis and WAV export."""
from __future__ import annotations

import json
import math
import random
import wave
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SR = 44100
STEPS_PER_BAR = 8
MELODY_ROWS = 13

ROOTS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

SCALES = {
    "Major": [0, 2, 4, 5, 7, 9, 11],
    "Minor": [0, 2, 3, 5, 7, 8, 10],
    "Dorian": [0, 2, 3, 5, 7, 9, 10],
    "Mixolydian": [0, 2, 4, 5, 7, 9, 10],
    "Pentatonic": [0, 2, 4, 7, 9],
    "Minor pentatonic": [0, 3, 5, 7, 10],
    "Blues": [0, 3, 5, 6, 7, 10],
    "Chromatic": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11],
}

INSTRUMENTS = ["Piano", "Marimba", "Pluck", "Synth", "Bell", "Organ"]
DRUM_LANES = ("kick", "snare", "hat", "clap")
LANES = ("melody", "bass") + DRUM_LANES
LANE_LABELS = {
    "melody": "Melody",
    "bass": "Bass",
    "kick": "Kick",
    "snare": "Snare",
    "hat": "Hat",
    "clap": "Clap",
}

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def _clamp(value, low, high):
    return max(low, min(high, value))


def midi_for_row(root: str, octave: int, scale: str, row: int) -> int:
    root = root if root in ROOTS else "C"
    scale = scale if scale in SCALES else "Major"
    degrees = SCALES[scale]
    row = int(_clamp(row, 0, MELODY_ROWS - 1))
    base = 12 * (int(_clamp(octave, 1, 6)) + 1) + ROOTS.index(root)
    span = degrees[row % len(degrees)] + 12 * (row // len(degrees))
    return base + span


def freq_for_midi(midi: int) -> float:
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)


def midi_name(midi: int) -> str:
    return f"{NOTE_NAMES[midi % 12]}{midi // 12 - 1}"


def note_name_for_row(root: str, octave: int, scale: str, row: int) -> str:
    return midi_name(midi_for_row(root, octave, scale, row))


@dataclass
class Song:
    name: str = "Untitled song"
    bpm: int = 112
    bars: int = 4
    root: str = "C"
    scale: str = "Major"
    octave: int = 3
    instrument: str = "Piano"
    swing: float = 0.0
    reverb: float = 0.15
    volume_melody: float = 0.9
    volume_bass: float = 0.8
    volume_drums: float = 0.8
    mute_melody: bool = False
    mute_bass: bool = False
    mute_drums: bool = False
    melody: list[list[int]] = field(default_factory=list)
    bass: list[int] = field(default_factory=list)
    kick: list[int] = field(default_factory=list)
    snare: list[int] = field(default_factory=list)
    hat: list[int] = field(default_factory=list)
    clap: list[int] = field(default_factory=list)

    # -- timing -----------------------------------------------------------
    def step_seconds(self) -> float:
        return 60.0 / max(40, int(self.bpm)) / 2.0

    @property
    def steps(self) -> int:
        return max(1, int(self.bars)) * STEPS_PER_BAR

    def duration(self) -> float:
        return self.steps * self.step_seconds()

    def bar_of_step(self, step: int) -> int:
        return step // STEPS_PER_BAR

    # -- editing ----------------------------------------------------------
    def lane_steps(self, lane: str) -> list[int]:
        return list(getattr(self, lane))

    def cell_active(self, lane: str, step: int, row: int) -> bool:
        if lane == "melody":
            return [int(step), int(row)] in self.melody
        if lane == "bass":
            return int(step) in self.bass
        return int(step) in getattr(self, lane)

    def set_cell(self, lane: str, step: int, row: int, on: bool) -> bool:
        step = int(step)
        row = int(_clamp(row, 0, MELODY_ROWS - 1))
        if not (0 <= step < self.steps):
            return False
        if lane == "melody":
            cell = [step, row]
            present = cell in self.melody
            if on and not present:
                self.melody.append(cell)
                self.melody.sort()
                return True
            if not on and present:
                self.melody.remove(cell)
                return True
            return False
        if lane == "bass":
            steps = self.bass
        elif lane in DRUM_LANES:
            steps = getattr(self, lane)
        else:
            return False
        present = step in steps
        if on and not present:
            steps.append(step)
            steps.sort()
            return True
        if not on and present:
            steps.remove(step)
            return True
        return False

    def clear_lane(self, lane: str) -> None:
        if lane == "melody":
            self.melody.clear()
        elif lane in LANES:
            getattr(self, lane).clear()

    def clear(self) -> None:
        for lane in LANES:
            self.clear_lane(lane)

    def trim(self) -> None:
        limit = self.steps
        self.melody = [c for c in self.melody if 0 <= c[0] < limit]
        for lane in ("bass",) + DRUM_LANES:
            setattr(self, lane, [s for s in getattr(self, lane) if 0 <= s < limit])

    def count_notes(self) -> int:
        return (
            len(self.melody)
            + len(self.bass)
            + len(self.kick)
            + len(self.snare)
            + len(self.hat)
            + len(self.clap)
        )

    # -- serialisation ----------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "format": "codeman-song",
            "version": 1,
            "name": self.name,
            "bpm": int(self.bpm),
            "bars": int(self.bars),
            "root": self.root,
            "scale": self.scale,
            "octave": int(self.octave),
            "instrument": self.instrument,
            "swing": float(self.swing),
            "reverb": float(self.reverb),
            "volume_melody": float(self.volume_melody),
            "volume_bass": float(self.volume_bass),
            "volume_drums": float(self.volume_drums),
            "mute_melody": bool(self.mute_melody),
            "mute_bass": bool(self.mute_bass),
            "mute_drums": bool(self.mute_drums),
            "melody": [[int(s), int(r)] for s, r in self.melody],
            "bass": [int(s) for s in self.bass],
            "kick": [int(s) for s in self.kick],
            "snare": [int(s) for s in self.snare],
            "hat": [int(s) for s in self.hat],
            "clap": [int(s) for s in self.clap],
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Song":
        song = cls()
        try:
            song.name = str(raw.get("name", song.name))[:80] or song.name
            song.bpm = int(_clamp(int(raw.get("bpm", song.bpm)), 40, 240))
            song.bars = int(_clamp(int(raw.get("bars", song.bars)), 1, 16))
            root = str(raw.get("root", song.root))
            song.root = root if root in ROOTS else song.root
            scale = str(raw.get("scale", song.scale))
            song.scale = scale if scale in SCALES else song.scale
            song.octave = int(_clamp(int(raw.get("octave", song.octave)), 1, 6))
            instrument = str(raw.get("instrument", song.instrument))
            song.instrument = instrument if instrument in INSTRUMENTS else song.instrument
            song.swing = float(_clamp(float(raw.get("swing", song.swing)), 0.0, 0.6))
            song.reverb = float(_clamp(float(raw.get("reverb", song.reverb)), 0.0, 1.0))
            song.volume_melody = float(
                _clamp(float(raw.get("volume_melody", song.volume_melody)), 0.0, 1.5)
            )
            song.volume_bass = float(
                _clamp(float(raw.get("volume_bass", song.volume_bass)), 0.0, 1.5)
            )
            song.volume_drums = float(
                _clamp(float(raw.get("volume_drums", song.volume_drums)), 0.0, 1.5)
            )
            song.mute_melody = bool(raw.get("mute_melody", False))
            song.mute_bass = bool(raw.get("mute_bass", False))
            song.mute_drums = bool(raw.get("mute_drums", False))
            for step, row in raw.get("melody", []):
                song.set_cell("melody", int(step), int(row), True)
            for lane in ("bass",) + DRUM_LANES:
                for step in raw.get(lane, []):
                    song.set_cell(lane, int(step), 0, True)
        except (TypeError, ValueError):
            return cls()
        song.trim()
        return song


# -- synthesis -------------------------------------------------------------

def _normalize(sig: np.ndarray, peak: float = 0.8) -> np.ndarray:
    top = float(np.max(np.abs(sig))) if sig.size else 0.0
    if top > 1e-9:
        sig = sig * (peak / top)
    return sig.astype(np.float32)


def _decay_env(n: int, decay: float, attack: float = 0.004) -> np.ndarray:
    t = np.arange(n, dtype=np.float32) / SR
    env = np.exp(-t / max(0.01, decay)).astype(np.float32)
    a = max(1, int(attack * SR))
    if a < n:
        env[:a] *= np.linspace(0.0, 1.0, a, dtype=np.float32)
    return env


def _noise(n: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed & 0xFFFFFFFF).uniform(-1.0, 1.0, n).astype(np.float32)


def _piano(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    sig = np.zeros(n, np.float64)
    for k in range(1, 7):
        amp = 1.0 / (k ** 1.6)
        partial = freq * k * (1.0 + 0.0004 * k * k)
        sig += amp * np.sin(2 * math.pi * partial * t) * np.exp(
            -t / (1.5 / (1.0 + 0.32 * (k - 1)))
        )
    return _normalize(sig.astype(np.float32) * _decay_env(n, 1.6, 0.003))


def _marimba(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    sig = (
        np.sin(2 * math.pi * freq * t) * np.exp(-t / 0.34)
        + 0.38 * np.sin(2 * math.pi * freq * 3.94 * t) * np.exp(-t / 0.16)
        + 0.12 * np.sin(2 * math.pi * freq * 9.2 * t) * np.exp(-t / 0.07)
    ).astype(np.float32)
    return _normalize(sig * _decay_env(n, 0.5, 0.002), 0.75)


def _pluck(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    period = max(2, int(round(SR / max(30.0, freq))))
    rng = np.random.default_rng(int(freq * 17) & 0xFFFF)
    delay = rng.uniform(-1.0, 1.0, period).astype(np.float32)
    out = np.zeros(n, np.float32)
    pos = 0
    while pos < n:
        take = min(period, n - pos)
        out[pos:pos + take] = delay[:take]
        pos += period
        delay = (0.5 * (delay + np.roll(delay, 1)) * 0.996).astype(np.float32)
    return _normalize(out * _decay_env(n, seconds * 0.75, 0.002), 0.8)


def _synth(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    saw1 = 2.0 * np.mod(t * freq, 1.0) - 1.0
    saw2 = 2.0 * np.mod(t * freq * 1.006, 1.0) - 1.0
    sub = np.sign(np.sin(2 * math.pi * freq * 0.5 * t))
    sig = (0.55 * saw1 + 0.35 * saw2 + 0.12 * sub).astype(np.float32)
    kernel = np.ones(9, dtype=np.float32) / 9.0
    sig = np.convolve(sig, kernel, mode="same").astype(np.float32)
    return _normalize(sig * _decay_env(n, 0.6, 0.003), 0.7)


def _bell(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    mod = 1.6 * np.sin(2 * math.pi * freq * 2.01 * t)
    sig = np.sin(2 * math.pi * freq * t + mod).astype(np.float32)
    sig += 0.3 * np.sin(2 * math.pi * freq * 3.0 * t).astype(np.float32)
    return _normalize(sig * _decay_env(n, 1.3, 0.002), 0.7)


def _organ(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    sig = np.zeros(n, np.float32)
    for k, amp in ((1, 1.0), (2, 0.5), (3, 0.32), (4, 0.18), (6, 0.1)):
        sig += (amp * np.sin(2 * math.pi * freq * k * t)).astype(np.float32)
    env = np.ones(n, np.float32)
    a = max(1, int(0.02 * SR))
    env[:a] = np.linspace(0.0, 1.0, a, dtype=np.float32)
    r = max(1, min(n, int(0.05 * SR)))
    env[-r:] *= np.linspace(1.0, 0.0, r, dtype=np.float32)
    return _normalize(sig * env / 2.2, 0.7)


def instrument_note(instrument: str, freq: float, seconds: float) -> np.ndarray:
    seconds = float(_clamp(seconds, 0.08, 4.0))
    freq = float(_clamp(freq, 25.0, 5000.0))
    if instrument == "Marimba":
        return _marimba(freq, seconds)
    if instrument == "Pluck":
        return _pluck(freq, seconds)
    if instrument == "Synth":
        return _synth(freq, seconds)
    if instrument == "Bell":
        return _bell(freq, seconds)
    if instrument == "Organ":
        return _organ(freq, seconds)
    return _piano(freq, seconds)


def _bass_note(freq: float, seconds: float) -> np.ndarray:
    n = max(64, int(SR * seconds))
    t = np.arange(n, dtype=np.float32) / SR
    sig = (
        np.sin(2 * math.pi * freq * t)
        + 0.35 * np.sin(2 * math.pi * freq * 2 * t)
        + 0.12 * np.sin(2 * math.pi * freq * 3 * t)
    ).astype(np.float32)
    return _normalize(sig * _decay_env(n, 0.5, 0.004), 0.85)


def drum_hit(lane: str) -> np.ndarray:
    if lane == "kick":
        n = int(0.42 * SR)
        t = np.arange(n, dtype=np.float32) / SR
        freq = 46.0 + 96.0 * np.exp(-t / 0.032)
        phase = 2 * math.pi * np.cumsum(freq) / SR
        sig = (np.sin(phase) * np.exp(-t / 0.19)).astype(np.float32)
        sig += _noise(n, 7) * _decay_env(n, 0.008, 0.0005) * 0.25
        return _normalize(sig, 0.95)
    if lane == "snare":
        n = int(0.32 * SR)
        t = np.arange(n, dtype=np.float32) / SR
        raw = _noise(n, 31)
        high = raw - np.concatenate(([0.0], raw[:-1])).astype(np.float32)
        sig = high * np.exp(-t / 0.085) * 0.9
        sig += (0.42 * np.sin(2 * math.pi * 188 * t) * np.exp(-t / 0.1)).astype(np.float32)
        sig += (0.18 * np.sin(2 * math.pi * 331 * t) * np.exp(-t / 0.06)).astype(np.float32)
        return _normalize(sig.astype(np.float32), 0.6)
    if lane == "hat":
        n = int(0.14 * SR)
        t = np.arange(n, dtype=np.float32) / SR
        raw = _noise(n, 57)
        high = raw - np.concatenate(([0.0], raw[:-1])).astype(np.float32)
        sig = (high * np.exp(-t / 0.024)).astype(np.float32)
        return _normalize(sig, 0.35)
    n = int(0.48 * SR)
    t = np.arange(n, dtype=np.float32) / SR
    sig = np.zeros(n, np.float32)
    for offset in (0.0, 0.011, 0.023):
        start = int(offset * SR)
        seg = n - start
        burst = _noise(seg, 91) - np.concatenate(([0.0], _noise(seg, 91)[:-1])).astype(np.float32)
        local_t = np.arange(seg, dtype=np.float32) / SR
        sig[start:] += burst * np.exp(-local_t / 0.02) * 0.7
    sig += (_noise(n, 93) * np.exp(-t / 0.14) * 0.35).astype(np.float32)
    return _normalize(sig, 0.5)


def _reverb(stereo: np.ndarray, amount: float) -> np.ndarray:
    amount = float(_clamp(amount, 0.0, 1.0))
    if amount <= 0.01 or len(stereo) < 100:
        return stereo
    wet = np.zeros_like(stereo)
    for delay_s, gain in ((0.031, 0.32), (0.047, 0.22), (0.071, 0.15)):
        k = int(delay_s * SR)
        if 0 < k < len(stereo):
            wet[k:, 0] += stereo[:-k, 1] * gain
            wet[k:, 1] += stereo[:-k, 0] * gain
    return (stereo + wet * (0.55 * amount)).astype(np.float32)


def render_song(song: Song, metronome: bool = False) -> np.ndarray:
    """Synthesise the whole song to a float32 stereo array."""
    step_s = song.step_seconds()
    steps = song.steps
    swing = float(_clamp(song.swing, 0.0, 0.6))
    total_s = steps * step_s + 2.4
    n = max(SR // 10, int(total_s * SR))
    mono = np.zeros(n, np.float32)

    def add(sig: np.ndarray, at: float, gain: float) -> None:
        start = max(0, int(at * SR))
        if start >= n or gain <= 0.0001:
            return
        end = min(n, start + len(sig))
        mono[start:end] += sig[: end - start] * gain

    def at_step(step: int) -> float:
        base = step * step_s
        if step % 2 == 1:
            base += swing * step_s * 0.5
        return base

    scale = SCALES.get(song.scale, SCALES["Major"])
    base_midi = 12 * (song.octave + 1) + ROOTS.index(
        song.root if song.root in ROOTS else "C"
    )

    if not song.mute_melody:
        gain = 0.85 * song.volume_melody
        for step, row in song.melody:
            if not (0 <= step < steps):
                continue
            midi = midi_for_row(song.root, song.octave, song.scale, row)
            sig = instrument_note(song.instrument, freq_for_midi(midi), step_s * 1.8)
            add(sig, at_step(step), gain)

    if not song.mute_bass:
        gain = 0.7 * song.volume_bass
        for step in song.bass:
            if not (0 <= step < steps):
                continue
            midi = base_midi - 12 + (7 if step % 4 else 0)
            add(_bass_note(freq_for_midi(midi), step_s * 2.0), at_step(step), gain)

    if not song.mute_drums:
        gain = 0.9 * song.volume_drums
        for lane in DRUM_LANES:
            hit = drum_hit(lane)
            lane_gain = {"kick": 0.9, "snare": 0.75, "hat": 0.45, "clap": 0.6}[lane]
            for step in getattr(song, lane):
                if 0 <= step < steps:
                    add(hit, at_step(step), gain * lane_gain)

    if metronome:
        click_n = int(0.03 * SR)
        click_t = np.arange(click_n, dtype=np.float32) / SR
        click = (
            np.sin(2 * math.pi * 1400 * click_t).astype(np.float32)
            * _decay_env(click_n, 0.008, 0.001)
        )
        for beat in range(0, steps, 2):
            add(click, at_step(beat), 0.16)

    stereo = np.stack([mono, mono], axis=1)
    stereo = _reverb(stereo, song.reverb)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak > 1e-9:
        stereo = np.tanh(stereo / peak * 1.05).astype(np.float32) * 0.92
    return stereo


def write_wav(path: str | Path, samples: np.ndarray) -> None:
    data = np.clip(np.asarray(samples, dtype=np.float32), -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2")
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())


def write_note_preview(
    instrument: str, freq: float, path: str | Path, seconds: float = 0.9
) -> None:
    sig = instrument_note(instrument, freq, seconds)
    write_wav(path, sig * 0.85)


def export_song_wav(song: Song, path: str | Path, metronome: bool = False) -> None:
    write_wav(path, render_song(song, metronome=metronome))


# -- presets ---------------------------------------------------------------

def _pattern(bars: int, per_bar: list[int]) -> list[int]:
    out: list[int] = []
    for bar in range(bars):
        out.extend(bar * STEPS_PER_BAR + offset for offset in per_bar)
    return out


def demo_song(which: str) -> Song:
    name = which if which in DEMOS else DEMOS[0]
    if name == "Basic beat":
        return Song(
            name="Basic beat",
            bpm=112,
            bars=4,
            root="C",
            scale="Major",
            octave=3,
            instrument="Piano",
            swing=0.0,
            reverb=0.18,
            melody=[
                [0, 7], [2, 9], [4, 8], [6, 7],
                [8, 5], [10, 7], [12, 8], [14, 10],
                [16, 9], [18, 7], [20, 5], [22, 4],
                [24, 6], [26, 8], [28, 7], [30, 6],
            ],
            bass=_pattern(4, [0, 4]),
            kick=_pattern(4, [0, 4]),
            snare=_pattern(4, [2, 6]),
            hat=_pattern(4, [1, 3, 5, 7]),
            clap=_pattern(4, [6]),
        )
    if name == "Pop parade":
        return Song(
            name="Pop parade",
            bpm=126,
            bars=4,
            root="G",
            scale="Major",
            octave=4,
            instrument="Marimba",
            swing=0.0,
            reverb=0.2,
            melody=[
                [0, 9], [1, 11], [2, 10], [4, 9], [6, 7],
                [8, 11], [9, 12], [10, 11], [12, 9], [14, 7],
                [16, 9], [17, 10], [18, 11], [20, 12], [22, 11],
                [24, 10], [26, 9], [28, 7], [30, 9],
            ],
            bass=_pattern(4, [0, 2, 4, 6]),
            kick=_pattern(4, [0, 3, 4]),
            snare=_pattern(4, [2, 6]),
            hat=list(range(0, 32, 1)),
            clap=_pattern(2, [2, 6]),
        )
    if name == "Lo-fi chill":
        return Song(
            name="Lo-fi chill",
            bpm=84,
            bars=4,
            root="A",
            scale="Minor pentatonic",
            octave=3,
            instrument="Pluck",
            swing=0.34,
            reverb=0.45,
            volume_melody=0.75,
            volume_bass=0.85,
            melody=[
                [0, 7], [3, 9], [6, 8],
                [8, 10], [11, 9], [14, 7],
                [16, 5], [19, 7], [22, 9],
                [24, 8], [27, 7], [30, 5],
            ],
            bass=_pattern(4, [0, 5]),
            kick=_pattern(4, [0, 5]),
            snare=_pattern(4, [4]),
            hat=_pattern(4, [2, 6]),
            clap=_pattern(4, [7]),
        )
    if name == "Chiptune":
        return Song(
            name="Chiptune",
            bpm=168,
            bars=4,
            root="C",
            scale="Major",
            octave=4,
            instrument="Synth",
            swing=0.0,
            reverb=0.08,
            melody=[
                [0, 9], [1, 10], [2, 9], [3, 7], [4, 9], [5, 12], [6, 9], [7, 7],
                [8, 10], [9, 11], [10, 10], [11, 9], [12, 7], [13, 9], [14, 10], [15, 9],
                [16, 12], [17, 10], [18, 9], [19, 7], [20, 9], [21, 10], [22, 12], [23, 14 - 2],
                [24, 9], [25, 7], [26, 9], [27, 10], [28, 9], [29, 7], [30, 5], [31, 7],
            ],
            bass=list(range(0, 32, 2)),
            kick=_pattern(4, [0, 4]),
            snare=_pattern(4, [2, 6]),
            hat=list(range(0, 32, 1)),
        )
    if name == "Latin night":
        return Song(
            name="Latin night",
            bpm=104,
            bars=4,
            root="D",
            scale="Dorian",
            octave=3,
            instrument="Marimba",
            swing=0.18,
            reverb=0.25,
            melody=[
                [0, 9], [2, 10], [3, 9], [5, 7],
                [8, 12], [10, 10], [11, 9], [13, 7],
                [16, 9], [18, 11], [19, 10], [21, 9],
                [24, 7], [26, 9], [27, 10], [29, 9],
            ],
            bass=_pattern(4, [0, 3, 6]),
            kick=_pattern(4, [0, 6]),
            snare=_pattern(4, [4]),
            hat=_pattern(4, [1, 3, 5, 7]),
            clap=_pattern(4, [2, 3, 6]),
        )
    return Song(
        name="Study bells",
        bpm=76,
        bars=4,
        root="F",
        scale="Pentatonic",
        octave=4,
        instrument="Bell",
        swing=0.0,
        reverb=0.55,
        volume_melody=0.7,
        volume_bass=0.55,
        volume_drums=0.5,
        melody=[
            [0, 9], [4, 11], [8, 12],
            [12, 9], [16, 7], [20, 9],
            [24, 11], [28, 9],
        ],
        bass=_pattern(4, [0]),
        kick=_pattern(4, [0]),
        hat=_pattern(4, [0, 4]),
    )


DEMOS = [
    "Basic beat",
    "Pop parade",
    "Lo-fi chill",
    "Chiptune",
    "Latin night",
    "Study bells",
]


def random_song(seed: int | None = None) -> Song:
    rng = random.Random(seed)
    scale = rng.choice(
        ["Major", "Minor", "Dorian", "Pentatonic", "Minor pentatonic", "Blues"]
    )
    song = Song(
        name="Random beat",
        bpm=rng.randint(88, 150),
        bars=4,
        root=rng.choice(ROOTS),
        scale=scale,
        octave=rng.randint(3, 4),
        instrument=rng.choice(INSTRUMENTS),
        swing=rng.choice([0.0, 0.0, 0.18, 0.3]),
        reverb=rng.choice([0.1, 0.2, 0.35]),
    )
    steps = song.steps
    for bar in range(song.bars):
        base = bar * STEPS_PER_BAR
        notes = rng.sample(range(4, 13), rng.randint(2, 4))
        for index, row in enumerate(notes):
            if rng.random() < 0.75:
                song.melody.append([base + min(7, index * 2 + rng.randint(0, 1)), row])
        if rng.random() < 0.7:
            song.kick.append(base)
        if rng.random() < 0.6:
            song.kick.append(base + rng.choice([3, 4, 5]))
        if rng.random() < 0.8:
            song.snare.append(base + 2)
            song.snare.append(base + 6)
        for step in range(8):
            if rng.random() < 0.55:
                song.hat.append(base + step)
        if rng.random() < 0.4:
            song.clap.append(base + rng.choice([2, 3, 6]))
        song.bass.extend([base, base + 4])
    song.melody.sort()
    for lane in ("bass", "kick", "snare", "hat", "clap"):
        getattr(song, lane).sort()
    song.melody = [c for c in song.melody if c[0] < steps]
    song.trim()
    return song


# -- files -----------------------------------------------------------------

def save_song(song: Song, path: str | Path) -> None:
    Path(path).write_text(json.dumps(song.to_dict(), indent=2), encoding="utf-8")


def load_song(path: str | Path) -> Song:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("Not a Codeman song file")
    return Song.from_dict(raw)