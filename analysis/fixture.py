"""Build the synthetic fixture bundle (tests/fixtures/bundle/) with known ground truth.

Every lane is tied to the burned-in seconds counter of the test video (ffmpeg `testsrc`), so a
player can be checked by eye. Same seed gives byte-identical files, except video.mp4, which
depends on the ffmpeg build: it is committed and only re-encoded with video=True.
"""

import shutil
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image

from analysis.bundle_format import (
    FORMAT_VERSION,
    pack_labels,
    write_brain,
    write_json,
    write_signal_block,
)
from analysis.sprite_layout import sprite_shape, volume_to_sprite
from analysis.surface import parcel_centers, surface_sprite

GRID = (24, 28, 24)
VOXEL_MM = 4.0
BLOCK = 2
N_PARCELS = 300
NETWORKS = ["Alpha", "Beta", "Gamma"]
AFFINE = [[4.0, 0.0, 0.0, -46.0], [0.0, 4.0, 0.0, -54.0], [0.0, 0.0, 4.0, -46.0],
          [0.0, 0.0, 0.0, 1.0]]
ATLAS = "synthetic"
VIDEO = {"duration_s": 20.0, "width": 160, "height": 90, "fps": 10}
SEGMENTS = [
    {"id": "s01e01a", "season": "s01", "session": "ses-001", "n_frames": 15, "dt_s": 1.49},
    {"id": "s02e01a", "season": "s02", "session": "ses-002", "n_frames": 11, "dt_s": 2.0},
]
# subject -> segment -> lanes present
RUNS = {
    "sub-01": {"s01e01a": ("brain", "physio", "gaze"), "s02e01a": ("brain", "physio", "gaze")},
    "sub-02": {"s01e01a": ("brain",), "s02e01a": ("brain", "physio")},
}
SIGNAL_RATE_HZ = 50.0
SQUARE_PARCEL = 0
MISSING_PARCEL = N_PARCELS - 1
WAVE_PERIOD_S = 10.0
SQUARE_FLIP_S = 5.0
GAZE_PERIOD_S = 4.0
GAZE_RADIUS = 0.3
BLINK_S = (10.0, 10.2)
GAZE_MODEL = "DeepGaze MR"
# Surface picture: SURF_GRID blocks of SURF_BLOCK px under a SURF_TOP band; block k holds parcel
# k, so parcels from SURF_GRID[0] * SURF_GRID[1] on are not on the surface (null centre).
SURF_GRID = (6, 10)
SURF_BLOCK = 4
SURF_TOP = 4
GAZE_MODEL_SEGMENTS = ("s01e01a",)


