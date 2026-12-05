"""Build the demo bundle from the FULL bundle (never from the sources).

The demo is a pure function of `output_data/bundle/` and the `demo:` block of invoke.yaml,
and shares the full bundle's clock. Atlas backgrounds are the one exception: they are
rebuilt at a coarser grid from the dseg and the template (`atlas.build_demo_atlas`).
Bundle binaries are only read and written through `analysis/bundle_format.py`.
Pure window arithmetic lives in `analysis/demo_clip.py`.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from analysis.atlas import build_demo_atlas
from analysis.bundle_format import (
    read_signal_block,
    slice_brain,
    slice_signal_block,
    write_json,
    write_signal_block,
)
from analysis.bundle_paths import atlas_dir, atomic_output, run_dir, stim_dir
from analysis.demo_clip import (
    Clip,
    clip_event_lists,
    clip_time,
    clip_tracks,
    frame_window,
    propose_start,
    public_source,
    resample_gaze_model,
    sample_window,
)
from analysis.pipeline import Counts
from analysis.video import encode_clip, probe

# The demo built from the committed fixture bundle (run-smoke and the tests): small and quick.
FIXTURE_DEMO = {
    "clip_s": 4, "time_scale": 2, "propose_after_s": 0, "event_tracks": ["scene", "tick"],
    "video": {"width": 96, "height": 72, "blur_sigma": 2, "fps": 10, "crf": 35,
              "preset": "ultrafast"},
    "bg_voxel_mm": 2.0, "max_file_bytes": 2000000, "max_total_bytes": 6000000,
}


@dataclass
class DemoSettings:
    """What the builders read: the full bundle, the clip list and the demo options."""

    full_bundle: Path
    demo_dir: Path
    subjects: list  # bundle ids, e.g. "sub-03"
    clips: list  # dicts: segment, optionally start_s
    clip_s: float
    time_scale: float
    video: dict
    event_tracks: tuple
    propose_after_s: float = 0.0
    bg_voxel_mm: float = 2.0
    dsegs: dict = field(default_factory=dict)  # subject -> dseg path (or None)
    t1: Path | None = None


@dataclass
class DemoCounts(Counts):
    starts: dict = field(default_factory=dict)  # segment -> start_s used


def settings_from_config(cfg, full_bundle, demo_dir, subjects, clips, dsegs=None, t1=None):
    """DemoSettings from a `demo:` config dict (`subjects` as bundle ids)."""
    return DemoSettings(
        full_bundle=Path(full_bundle), demo_dir=Path(demo_dir), subjects=list(subjects),
        clips=list(clips), clip_s=cfg["clip_s"], time_scale=cfg["time_scale"],
        video=dict(cfg["video"]), event_tracks=tuple(cfg["event_tracks"]),
        propose_after_s=cfg.get("propose_after_s", 0), bg_voxel_mm=cfg.get("bg_voxel_mm", 2.0),
        dsegs=dict(dsegs or {}), t1=t1)


def build_demo_stim(full_bundle, demo_dir, segment, clip, settings):
    """stim/<segment>/{video.mp4, events.json, gaze_model.*, audio_envelope.*} of the demo."""
    source, out = stim_dir(full_bundle, segment), stim_dir(demo_dir, segment)
    out.mkdir(parents=True, exist_ok=True)
    encode_clip(source / "video.mp4", out / "video.mp4", clip.start_s, clip.duration_s,
                clip.time_scale, settings.video)
    events = json.loads((source / "events.json").read_text())
    write_json(out / "events.json", clip_tracks(events, settings.event_tracks, clip))
    if (source / "gaze_model.json").is_file():
        facts = probe(out / "video.mp4")
        _build_gaze_model(source, out, clip, facts["fps"], facts["n_frames"])
    if (source / "audio_envelope.json").is_file():
        block = json.loads((source / "audio_envelope.json").read_text())
        write_json(out / "audio_envelope.json",
                   _slice_signals(source, out, block, clip, "audio_envelope.bin"))


def _build_gaze_model(source, out, clip, fps_out, n_out):
    """gaze_model resampled to one sample per output frame; kind, model, label kept."""
    block = json.loads((source / "gaze_model.json").read_text())
    values = read_signal_block(source / block["file"], block)
    sampled = resample_gaze_model(values, block["start_s"], block["rate_hz"], clip, fps_out,
                                  n_out)
    channels = [{"name": c["name"], "unit": c["unit"], "values": sampled[c["name"]],
                 "scale": c["scale"], "offset": c["offset"]} for c in block["channels"]]
    with atomic_output(out / "gaze_model.bin") as tmp:
        descriptor = write_signal_block(tmp, channels, 0.0, fps_out, name="gaze_model.bin")
    descriptor.update({key: block[key] for key in ("kind", "model", "label")})
    write_json(out / "gaze_model.json", descriptor)


def _slice_brain(source, out, descriptor, clip):
    first, stop = frame_window(descriptor, clip)
    with atomic_output(out / "brain.bin") as tmp:
        new = slice_brain(source / descriptor["file"], descriptor, first, stop, tmp, "brain.bin")
    new["start_s"] = clip_time(descriptor["start_s"] + first * descriptor["dt_s"], clip)
    new["dt_s"] = descriptor["dt_s"] / clip.time_scale
    return new


def _slice_signals(source, out, descriptor, clip, file_name):
    """Slice a physio or gaze block to the clip; relabel start, rate and onset lists."""
    first, stop = sample_window(descriptor, clip)
    with atomic_output(out / file_name) as tmp:
        new = slice_signal_block(source / descriptor["file"], descriptor, first, stop, tmp,
                                 file_name)
    rate = descriptor["rate_hz"]
    lo = descriptor["start_s"] + first / rate
    new["start_s"] = clip_time(lo, clip)
    new["rate_hz"] = rate * clip.time_scale
    if "events" in descriptor:
        new["events"] = clip_event_lists(descriptor["events"], lo, lo + (stop - first) / rate,
                                         clip)
    return new


def build_demo_run(full_bundle, demo_dir, subject, segment, clip):
    """<subject>/<segment>/{brain.bin, physio.bin, gaze.bin, meta.json} of the demo."""
    source, out = run_dir(full_bundle, subject, segment), run_dir(demo_dir, subject, segment)
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((source / "meta.json").read_text())
    demo_meta = {key: meta[key] for key in ("subject", "segment", "run", "session")}
    demo_meta["brain"] = _slice_brain(source, out, meta["brain"], clip)
    for lane in ("physio", "gaze"):
        if lane in meta:
            demo_meta[lane] = _slice_signals(source, out, meta[lane], clip, f"{lane}.bin")
    demo_meta["source"] = public_source(meta, clip)
    write_json(out / "meta.json", demo_meta)


def source_atlas(full_bundle, subject) -> Path:
    """The subject's own atlas directory in the full bundle, else the only shared one."""
    own = atlas_dir(full_bundle, subject)
    shared = sorted(p for p in (Path(full_bundle) / "atlas").glob("*") if p.is_dir())
    return own if own.is_dir() or len(shared) != 1 else shared[0]


