"""The duck's quack. The sound is computed here, so there is no audio file to download."""

import shutil
import subprocess
import sys
import tempfile
import wave
from functools import cache
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100
# Rough shape of a duck's voice: (center in Hz, width in Hz, strength)
RESONANCES = [(1100, 250, 1.0), (2100, 350, 0.8), (3200, 500, 0.35)]


def _one_quack(seconds: float, pitch: float) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    progress = t / seconds
    # The pitch jumps up, then falls. A fast wobble makes it raspy.
    frequency = pitch * (1 + 0.25 * np.exp(-((progress - 0.15) / 0.12) ** 2) - 0.25 * progress)
    frequency *= 1 + 0.03 * np.sin(2 * np.pi * 70 * t)
    phase = 2 * np.pi * np.cumsum(frequency) / SAMPLE_RATE

    sound = np.zeros_like(t)
    for n in range(1, 25):
        strength = 0.05 + sum(s * np.exp(-(((n * pitch) - c) / w) ** 2) for c, w, s in RESONANCES)
        sound += strength * np.sin(n * phase)
    fade_in = np.minimum(1, t / 0.012)
    fade_out = np.minimum(1, (seconds - t) / 0.07)
    return sound * fade_in * fade_out


def quack() -> np.ndarray:
    """Two quacks, as samples from -1 to 1."""
    gap = np.zeros(int(0.07 * SAMPLE_RATE))
    sound = np.concatenate([_one_quack(0.20, 240), gap, _one_quack(0.26, 225)])
    return 0.6 * sound / np.abs(sound).max()


def save(path: Path) -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes((quack() * 32767).astype("<i2").tobytes())


@cache
def _file() -> Path:
    path = Path(tempfile.mkdtemp(prefix="duck-finder-")) / "quack.wav"
    save(path)
    return path


def play() -> None:
    """Quack without waiting for the sound to finish. Stays silent if there is no audio player."""
    if sys.platform == "win32":
        import winsound

        winsound.PlaySound(str(_file()), winsound.SND_FILENAME | winsound.SND_ASYNC)
        return
    for player in ("afplay", "paplay", "aplay"):  # macOS, then Linux
        if shutil.which(player):
            subprocess.Popen(
                [player, str(_file())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
            return
