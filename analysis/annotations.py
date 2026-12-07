"""Annotation tracks (events.json) and the DeepGaze MR model gaze of one segment.

Inputs live under `annotation_results/<track>/<season>/` (see sources.annotation_path).
Outputs follow output_data/CONTENT.md: `events.json` and `gaze_model.{bin,json}`.
"""

import json

import pandas as pd

from analysis.bundle_format import write_json, write_signal_block
from analysis.bundle_paths import atomic_output
from analysis.sources import annotation_path

TRACK_LABELS = {"scenes": "Scenes", "shots": "Shot cuts", "speech": "Speech"}
TRACK_KINDS = {"scenes": "interval", "shots": "point", "speech": "interval"}
SOURCE_FOLDERS = {"scenes": "manual_segmentation", "shots": "TSVpyscene", "speech": "Speech2Text"}
LOCATIONS = {
    "loc_apt1_Mon_Rach": "apartment (Monica & Rachel)",
    "loc_apt2_Chan_Joey": "apartment (Chandler & Joey)",
    "loc_apt3_Ross": "apartment (Ross)",
    "loc_apt4_Phoeb_Rach": "apartment (Phoebe & Rachel)",
    "loc_coffeeshop": "coffee shop",
    "loc_outside": "outside",
    "loc_other": "other",
}
GAZE_MODEL = "DeepGaze MR"
MAX_ROW_MISMATCH = 1


def _scene_events(path) -> list:
    """One interval per `scene` (min onset, max offset), labelled with its location."""
    table = pd.read_csv(path, sep="\t")
    events = []
    for scene, rows in table.groupby("scene", sort=True):
        label = f"Scene {scene}"
        place = next((name for col, name in LOCATIONS.items()
                      if col in rows and rows[col].astype(bool).any()), None)
        onset, offset = float(rows["onset"].min()), float(rows["offset"].max())
        events.append({"onset_s": onset, "duration_s": offset - onset,
                       "label": f"{label} · {place}" if place else label})
    return events


def _shot_events(path) -> list:
    """One point per cut; the first shot, at 0, is not a cut."""
    onsets = pd.read_csv(path, sep="\t")["onset"].astype(float)
    return [{"onset_s": onset, "duration_s": 0.0, "label": "cut"} for onset in onsets if onset > 0]


def _speech_events(path) -> list:
    """One interval per sentence, with its words' timings (`words`, since format `0.6.0`)."""
    sentences = json.loads(path.read_text())["sentences"]
    return [{"onset_s": float(s["start"]), "duration_s": float(s["end"]) - float(s["start"]),
             "label": s["text"].strip(),
             "words": [{"onset_s": float(w["start"]),
                        "duration_s": float(w["end"]) - float(w["start"]),
                        "text": w["word"].strip()} for w in s.get("words", [])]}
            for s in sentences]


def _clamp_word(word, lo, hi) -> dict:
    """The word moved inside [lo, hi]: kept even when outside, so the sentence stays whole."""
    onset = min(max(word["onset_s"], lo), hi)
    end = min(max(word["onset_s"] + word["duration_s"], onset), hi)
    return {**word, "onset_s": onset, "duration_s": end - onset}


_READERS = {"scenes": _scene_events, "shots": _shot_events, "speech": _speech_events}


def clip_events(events, duration_s) -> list:
    """Sort by onset, drop events starting at or after the end, truncate durations to fit.

    Each of an event's `words` is clamped to `[0, duration_s]`; none is dropped.
    """
    kept = [e for e in sorted(events, key=lambda e: e["onset_s"])
            if 0 <= e["onset_s"] < duration_s]
    out = []
    for e in kept:
        e = {**e, "duration_s": max(0.0, min(e["duration_s"], duration_s - e["onset_s"]))}
        if "words" in e:
            e["words"] = [_clamp_word(w, 0.0, duration_s) for w in e["words"]]
        out.append(e)
    return out


def build_events(annotations_root, segment, duration_s,
                 tracks=("scenes", "shots", "speech")) -> tuple:
    """events.json content for one segment -> (events dict, list of skipped track names).

    A track whose source file is absent is skipped, not an error.
    """
    built, skipped = [], []
    for track in tracks:
        path = annotation_path(annotations_root, SOURCE_FOLDERS[track], segment)
        if path is None:
            skipped.append(track)
            continue
        built.append({"id": track, "label": TRACK_LABELS[track], "kind": TRACK_KINDS[track],
                      "events": clip_events(_READERS[track](path), duration_s)})
    return {"duration_s": duration_s, "tracks": built}, skipped


def write_events(stim_dir, events):
    """Write stim/<segment>/events.json."""
    write_json(stim_dir / "events.json", events)


def build_gaze_model(tsv_path, stim_dir, fps, width, height, n_frames) -> dict:
    """maxpeak_coord.tsv (h, w, p per frame, source pixels) -> gaze_model.bin and .json.

    `width` and `height` are the source frame size the pixels refer to. Returns the descriptor
    written to gaze_model.json.
    """
    table = pd.read_csv(tsv_path, sep="\t")
    if abs(len(table) - n_frames) > MAX_ROW_MISMATCH:
        raise ValueError(f"{tsv_path}: {len(table)} rows but the video has {n_frames} frames")
    channels = [
        {"name": "x", "unit": "frame_fraction", "values": table["w"] / width,
         "scale": 1e-4, "offset": 0.0},
        {"name": "y", "unit": "frame_fraction", "values": table["h"] / height,
         "scale": 1e-4, "offset": 0.0},
        {"name": "n_peaks", "unit": "count", "values": table["p"], "scale": 1.0, "offset": 0.0},
    ]
    with atomic_output(stim_dir / "gaze_model.bin") as tmp:
        descriptor = write_signal_block(tmp, channels, 0.0, fps, name="gaze_model.bin")
    descriptor.update(kind="model", model=GAZE_MODEL, label=f"{GAZE_MODEL} (model prediction)")
    write_json(stim_dir / "gaze_model.json", descriptor)
    return descriptor
