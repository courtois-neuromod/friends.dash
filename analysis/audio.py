"""Loudness envelope of a bundle video's soundtrack: stim/<segment>/audio_envelope.{json,bin}.

One channel, `rms`: the soundtrack mixed to mono, RMS over consecutive windows of
1 / rate_hz seconds from bundle time 0. A 50 Hz broadband envelope carries no intelligible
speech, so it can be published with the silent demo.
"""

import subprocess

import numpy as np

from analysis.bundle_format import write_json, write_signal_block
from analysis.bundle_paths import atomic_output
from analysis.video import probe

AUDIO_HZ = 8000
CHANNEL = {"name": "rms", "unit": "a.u."}


def read_mono(mp4, audio_hz=AUDIO_HZ) -> np.ndarray:
    """The soundtrack of `mp4` as mono float samples in [-1, 1] at `audio_hz` (via ffmpeg)."""
    command = ["ffmpeg", "-v", "error", "-i", str(mp4), "-vn", "-ac", "1", "-ar", str(audio_hz),
               "-f", "s16le", "-"]
    raw = subprocess.run(command, check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0


def envelope(samples, audio_hz, rate_hz) -> np.ndarray:
    """RMS of `samples` over consecutive windows of audio_hz / rate_hz samples.

    A trailing partial window is dropped.
    """
    samples = np.asarray(samples, dtype=np.float64)
    edges = np.rint(np.arange(int(len(samples) * rate_hz // audio_hz) + 1)
                    * audio_hz / rate_hz).astype(int)
    if len(edges) < 2:
        return np.zeros(0)
    power = np.add.reduceat(samples ** 2, edges[:-1])
    power = power[: len(edges) - 1] / np.diff(edges)
    return np.sqrt(power)


def build_audio_envelope(mp4, stim_dir, rate_hz=50) -> bool:
    """Write audio_envelope.bin and .json next to `mp4`; False when it has no audio."""
    if not probe(mp4)["has_audio"]:
        return False
    values = envelope(read_mono(mp4), AUDIO_HZ, rate_hz)
    channels = [{**CHANNEL, "values": values}]
    with atomic_output(stim_dir / "audio_envelope.bin") as tmp:
        descriptor = write_signal_block(tmp, channels, 0.0, rate_hz, name="audio_envelope.bin")
    write_json(stim_dir / "audio_envelope.json", descriptor)
    return True