# --------------------------------------------------------------------------- #
# Atlas
# --------------------------------------------------------------------------- #
def _parcel_volume():
    """Voxel volume of parcel column indices (-1 background), plus the bg gradient (uint8)."""
    grid = np.indices(GRID).astype(float)
    centre = (np.array(GRID) - 1) / 2.0
    radii = np.array(GRID) / 2.0
    inside = sum(((grid[i] - centre[i]) / radii[i]) ** 2 for i in range(3)) <= 1.0
    n_blocks = tuple(n // BLOCK for n in GRID)
    ids = np.arange(np.prod(n_blocks)).reshape(n_blocks)
    bx, by, bz = (np.arange(n) // BLOCK for n in GRID)
    block_id = ids[bx[:, None, None], by[None, :, None], bz[None, None, :]]
    occupied = np.unique(block_id[inside])  # scan (C) order of the block grid
    kept = occupied[:N_PARCELS]
    index_of = {block: i for i, block in enumerate(kept)}
    volume = np.full(GRID, -1, dtype=np.int64)
    for block, i in index_of.items():
        volume[block_id == block] = i
    radial = np.sqrt(sum(((grid[i] - centre[i]) / radii[i]) ** 2 for i in range(3)))
    background = np.where(inside, 40 + 200 * (1 - np.clip(radial, 0, 1)), 0).astype(np.uint8)
    return volume, background


def _parcel_table(volume):
    """parcels.json entries, ordered by column index."""
    affine = np.array(AFFINE)
    parcels = []
    for index in range(N_PARCELS):
        centroid_vox = np.argwhere(volume == index).mean(axis=0)
        mni = affine[:3, :3] @ centroid_vox + affine[:3, 3]
        parcels.append({
            "index": index,
            "atlas_label": index + 1 + index // 10,  # not contiguous, like the real dseg
            "name": f"parcel-{index:03d}",
            "network": NETWORKS[index % len(NETWORKS)],
            "centroid_mni": [round(float(v), 1) for v in mni],
        })
    return parcels


def _sprite_descriptor():
    n_rows, n_cols = sprite_shape(GRID[0])
    return {"nb_slice": {"X": GRID[0], "Y": GRID[1], "Z": GRID[2]}, "n_cols": n_cols,
            "n_rows": n_rows, "affine": AFFINE, "layout": "brainsprite"}


def _surface_picture():
    """(parcel index picture, -1 = background; greyscale picture) of the synthetic montage."""
    rows, cols = SURF_GRID
    picture = np.full((SURF_TOP + rows * SURF_BLOCK, cols * SURF_BLOCK), -1, dtype=np.int64)
    blocks = np.arange(rows * cols).reshape(rows, cols)
    picture[SURF_TOP:] = np.kron(blocks, np.ones((SURF_BLOCK, SURF_BLOCK), dtype=np.int64))
    gray = np.where(picture >= 0, 90 + 60 * (np.indices(picture.shape)[1] % 2), 0)
    return picture, gray.astype(np.uint8)


def write_surface(atlas_dir):
    """Write surf_labels.png and surf_bg.png; return the parcels.json `surface` block."""
    picture, gray = _surface_picture()
    Image.fromarray(pack_labels(picture), "RGBA").save(atlas_dir / "surf_labels.png")
    Image.fromarray(gray, "L").save(atlas_dir / "surf_bg.png")
    return {"sprite": surface_sprite(*picture.shape), "mesh": "synthetic",
            "views": ["lateral_left", "lateral_right", "medial_left", "medial_right"],
            "centers": parcel_centers(picture + 1, N_PARCELS)}


def write_atlas(atlas_dir):
    """Write the synthetic atlas; return the parcel table."""
    atlas_dir.mkdir(parents=True, exist_ok=True)
    volume, background = _parcel_volume()
    labels = volume_to_sprite(pack_labels(volume))
    Image.fromarray(labels, "RGBA").save(atlas_dir / "labels.png")
    Image.fromarray(volume_to_sprite(background), "L").save(atlas_dir / "bg.png")
    parcels = _parcel_table(volume)
    write_json(atlas_dir / "parcels.json",
               {"sprite": _sprite_descriptor(), "bg_sprite": _sprite_descriptor(),
                "parcels": parcels, "surface": write_surface(atlas_dir)})
    return parcels


# --------------------------------------------------------------------------- #
# Stimulus
# --------------------------------------------------------------------------- #
def _sentence(onset_s, text, word_s=0.5, gap_s=0.25, words=True):
    """A speech event, its words said in turn (`word_s` each, `gap_s` between them)."""
    timed = [{"onset_s": onset_s + k * (word_s + gap_s), "duration_s": word_s, "text": w}
             for k, w in enumerate(text.split())]
    event = {"onset_s": onset_s, "duration_s": timed[-1]["onset_s"] + word_s - onset_s,
             "label": text}
    return {**event, "words": timed} if words else event


def _events_json():
    """Scenes every 5 s, a tick every second, and four sentences: the third has no `words`
    (the player then shares its time out by word length)."""
    scenes = [{"onset_s": 5.0 * k, "duration_s": 5.0, "label": f"scene {k + 1}"}
              for k in range(4)]
    ticks = [{"onset_s": float(k), "duration_s": 0.0, "label": "tick"} for k in range(20)]
    speech = [_sentence(1.0, "one two three four"),
              _sentence(6.0, "the quick brown fox jumps over the lazy dog", word_s=0.25),
              _sentence(11.0, "no word timings here", words=False),
              _sentence(16.0, "a long sentence that wraps over two lines under the picture",
                        word_s=0.2, gap_s=0.1)]
    return {"duration_s": VIDEO["duration_s"], "tracks": [
        {"id": "scene", "label": "Scene", "kind": "interval", "events": scenes},
        {"id": "tick", "label": "Tick", "kind": "point", "events": ticks},
        {"id": "speech", "label": "Speech", "kind": "interval", "events": speech}]}


def encode_video(path):
    """Encode the 20 s ffmpeg testsrc clip (burned-in seconds counter), no audio."""
    size = f"{VIDEO['width']}x{VIDEO['height']}"
    source = f"testsrc=duration={VIDEO['duration_s']}:size={size}:rate={VIDEO['fps']}"
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", source, "-an",
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    subprocess.run(command, check=True)


def gaze_model_block(path):
    """Predicted gaze, one sample per frame: left to right across the frame in 20 s, y = 0.25.

    n_peaks counts 1, 2, 3 in turn every 5 s. Returns the gaze_model.json descriptor.
    """
    n_frames = int(VIDEO["duration_s"] * VIDEO["fps"])
    t = np.arange(n_frames) / VIDEO["fps"]
    channels = [
        {"name": "x", "unit": "frame_fraction", "values": 0.1 + 0.8 * t / VIDEO["duration_s"],
         "scale": 1e-4, "offset": 0.0},
        {"name": "y", "unit": "frame_fraction", "values": np.full(n_frames, 0.25),
         "scale": 1e-4, "offset": 0.0},
        {"name": "n_peaks", "unit": "count", "values": 1 + (t // 5) % 3,
         "scale": 1.0, "offset": 0.0},
    ]
    descriptor = write_signal_block(path, channels, 0.0, VIDEO["fps"])
    return {**descriptor, "kind": "model", "model": GAZE_MODEL,
            "label": f"{GAZE_MODEL} (model prediction)"}


def audio_envelope_block(path, rate_hz=50):
    """Synthetic loudness: silence, a 2 s burst every 5 s, a slow swell (the video is silent)."""
    t = np.arange(int(VIDEO["duration_s"] * rate_hz)) / rate_hz
    burst = ((t % 5) < 2) * (0.3 + 0.2 * np.sin(2 * np.pi * t))
    channels = [{"name": "rms", "unit": "a.u.", "values": burst + 0.05 * t / VIDEO["duration_s"],
                 "scale": 1e-4, "offset": 0.0}]
    return write_signal_block(path, channels, 0.0, rate_hz)


def _write_stim(out_dir, segment, video, video_from):
    stim_dir = out_dir / "stim" / segment["id"]
    stim_dir.mkdir(parents=True, exist_ok=True)
    write_json(stim_dir / "events.json", _events_json())
    if segment["id"] in GAZE_MODEL_SEGMENTS:
        write_json(stim_dir / "gaze_model.json", gaze_model_block(stim_dir / "gaze_model.bin"))
    envelope = audio_envelope_block(stim_dir / "audio_envelope.bin")
    write_json(stim_dir / "audio_envelope.json", envelope)
    target = stim_dir / "video.mp4"
    donor = None if video_from is None else Path(video_from) / "stim" / segment["id"] / "video.mp4"
    if video or not (target.exists() or (donor and donor.exists())):
        encode_video(target)
    elif donor and donor.exists() and donor.resolve() != target.resolve():
        shutil.copyfile(donor, target)


# --------------------------------------------------------------------------- #
# Lanes
# --------------------------------------------------------------------------- #
def brain_timeseries(parcels, n_frames, dt_s, rng):
    """(n_frames, N_PARCELS) z-scores: travelling wave, one square-wave parcel, one missing."""
    t = np.arange(n_frames) * dt_s
    x = np.array([p["centroid_mni"][0] for p in parcels])
    phase = (x - x.min()) / (x.max() - x.min())
    z = 2.0 * np.sin(2 * np.pi * (t[:, None] / WAVE_PERIOD_S - phase[None, :]))
    z += rng.normal(0.0, 0.05, z.shape)
    z[:, SQUARE_PARCEL] = np.where(np.floor(t / SQUARE_FLIP_S) % 2 == 0, 3.0, -3.0)
    z[:, MISSING_PARCEL] = np.nan
    return z


def _impulses(n_samples, times_s, value=1.0):
    values = np.zeros(n_samples)
    values[np.rint(np.asarray(times_s) * SIGNAL_RATE_HZ).astype(int)] = value
    return values


def physio_block(path):
    """50 Hz physio over the video duration: ECG, PPG, RSP, EDA, plus named event lists."""
    n = int(VIDEO["duration_s"] * SIGNAL_RATE_HZ)
    t = np.arange(n) / SIGNAL_RATE_HZ
    r_peaks = np.arange(0.0, 20.0, 1.0)
    scr_onsets = np.array([5.0, 10.0, 15.0])
    eda = 0.05 * t
    for onset in scr_onsets:  # bump peaking at onset + 1 s
        u = np.clip(t - onset, 0, None)
        eda += 0.5 * np.where(t >= onset, u * np.exp(1 - u), 0.0)
    qc = {"ECG": 100.0, "PPG": 97.5, "RSP": 100.0, "EDA": 92.0}
    signals = {"ECG": _impulses(n, r_peaks), "PPG": _impulses(n, r_peaks + 0.2),
               "RSP": np.sin(2 * np.pi * 0.25 * t), "EDA": eda}
    channels = [{"name": name, "unit": "a.u.", "values": values,
                 "qc": {"percent_valid": qc[name], "pass": qc[name] >= 90.0}}
                for name, values in signals.items()]
    descriptor = write_signal_block(path, channels, 0.0, SIGNAL_RATE_HZ)
    descriptor["events"] = {
        "r_peak": r_peaks.tolist(), "systolic_peak": (r_peaks + 0.2).tolist(),
        "scr_onset": scr_onsets.tolist(), "scr_peak": (scr_onsets + 1.0).tolist(),
        "inhale_max": [1.0, 5.0, 9.0, 13.0, 17.0], "exhale_max": [3.0, 7.0, 11.0, 15.0, 19.0],
    }
    return descriptor


def gaze_block(path):
    """50 Hz gaze: a circle round the frame centre, one turn per 4 s, at the top at t = 0."""
    n = int(VIDEO["duration_s"] * SIGNAL_RATE_HZ)
    t = np.arange(n) / SIGNAL_RATE_HZ
    angle = 2 * np.pi * t / GAZE_PERIOD_S
    x = 0.5 + GAZE_RADIUS * np.sin(angle)
    y = 0.5 - GAZE_RADIUS * np.cos(angle)
    blink = (t >= BLINK_S[0]) & (t < BLINK_S[1])
    x[blink] = np.nan
    y[blink] = np.nan
    channels = [
        {"name": "x", "unit": "frame_fraction", "values": x, "scale": 1e-4, "offset": 0.0},
        {"name": "y", "unit": "frame_fraction", "values": y, "scale": 1e-4, "offset": 0.0},
        {"name": "pupil", "unit": "mm", "values": np.full(n, 3.0), "scale": 1e-3, "offset": 0.0},
        {"name": "confidence", "unit": "a.u.", "values": np.where(blink, 0.0, 1.0),
         "scale": 1e-4, "offset": 0.0},
    ]
    return write_signal_block(path, channels, 0.0, SIGNAL_RATE_HZ)


def _write_run(out_dir, subject, segment, lanes, parcels, seed):
    run_dir = out_dir / subject / segment["id"]
    run_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng([seed, int(subject[-2:]), int(segment["id"][1:3])])
    meta = {"subject": subject, "segment": segment["id"], "run": segment["id"],
            "session": segment["session"],
            "source": {"origin": "synthetic fixture", "generator": "analysis/fixture.py",
                       "seed": seed}}
    z = brain_timeseries(parcels, segment["n_frames"], segment["dt_s"], rng)
    meta["brain"] = write_brain(run_dir / "brain.bin", z, 0.0, segment["dt_s"])
    if "physio" in lanes:
        meta["physio"] = physio_block(run_dir / "physio.bin")
    if "gaze" in lanes:
        meta["gaze"] = gaze_block(run_dir / "gaze.bin")
    write_json(run_dir / "meta.json", meta)


def _index_json():
    seasons = [{"id": s, "label": f"Season {int(s[1:])}",
                "segments": [seg["id"] for seg in SEGMENTS if seg["season"] == s]}
               for s in dict.fromkeys(seg["season"] for seg in SEGMENTS)]
    segments = [{"id": seg["id"], "season": seg["season"], "label": seg["id"],
                 "video": f"stim/{seg['id']}/video.mp4", "events": f"stim/{seg['id']}/events.json",
                 "has_audio": False, "source_start_s": 0.0, **VIDEO} for seg in SEGMENTS]
    for segment in segments:
        if segment["id"] in GAZE_MODEL_SEGMENTS:
            segment["gaze_model"] = f"stim/{segment['id']}/gaze_model.json"
        segment["audio_envelope"] = f"stim/{segment['id']}/audio_envelope.json"
    runs = [{"subject": subject, "segment": seg["id"], "run": seg["id"],
             "session": seg["session"], "path": f"{subject}/{seg['id']}",
             "lanes": {lane: lane in RUNS[subject].get(seg["id"], ())
                       for lane in ("brain", "physio", "gaze")}}
            for subject in RUNS for seg in SEGMENTS if seg["id"] in RUNS[subject]]
    return {"format_version": FORMAT_VERSION, "kind": "fixture", "time_scale": 1,
            "seasons": seasons, "segments": segments, "runs": runs,
            "subjects": [{"id": s, "atlas": f"atlas/{ATLAS}"} for s in RUNS]}


def build_fixture(out_dir, seed=0, video=False, video_from=None):
    """Write the fixture bundle into out_dir.

    Videos are re-encoded when `video` is true or none is available; otherwise they are kept
    from out_dir or copied from `video_from` (the committed fixture).
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parcels = write_atlas(out_dir / "atlas" / ATLAS)
    for segment in SEGMENTS:
        _write_stim(out_dir, segment, video, video_from)
    for subject, segments in RUNS.items():
        for segment in SEGMENTS:
            if segment["id"] in segments:
                _write_run(out_dir, subject, segment, segments[segment["id"]], parcels, seed)
    write_json(out_dir / "index.json", _index_json())


def compare_bundles(built, committed):
    """Problems where two bundles differ byte for byte (video.mp4 excluded)."""
    def files(root):
        return {p.relative_to(root): p for p in Path(root).rglob("*")
                if p.is_file() and p.suffix != ".mp4"}

    a, b = files(built), files(committed)
    problems = [f"only in rebuilt fixture: {name}" for name in sorted(set(a) - set(b))]
    problems += [f"only in committed fixture: {name}" for name in sorted(set(b) - set(a))]
    problems += [f"differs from committed fixture: {name}" for name in sorted(set(a) & set(b))
                 if a[name].read_bytes() != b[name].read_bytes()]
    return problems
