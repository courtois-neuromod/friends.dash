"""Pure helpers of the demo bundle: map a window of the full bundle onto the demo clock.

A clip is `duration_s` real seconds of a full-bundle run starting at `start_s` (bundle seconds
of the full bundle, so `video.currentTime`), played `time_scale` times faster. A time `t` of
the full bundle becomes `(t - start_s) / time_scale` in the demo (spec: output_data/CONTENT.md,
"Time-compressed bundles"). Nothing here touches the disk.
"""

import math
from dataclasses import dataclass

import numpy as np

EPS = 1e-9  # absorbs float noise when a boundary falls exactly on a sample or frame


@dataclass(frozen=True)
class Clip:
    start_s: float
    duration_s: float
    time_scale: float

    @property
    def end_s(self):
        return self.start_s + self.duration_s

    @property
    def video_s(self):
        """Duration of the clip once compressed."""
        return self.duration_s / self.time_scale


def clip_time(t, clip) -> float:
    """Full-bundle time `t` -> demo time."""
    return (t - clip.start_s) / clip.time_scale


def frame_window(descriptor, clip) -> tuple:
    """(first, stop) of the brain frames intersecting the clip.

    Frame `i` covers [start_s + i dt, start_s + (i + 1) dt), so the first frame may begin
    before the clip. Clamped to the lane; `stop == first` means no frame intersects.
    """
    start, dt, n = descriptor["start_s"], descriptor["dt_s"], descriptor["n_frames"]
    first = math.floor((clip.start_s - start) / dt + EPS)
    stop = math.ceil((clip.end_s - start) / dt - EPS)
    first = min(max(first, 0), n)
    return first, max(first, min(stop, n))


def sample_window(descriptor, clip) -> tuple:
    """(first, stop) of the samples with `start_s <= t < end_s`, clamped to the lane."""
    start, rate, n = descriptor["start_s"], descriptor["rate_hz"], descriptor["n_samples"]
    first = math.ceil((clip.start_s - start) * rate - EPS)
    stop = math.ceil((clip.end_s - start) * rate - EPS)
    first = min(max(first, 0), n)
    return first, max(first, min(stop, n))


def clip_event_lists(events, lo_s, hi_s, clip) -> dict:
    """Physio onset lists: keep the onsets in [lo_s, hi_s] (full-bundle seconds), map them."""
    return {name: [clip_time(t, clip) for t in onsets if lo_s - EPS <= t <= hi_s + EPS]
            for name, onsets in events.items()}


def _clip_interval(event, clip):
    """The event trimmed to the clip and mapped, or None when it does not overlap it."""
    onset, length = event["onset_s"], event["duration_s"]
    if length <= 0:  # a point
        keep = clip.start_s <= onset < clip.end_s
        new_onset, new_length = onset, 0.0
    else:
        new_onset, end = max(onset, clip.start_s), min(onset + length, clip.end_s)
        keep, new_length = end > new_onset, end - new_onset
    if not keep:
        return None
    out = {**event, "onset_s": clip_time(new_onset, clip),
           "duration_s": new_length / clip.time_scale}
    if "words" in event:
        out["words"] = [_clip_word(w, clip) for w in event["words"]]
    return out


def _clip_word(word, clip):
    """A word clamped to the clip and mapped: one said before the clip has duration 0 at its
    start (already said), one said after it sits at its end (never filled)."""
    onset = min(max(word["onset_s"], clip.start_s), clip.end_s)
    end = min(max(word["onset_s"] + word["duration_s"], onset), clip.end_s)
    return {**word, "onset_s": clip_time(onset, clip),
            "duration_s": (end - onset) / clip.time_scale}


def clip_tracks(events_json, tracks, clip) -> dict:
    """events.json content of the clip: only `tracks`, trimmed to the clip and mapped."""
    kept = []
    for track in events_json["tracks"]:
        if track["id"] not in tracks:
            continue
        mapped = [_clip_interval(e, clip) for e in track["events"]]
        kept.append({**track, "events": [e for e in mapped if e is not None]})
    return {"duration_s": clip.video_s, "tracks": kept}


def resample_gaze_model(values, source_start_s, source_rate_hz, clip, fps_out, n_out) -> dict:
    """One sample per output video frame: frame `j` takes the source sample nearest to
    `clip.start_s + j * time_scale / fps_out`, NaN when that time is outside the source lane.

    `values` maps channel name to the source samples; returns the same keys.
    """
    times = clip.start_s + np.arange(n_out) * clip.time_scale / fps_out
    index = np.rint((times - source_start_s) * source_rate_hz).astype(int)
    out = {}
    for name, samples in values.items():
        samples = np.asarray(samples, dtype=np.float64)
        inside = (index >= 0) & (index < len(samples))
        out[name] = np.where(inside, samples[np.clip(index, 0, len(samples) - 1)], np.nan)
    return out


def propose_start(events_json, after_s, clip_s) -> float:
    """First `scenes` onset at or after `after_s` that leaves a whole clip before the end.

    Without such an onset (or without a `scenes` track), `after_s` clamped so the clip fits,
    and 0 when the stimulus is shorter than the clip.
    """
    last = events_json["duration_s"] - clip_s
    scenes = next((t for t in events_json["tracks"] if t["id"] == "scenes"), None)
    onsets = sorted(e["onset_s"] for e in scenes["events"]) if scenes else []
    return next((o for o in onsets if o >= after_s and o <= last), max(0.0, min(after_s, last)))


def public_source(meta, clip) -> dict:
    """The `source` of a demo run: dataset commits of the full run plus the clip window.

    Every file path of the full `meta.source` is dropped.
    """
    source = {}
    for lane, entry in (meta.get("source") or {}).items():
        kept = ({key: entry[key] for key in ("commit", "commits") if key in entry}
                if isinstance(entry, dict) else {})
        if kept:
            source[lane] = kept
    source["demo"] = {"source_start_s": clip.start_s, "duration_s": clip.duration_s,
                      "time_scale": clip.time_scale}
    return source