def missing_inputs(full_bundle, subject, segment) -> list:
    """The full-bundle inputs a clip needs and that are absent: [(what, path)]."""
    needed = {
        "video": stim_dir(full_bundle, segment) / "video.mp4",
        "events": stim_dir(full_bundle, segment) / "events.json",
        "brain": run_dir(full_bundle, subject, segment) / "brain.bin",
        "run meta": run_dir(full_bundle, subject, segment) / "meta.json",
        "atlas": source_atlas(full_bundle, subject) / "parcels.json",
    }
    return [(what, path) for what, path in needed.items() if not path.is_file()]


def _report_missing(missing, subject, segment):
    selection = f"--subject {subject.removeprefix('sub-')} --episode {segment}"
    for what, path in missing:
        print(f"   {subject} {segment}: skipped: no {what} ({path})")
    print(f"      to build it: uv run invoke fetch {selection}")
    print(f"                   uv run invoke run {selection}")


def _start_of(clip_entry, settings, counts):
    """The clip's start: the configured `start_s`, else proposed from its scenes track."""
    segment = clip_entry["segment"]
    if segment not in counts.starts:
        if "start_s" in clip_entry:
            counts.starts[segment] = float(clip_entry["start_s"])
        else:
            events = json.loads((stim_dir(settings.full_bundle, segment)
                                 / "events.json").read_text())
            counts.starts[segment] = propose_start(events, settings.propose_after_s,
                                                   settings.clip_s)
    return counts.starts[segment]


def _build_one(settings, entry, subject, counts, done):
    """Build one clip for one subject (its atlas and stimulus files once each)."""
    segment = entry["segment"]
    clip = Clip(_start_of(entry, settings, counts), settings.clip_s, settings.time_scale)
    atlas = source_atlas(settings.full_bundle, subject)
    if ("atlas", atlas.name) not in done:
        build_demo_atlas(atlas, Path(settings.demo_dir) / "atlas" / atlas.name,
                         settings.dsegs.get(subject), settings.t1, settings.bg_voxel_mm)
        done.add(("atlas", atlas.name))
    if ("stim", segment) not in done:
        print(f"   {segment}: encoding clip from {clip.start_s:g} s ...")
        build_demo_stim(settings.full_bundle, settings.demo_dir, segment, clip, settings)
        done.add(("stim", segment))
    build_demo_run(settings.full_bundle, settings.demo_dir, subject, segment, clip)
    counts.built += 1


def build_demo(settings) -> DemoCounts:
    """Build every configured clip for every subject; report (and skip) missing inputs."""
    counts, done = DemoCounts(), set()
    for entry in settings.clips:
        for subject in settings.subjects:
            missing = missing_inputs(settings.full_bundle, subject, entry["segment"])
            if missing:
                _report_missing(missing, subject, entry["segment"])
                counts.skipped += 1
            else:
                _build_one(settings, entry, subject, counts, done)
    return counts
