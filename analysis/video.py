"""Probe and encode the segment videos (`stim/<segment>/video.mp4`).

The mp4 is H.264/yuv420p, constant frame rate, square pixels, `+faststart`, with the whole
source (no trimming) so that bundle time 0 is source time 0.
"""

import json
import subprocess
from fractions import Fraction
from pathlib import Path

from analysis.bundle_paths import atomic_output

START_TOLERANCE_S = 1e-3


def _fps(rate: str) -> float:
    """'9500/317' -> 29.97...; '0/0' -> 0.0."""
    try:
        return float(Fraction(rate))
    except (ZeroDivisionError, ValueError):
        return 0.0


def probe(path) -> dict:
    """Facts of a video file via ffprobe.

    Returns duration_s and start_s (container), video_duration_s (video stream only: the
    container is longer when AAC padding lengthens the audio), coded width and height,
    sample_aspect_ratio ("1:1" when absent), fps, n_frames (nb_frames, else
    round(duration * fps)) and has_audio.
    """
    command = ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json",
               str(path)]
    info = json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    duration = float(info["format"]["duration"])
    fps = _fps(video.get("avg_frame_rate", "0/0"))
    n_frames = int(video["nb_frames"]) if video.get("nb_frames") else round(duration * fps)
    return {
        "duration_s": duration,
        "video_duration_s": float(video.get("duration") or duration),
        "start_s": float(info["format"].get("start_time", 0.0)),
        "width": int(video["width"]),
        "height": int(video["height"]),
        "sample_aspect_ratio": video.get("sample_aspect_ratio", "1:1"),
        "fps": fps,
        "n_frames": n_frames,
        "has_audio": any(s["codec_type"] == "audio" for s in info["streams"]),
    }


def encode_command(src, dst, fps, height=480, crf=26, preset="medium", gop_s=1,
                   audio_bitrate="96k", smoke_seconds=None) -> list:
    """The ffmpeg command re-encoding `src` to a web mp4 of `height` lines, square pixels.

    The width is the display width (`oh * dar`, even), so a 720x480 SAR 8:9 source gives
    640x480. `-vsync cfr` keeps a constant frame rate (`-fps_mode` needs ffmpeg >= 5.1);
    there is no -ss, so time 0 stays the first source frame. `-t` is added only for a smoke
    run. `-f mp4` because `dst` is normally a `.tmp` name.
    """
    gop = str(round(fps * gop_s))
    command = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
               "-map", "0:v:0", "-map", "0:a:0?",
               "-vf", f"scale=trunc(oh*dar/2)*2:{height},setsar=1",
               "-vsync", "cfr", "-c:v", "libx264", "-preset", preset, "-crf", str(crf),
               "-pix_fmt", "yuv420p", "-g", gop, "-keyint_min", gop,
               "-c:a", "aac", "-b:a", audio_bitrate, "-ac", "2", "-movflags", "+faststart"]
    if smoke_seconds is not None:
        command += ["-t", str(smoke_seconds)]
    return command + ["-f", "mp4", str(dst)]


def _check_output(src_facts, out_facts, smoke):
    if abs(out_facts["start_s"]) > START_TOLERANCE_S:
        raise RuntimeError(f"encoded video starts at {out_facts['start_s']} s, not 0")
    if not smoke:
        gap = abs(out_facts["video_duration_s"] - src_facts["video_duration_s"])
        if gap > 1 / src_facts["fps"] + 1e-6:
            raise RuntimeError(f"encoded duration differs from the source by {gap:.3f} s")


def encode_video(src, dst, settings, smoke_seconds=None):
    """Encode `src` into `dst` atomically and verify start time and duration.

    `settings` holds encode_command options (height, crf, preset, gop_s, audio_bitrate).
    Raises RuntimeError (and leaves no `dst`) when the checks fail.
    """
    src_facts = probe(src)
    with atomic_output(Path(dst)) as tmp:
        command = encode_command(src, tmp, src_facts["fps"], smoke_seconds=smoke_seconds,
                                 **settings)
        subprocess.run(command, check=True)
        _check_output(src_facts, probe(tmp), smoke_seconds is not None)


def clip_command(src, dst, start_s, duration_s, time_scale, settings) -> list:
    """The ffmpeg command cutting `duration_s` of `src` from `start_s` into a demo clip.

    `-ss` and `-t` come before `-i` (input seeking, so the clip starts on the requested
    frame). The picture is sped up by `time_scale`, put on a constant `fps`, scaled to
    `width` x `height` and blurred; the audio is dropped (`-an`). `settings` holds width,
    height, blur_sigma, fps, crf and preset.
    """
    fps = settings["fps"]
    filters = (f"setpts=PTS/{time_scale},fps={fps},scale={settings['width']}:{settings['height']},"
               f"setsar=1,gblur=sigma={settings['blur_sigma']}")
    return ["ffmpeg", "-y", "-loglevel", "error", "-ss", str(start_s), "-t", str(duration_s),
            "-i", str(src), "-an", "-map", "0:v:0", "-vf", filters,
            "-c:v", "libx264", "-preset", str(settings["preset"]), "-crf", str(settings["crf"]),
            "-pix_fmt", "yuv420p", "-g", str(round(fps)), "-movflags", "+faststart",
            "-f", "mp4", str(dst)]


def _check_clip(facts, expected_s, settings):
    """Raise RuntimeError unless the clip is silent, starts at 0 and has the right size."""
    if facts["has_audio"]:
        raise RuntimeError("the demo clip has an audio stream")
    if abs(facts["start_s"]) > START_TOLERANCE_S:
        raise RuntimeError(f"the demo clip starts at {facts['start_s']} s, not 0")
    if abs(facts["video_duration_s"] - expected_s) > 1 / settings["fps"] + 1e-6:
        raise RuntimeError(f"the demo clip lasts {facts['video_duration_s']:.3f} s, "
                           f"expected {expected_s:.3f} s")
    if (facts["width"], facts["height"]) != (settings["width"], settings["height"]):
        raise RuntimeError(f"the demo clip is {facts['width']}x{facts['height']}, "
                           f"expected {settings['width']}x{settings['height']}")


def encode_clip(src_mp4, dst, start_s, duration_s, time_scale, settings):
    """Encode a blurred, silent, time-compressed clip of `src_mp4` into `dst` atomically.

    Raises RuntimeError (and leaves no `dst`) when the encoded file fails `_check_clip`.
    """
    with atomic_output(Path(dst)) as tmp:
        subprocess.run(clip_command(src_mp4, tmp, start_s, duration_s, time_scale, settings),
                       check=True)
        _check_clip(probe(tmp), duration_s / time_scale, settings)
