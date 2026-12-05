"""Release checks of a demo bundle: valid, silent, small, public (no path, no speech track)."""

import json
from pathlib import Path

from analysis.bundle_validate import validate_bundle
from analysis.video import probe as probe_video

FORBIDDEN_TEXT = ("/home", "source_data")
FORBIDDEN_TRACKS = ("speech",)


def _check_index(index, cfg, problems):
    if index.get("kind") != "demo":
        problems.append(f"index.json: kind is {index.get('kind')!r}, want 'demo'")
    if index.get("time_scale") != cfg["time_scale"]:
        problems.append(f"index.json: time_scale {index.get('time_scale')!r} != "
                        f"{cfg['time_scale']}")


def _check_video(root, segment, cfg, probe, problems):
    facts = probe(root / segment["video"])
    want_s = cfg["clip_s"] / cfg["time_scale"]
    video = cfg["video"]
    if facts["has_audio"]:
        problems.append(f"{segment['id']}: video has an audio stream")
    if (facts["width"], facts["height"]) != (video["width"], video["height"]):
        problems.append(f"{segment['id']}: video is {facts['width']}x{facts['height']}, "
                        f"want {video['width']}x{video['height']}")
    if abs(facts["video_duration_s"] - want_s) > 1 / facts["fps"] + 1e-6:
        problems.append(f"{segment['id']}: video lasts {facts['video_duration_s']:.3f} s, "
                        f"want {want_s:.3f} s")


def _check_json_file(path, cfg, problems):
    text = path.read_text()
    for needle in FORBIDDEN_TEXT:
        if needle in text:
            problems.append(f"{path}: contains {needle!r} (a demo is public)")
    content = json.loads(text)
    tracks = content.get("tracks", []) if isinstance(content, dict) else []
    for track in tracks:
        if track["id"] in FORBIDDEN_TRACKS or track["id"] not in cfg["event_tracks"]:
            problems.append(f"{path}: track {track['id']!r} is not in demo.event_tracks")


def _check_sizes(root, cfg, problems):
    files = [p for p in root.rglob("*") if p.is_file()]
    for path in files:
        if path.stat().st_size > cfg["max_file_bytes"]:
            problems.append(f"{path}: {path.stat().st_size} bytes > max_file_bytes "
                            f"{cfg['max_file_bytes']}")
    total = sum(p.stat().st_size for p in files)
    if total > cfg["max_total_bytes"]:
        problems.append(f"{root}: {total} bytes in total > max_total_bytes "
                        f"{cfg['max_total_bytes']}")


def check_demo(demo_dir, cfg, probe=probe_video) -> list:
    """Problems of the demo bundle at `demo_dir` (empty when it can be released).

    `cfg` is the `demo:` block of invoke.yaml (time_scale, clip_s, video, event_tracks,
    max_file_bytes, max_total_bytes); `validate_bundle` problems come first.
    """
    root = Path(demo_dir)
    problems = validate_bundle(root)
    if not (root / "index.json").is_file():
        return problems
    index = json.loads((root / "index.json").read_text())
    _check_index(index, cfg, problems)
    for segment in index.get("segments", []):
        if (root / segment["video"]).is_file():
            _check_video(root, segment, cfg, probe, problems)
    for path in sorted(root.rglob("*.json")):
        _check_json_file(path, cfg, problems)
    _check_sizes(root, cfg, problems)
    return problems
