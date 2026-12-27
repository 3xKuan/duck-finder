"""The duck's call: "gua gua", the way ducks sound in Chinese.

The sound is computed here, so there is no audio file to download.
"""

import shutil
import subprocess
import sys
import tempfile
import wave
from functools import cache
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44100
# Resonances of the mouth: (Hz at "oo", Hz at "ah", width in Hz, strength).
# Sliding from "oo" to "ah" after a short "g" is what makes it sound like "gua".
RESONANCES = [(400, 950, 170, 1.0), (800, 1500, 220, 0.8), (2600, 2900, 400, 0.3)]
GLIDE_SECONDS = 0.09


def _one_call(seconds: float, pitch: float) -> np.ndarray:
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    progress = t / seconds
    # The pitch rises a little, then falls. A fast wobble makes it raspy.
    frequency = pitch * (1 + 0.18 * np.sin(np.pi * np.minimum(1, progress * 1.6)) - 0.22 * progress)
    frequency *= 1 + 0.025 * np.sin(2 * np.pi * 65 * t)
    phase = 2 * np.pi * np.cumsum(frequency) / SAMPLE_RATE

    x = np.clip((t - 0.02) / GLIDE_SECONDS, 0, 1)
    openness = x * x * (3 - 2 * x)  # 0 is "oo", 1 is "ah"
    voice = np.zeros_like(t)
    for n in range(1, 22):
        strength = 0.03 + sum(
            s * np.exp(-((n * frequency - (closed + (opened - closed) * openness)) / width) ** 2)
            for closed, opened, width, s in RESONANCES
        )
        voice += strength * np.sin(n * phase)
    voice *= (0.45 + 0.55 * openness) * (1 - 0.25 * (1 + np.sin(2 * np.pi * 65 * t)) / 2)
    voice *= np.minimum(1, t / 0.01) * np.minimum(1, (seconds - t) / 0.1)

    # The "g": a very short burst of noise before the voice opens up
    noise = np.random.default_rng(0).standard_normal(len(t))
    burst = np.convolve(noise, np.ones(12) / 12, mode="same") * np.exp(-t / 0.006)
    return voice / np.abs(voice).max() + 0.8 * burst


def quack() -> np.ndarray:
    """Two calls, "gua gua", as samples from -1 to 1."""
    gap = np.zeros(int(0.09 * SAMPLE_RATE))
    sound = np.concatenate([_one_call(0.27, 270), gap, _one_call(0.36, 255)])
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
    """Call out without waiting for the sound to finish. Stays silent if there is no audio player."""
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
