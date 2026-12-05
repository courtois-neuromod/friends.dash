"""Loudness envelope: the RMS windows by hand, then a block built from a real clip."""

import json
import shutil
import subprocess

import numpy as np
import pytest

from analysis.audio import build_audio_envelope, envelope
from analysis.bundle_format import read_signal_block

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")


def test_envelope_of_silence_tone_silence():
    audio_hz, rate_hz = 1000, 10  # windows of 100 samples
    tone = np.sin(2 * np.pi * 50 * np.arange(1000) / audio_hz)
    samples = np.concatenate([np.zeros(1000), tone, np.zeros(1000)])
    out = envelope(samples, audio_hz, rate_hz)
    assert len(out) == 30
    np.testing.assert_allclose(out[:10], 0)
    np.testing.assert_allclose(out[10:20], 1 / np.sqrt(2), atol=1e-6)
    np.testing.assert_allclose(out[20:], 0)


def test_envelope_drops_the_trailing_partial_window():
    assert len(envelope(np.ones(250), 100, 1)) == 2
    assert len(envelope(np.ones(50), 100, 1)) == 0


@needs_ffmpeg
def test_build_audio_envelope_from_a_clip(tmp_path):
    mp4 = tmp_path / "video.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=size=64x48:rate=10",
         "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=8000", "-t", "2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(mp4)], check=True)
    assert build_audio_envelope(mp4, tmp_path, rate_hz=50)
    block = json.loads((tmp_path / "audio_envelope.json").read_text())
    assert (block["rate_hz"], block["start_s"], block["channels"][0]["name"]) == (50.0, 0.0, "rms")
    rms = read_signal_block(tmp_path / "audio_envelope.bin", block)["rms"]
    assert 95 <= len(rms) <= 105  # AAC padding can lengthen the audio
    assert np.median(rms) > 0.05


@needs_ffmpeg
def test_no_envelope_for_a_silent_clip(tmp_path):
    mp4 = tmp_path / "video.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=size=64x48:rate=10",
         "-t", "1", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(mp4)], check=True)
    assert not build_audio_envelope(mp4, tmp_path)
    assert not (tmp_path / "audio_envelope.json").exists()
