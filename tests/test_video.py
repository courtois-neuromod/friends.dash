import shutil
import subprocess

import pytest

from analysis.video import clip_command, encode_clip, encode_command, encode_video, probe

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")


def test_command_gop_follows_fps_and_no_trim():
    command = encode_command("a.mkv", "b.tmp", 29.97)
    assert command[command.index("-g") + 1] == "30"
    assert command[command.index("-keyint_min") + 1] == "30"
    assert "-t" not in command and "-ss" not in command
    assert command[-3:] == ["-f", "mp4", "b.tmp"]


def test_command_smoke_adds_duration_and_gop_scales():
    command = encode_command("a.mkv", "b.tmp", 25, gop_s=2, smoke_seconds=60)
    assert command[command.index("-t") + 1] == "60"
    assert command[command.index("-g") + 1] == "50"
    assert "-map" in command and "0:a:0?" in command


@pytest.fixture
def sar_clip(tmp_path):
    """2 s, 720x480, SAR 8:9, 25 fps clip with audio."""
    clip = tmp_path / "src.mkv"
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc=duration=2:size=720x480:rate=25", "-f", "lavfi", "-i",
         "sine=duration=2", "-vf", "setsar=8/9", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-c:a", "aac", str(clip)], check=True)
    return clip


@needs_ffmpeg
def test_encode_gives_square_pixels_and_time_zero(sar_clip, tmp_path):
    assert probe(sar_clip)["sample_aspect_ratio"] == "8:9"
    out = tmp_path / "video.mp4"
    encode_video(sar_clip, out, {"preset": "ultrafast"})
    facts = probe(out)
    assert (facts["width"], facts["height"]) == (640, 480)
    assert facts["sample_aspect_ratio"] == "1:1"
    assert abs(facts["start_s"]) < 1e-3
    assert abs(facts["video_duration_s"] - probe(sar_clip)["duration_s"]) <= 1 / 25 + 1e-6
    assert facts["has_audio"] and facts["fps"] == 25
    assert not (tmp_path / "video.mp4.tmp").exists()


@needs_ffmpeg
def test_failed_encode_leaves_nothing(tmp_path):
    bad = tmp_path / "bad.mkv"
    bad.write_bytes(b"not a video")
    with pytest.raises(Exception):
        encode_video(bad, tmp_path / "video.mp4", {})
    assert list(tmp_path.glob("video.mp4*")) == []


CLIP_SETTINGS = {"width": 96, "height": 72, "blur_sigma": 2, "fps": 10, "crf": 35,
                 "preset": "ultrafast"}


def test_clip_command_seeks_before_the_input_and_drops_the_audio():
    command = clip_command("in.mp4", "out.tmp", 120.5, 60, 4, {**CLIP_SETTINGS, "fps": 30})
    assert command.index("-ss") < command.index("-t") < command.index("-i")
    assert command[command.index("-ss") + 1] == "120.5" and command[command.index("-t") + 1] == "60"
    assert "-an" in command and "-c:a" not in command
    assert command[command.index("-vf") + 1] == (
        "setpts=PTS/4,fps=30,scale=96:72,setsar=1,gblur=sigma=2")
    assert command[command.index("-g") + 1] == "30"
    assert command[command.index("-crf") + 1] == "35"
    assert "yuv420p" in command and "+faststart" in command
    assert command[-3:] == ["-f", "mp4", "out.tmp"]


@needs_ffmpeg
def test_encode_clip_is_silent_compressed_and_sized(sar_clip, tmp_path):
    out = tmp_path / "clip.mp4"
    encode_clip(sar_clip, out, 0.5, 1.5, 3, CLIP_SETTINGS)
    facts = probe(out)
    assert not facts["has_audio"] and (facts["width"], facts["height"]) == (96, 72)
    assert abs(facts["start_s"]) < 1e-3
    assert abs(facts["video_duration_s"] - 0.5) <= 1 / 10 + 1e-6
    assert not (tmp_path / "clip.mp4.tmp").exists()


@needs_ffmpeg
def test_encode_clip_raises_and_leaves_nothing_when_the_duration_is_wrong(sar_clip, tmp_path):
    # the source lasts 2 s, so a 4 s clip cannot be produced
    with pytest.raises(RuntimeError, match="expected"):
        encode_clip(sar_clip, tmp_path / "clip.mp4", 0, 4, 1, CLIP_SETTINGS)
    assert list(tmp_path.glob("clip.mp4*")) == []
