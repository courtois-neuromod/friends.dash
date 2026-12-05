"""Build `index.json` by scanning a bundle on disk (spec: output_data/CONTENT.md)."""

import json
import re
from pathlib import Path

from analysis.bundle_format import FORMAT_VERSION, write_json
from analysis.bundle_validate import LANE_FILES, LANES, validate_bundle
from analysis.video import probe as probe_video

SEGMENT_ID = re.compile(r"^(?P<season>s\d+)e(?P<episode>\d+)(?P<part>[a-z]*)$")


def segment_label(segment_id: str) -> str:
    """'s01e02a' -> 'Episode 2, part a' (the id itself when it does not parse)."""
    match = SEGMENT_ID.match(segment_id)
    if not match:
        return segment_id
    part = f", part {match['part']}" if match["part"] else ""
    return f"Episode {int(match['episode'])}{part}"


def season_of(segment_id: str) -> str:
    match = SEGMENT_ID.match(segment_id)
    return match["season"] if match else "unknown"


def _segment_entry(directory: Path, probe, source_start_s: float = 0.0) -> dict:
    facts = probe(directory / "video.mp4")
    segment = directory.name
    entry = {
        "id": segment, "season": season_of(segment), "label": segment_label(segment),
        "video": f"stim/{segment}/video.mp4", "events": f"stim/{segment}/events.json",
        "duration_s": facts["duration_s"], "width": facts["width"], "height": facts["height"],
        "fps": facts["fps"], "has_audio": facts["has_audio"],
        "source_start_s": float(source_start_s),
    }
    if (directory / "gaze_model.json").is_file():
        entry["gaze_model"] = f"stim/{segment}/gaze_model.json"
    if (directory / "audio_envelope.json").is_file():
        entry["audio_envelope"] = f"stim/{segment}/audio_envelope.json"
    return entry


def _segments(bundle: Path, probe, source_starts: dict) -> list:
    directories = sorted((bundle / "stim").glob("*")) if (bundle / "stim").is_dir() else []
    return [_segment_entry(d, probe, source_starts.get(d.name, 0.0)) for d in directories
            if (d / "video.mp4").is_file() and (d / "events.json").is_file()]


def _seasons(segments: list) -> list:
    seasons = {}
    for segment in segments:
        seasons.setdefault(segment["season"], []).append(segment["id"])
    return [{"id": s, "label": f"Season {int(s[1:])}" if s[1:].isdigit() else s,
             "segments": ids} for s, ids in sorted(seasons.items())]


def _run_entry(bundle: Path, meta_path: Path) -> dict:
    meta = json.loads(meta_path.read_text())
    directory = meta_path.parent
    return {
        "subject": directory.parent.name, "segment": meta["segment"], "run": directory.name,
        "session": meta["session"], "path": f"{directory.parent.name}/{directory.name}",
        "lanes": {lane: lane in meta and (directory / LANE_FILES[lane]).is_file()
                  for lane in LANES},
    }


def _runs(bundle: Path, segment_ids: set) -> list:
    runs = [_run_entry(bundle, path) for path in sorted(bundle.glob("sub-*/*/meta.json"))]
    return [run for run in runs if run["segment"] in segment_ids]


def _atlas_of(bundle: Path, subject: str) -> str:
    """The subject's own atlas directory, else the only shared one."""
    own = bundle / "atlas" / subject
    if own.is_dir():
        return f"atlas/{subject}"
    atlases = sorted(p.name for p in (bundle / "atlas").glob("*") if p.is_dir())
    return f"atlas/{atlases[0] if len(atlases) == 1 else subject}"


def build_index(bundle_dir, kind="full", probe=probe_video, time_scale=1,
                source_starts=None) -> dict:
    """The index.json content of the bundle at `bundle_dir`; `probe(path)` reads a video.

    `source_starts` maps a segment id to its `source_start_s` (default 0.0).
    """
    bundle = Path(bundle_dir)
    segments = _segments(bundle, probe, source_starts or {})
    runs = _runs(bundle, {s["id"] for s in segments})
    subjects = sorted({run["subject"] for run in runs})
    return {
        "format_version": FORMAT_VERSION, "kind": kind, "time_scale": time_scale,
        "seasons": _seasons(segments), "segments": segments, "runs": runs,
        "subjects": [{"id": s, "atlas": _atlas_of(bundle, s)} for s in subjects],
    }


def write_index(bundle_dir, kind="full", probe=probe_video, time_scale=1,
                source_starts=None) -> list:
    """Write index.json, then return the problems of validate_bundle (empty when valid)."""
    index = build_index(bundle_dir, kind, probe, time_scale, source_starts)
    write_json(Path(bundle_dir) / "index.json", index)
    return validate_bundle(bundle_dir)
