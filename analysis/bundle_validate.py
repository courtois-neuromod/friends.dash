"""Validate a bundle against the format spec (output_data/CONTENT.md)."""

import json
import re
from pathlib import Path

import numpy as np
from PIL import Image

from analysis.bundle_format import (
    BRAIN_DTYPE,
    FORMAT_VERSION,
    SIGNAL_DTYPE,
    is_finite_number,
    unpack_labels,
)
from analysis.sprite_layout import sprite_shape

KINDS = ("full", "demo", "fixture")
LANES = ("brain", "physio", "gaze")
LANE_FILES = {"brain": "brain.bin", "physio": "physio.bin", "gaze": "gaze.bin"}
URL = re.compile(r"https?://")
MODEL_KEYS = ("kind", "model", "label")


def _load(path, problems):
    """Parse a JSON file; record a problem (and return None) if missing or invalid."""
    try:
        text = Path(path).read_text()
    except OSError:
        problems.append(f"missing file: {path}")
        return None
    if URL.search(text):
        problems.append(f"{path}: contains an http(s):// URL (bundles must be self-contained)")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        problems.append(f"{path}: invalid JSON ({error})")
        return None


def _need(obj, keys, where, problems):
    """Record a problem for each missing key; return True when all are present."""
    missing = [key for key in keys if not isinstance(obj, dict) or key not in obj]
    for key in missing:
        problems.append(f"{where}: missing key '{key}'")
    return not missing


def _check_events(events, lo, hi, where, problems):
    onsets = list(events)
    if onsets != sorted(onsets):
        problems.append(f"{where}: onsets are not sorted")
    if onsets and (onsets[0] < lo - 1e-9 or onsets[-1] > hi + 1e-9):
        problems.append(f"{where}: onsets fall outside the lane [{lo}, {hi}]")


def _check_size(path, expected, where, problems):
    if not Path(path).is_file():
        problems.append(f"{where}: missing file {path}")
    elif Path(path).stat().st_size != expected:
        problems.append(f"{where}: {path} is {Path(path).stat().st_size} bytes, want {expected}")


def _check_brain(run_dir, brain, n_parcels, where, problems):
    keys = ["file", "dtype", "n_frames", "n_parcels", "start_s", "dt_s", "scale", "missing"]
    if not _need(brain, keys, f"{where} brain", problems):
        return
    if not (is_finite_number(brain["dt_s"]) and brain["dt_s"] > 0):
        problems.append(f"{where} brain: dt_s must be a positive number, got {brain['dt_s']!r}")
    if brain["dtype"] != BRAIN_DTYPE:
        problems.append(f"{where} brain: dtype must be {BRAIN_DTYPE}")
    if n_parcels is not None and brain["n_parcels"] != n_parcels:
        problems.append(f"{where} brain: n_parcels {brain['n_parcels']} != atlas {n_parcels}")
    expected = brain["n_frames"] * brain["n_parcels"]
    _check_size(run_dir / brain["file"], expected, f"{where} brain", problems)


def _check_signal(block_dir, block, lane, where, problems):
    """Validate a signal block descriptor of `lane` (physio, gaze, gaze_model or
    audio_envelope) in block_dir."""
    keys = ["file", "dtype", "n_samples", "start_s", "rate_hz", "missing", "channels"]
    keys += list(MODEL_KEYS) if lane == "gaze_model" else []
    if not _need(block, keys, f"{where} {lane}", problems):
        return
    if lane == "gaze_model" and block["kind"] != "model":
        problems.append(f"{where} gaze_model: kind must be 'model'")
    if block["dtype"] != SIGNAL_DTYPE:
        problems.append(f"{where} {lane}: dtype must be {SIGNAL_DTYPE}")
    if not (is_finite_number(block["rate_hz"]) and block["rate_hz"] > 0):
        problems.append(f"{where} {lane}: rate_hz must be positive")
    names = [channel.get("name") for channel in block["channels"]]
    required = {"physio": [], "gaze": ["x", "y"], "gaze_model": ["x", "y"],
                "audio_envelope": ["rms"]}[lane]
    for name in required:
        if name not in names:
            problems.append(f"{where} {lane}: required channel '{name}' is absent")
    for channel in block["channels"]:
        _need(channel, ["name", "unit", "scale", "offset"], f"{where} {lane} channel", problems)
        if lane == "physio":
            _need(channel, ["qc"], f"{where} physio channel {channel.get('name')}", problems)
    expected = 2 * block["n_samples"] * len(block["channels"])
    _check_size(block_dir / block["file"], expected, f"{where} {lane}", problems)
    if lane == "physio" and block["rate_hz"] > 0:
        end = block["start_s"] + block["n_samples"] / block["rate_hz"]
        for name, onsets in (block.get("events") or {}).items():
            _check_events(onsets, block["start_s"], end, f"{where} physio event '{name}'", problems)


def _check_run(root, entry, n_parcels, problems):
    where = f"run {entry.get('subject')}/{entry.get('run')}"
    if not _need(entry, ["subject", "segment", "run", "session", "path", "lanes"], where, problems):
        return
    run_dir = root / entry["path"]
    meta = _load(run_dir / "meta.json", problems)
    if meta is None:
        return
    for lane in LANES:
        flagged = bool(entry["lanes"].get(lane))
        has_file = (run_dir / LANE_FILES[lane]).is_file()
        if flagged != has_file or flagged != (lane in meta):
            problems.append(f"{where}: lanes.{lane}={flagged} disagrees with the files on disk")
    if "brain" in meta:
        _check_brain(run_dir, meta["brain"], n_parcels, where, problems)
    for lane in ("physio", "gaze"):
        if lane in meta:
            _check_signal(run_dir, meta[lane], lane, where, problems)


def _check_sprite(png_path, sprite, where, problems):
    if not _need(sprite, ["nb_slice", "n_cols", "n_rows", "affine", "layout"], where, problems):
        return None
    nb = sprite["nb_slice"]
    if not _need(nb, ["X", "Y", "Z"], f"{where} nb_slice", problems):
        return None
    n_rows, n_cols = sprite_shape(nb["X"])
    if (sprite["n_rows"], sprite["n_cols"]) != (n_rows, n_cols):
        problems.append(f"{where}: n_rows/n_cols disagree with brainsprite layout for X={nb['X']}")
    if not Path(png_path).is_file():
        problems.append(f"{where}: missing file {png_path}")
        return None
    width, height = Image.open(png_path).size
    want = (sprite["n_cols"] * nb["Y"], sprite["n_rows"] * nb["Z"])
    if (width, height) != want:
        problems.append(f"{where}: {png_path} is {width}x{height}, want {want[0]}x{want[1]}")
        return None
    return Image.open(png_path)


def _decode_png(image):
    """Stored values (0 = background) of a label PNG."""
    return unpack_labels(np.asarray(image.convert("RGBA"))) + 1


def _check_surface(atlas_dir, surface, n_parcels, where, problems):
    """The optional `surface` block: two one-slice sprites and a centre per parcel."""
    if not _need(surface, ["sprite", "mesh", "views", "centers"], where, problems):
        return
    labels = _check_sprite(atlas_dir / "surf_labels.png", surface["sprite"], f"{where} labels",
                           problems)
    _check_sprite(atlas_dir / "surf_bg.png", surface["sprite"], f"{where} bg", problems)
    centers = surface["centers"]
    if not isinstance(centers, list) or len(centers) != n_parcels:
        problems.append(f"{where}: centers must list one entry per parcel ({n_parcels})")
        return
    if labels is None:
        return
    values = _decode_png(labels)
    if values.min() < 0 or values.max() > n_parcels:
        problems.append(f"{where}: surf_labels.png values fall outside 0..{n_parcels}")
    height, width = values.shape
    for index, centre in enumerate(centers):
        if centre is None:
            continue
        ok = (isinstance(centre, list) and len(centre) == 2
              and all(isinstance(v, int) and not isinstance(v, bool) for v in centre)
              and 0 <= centre[0] < width and 0 <= centre[1] < height)
        if not ok or values[height - 1 - centre[1], centre[0]] != index + 1:
            problems.append(f"{where}: centre of parcel {index} ({centre}) is not in that parcel")


def _check_atlas(root, atlas_path, problems):
    """Validate one atlas directory; return its number of parcels (or None)."""
    atlas_dir = root / atlas_path
    parcels = _load(atlas_dir / "parcels.json", problems)
    if parcels is None or not _need(parcels, ["sprite", "parcels"], f"{atlas_path}", problems):
        return None
    n_parcels = len(parcels["parcels"])
    if [p.get("index") for p in parcels["parcels"]] != list(range(n_parcels)):
        problems.append(f"{atlas_path}: parcels must be ordered by index 0..{n_parcels - 1}")
    for parcel in parcels["parcels"]:
        _need(parcel, ["index", "atlas_label", "name", "network", "centroid_mni"],
              f"{atlas_path} parcel {parcel.get('index')}", problems)
    labels = _check_sprite(atlas_dir / "labels.png", parcels["sprite"], f"{atlas_path} labels",
                           problems)
    if "bg_sprite" in parcels:
        _check_sprite(atlas_dir / "bg.png", parcels["bg_sprite"], f"{atlas_path} bg", problems)
    else:
        problems.append(f"{atlas_path}: missing key 'bg_sprite'")
    if labels is not None:
        values = set(np.unique(_decode_png(labels)))
        if values != set(range(n_parcels + 1)):
            problems.append(f"{atlas_path}: labels.png values are not exactly 0..{n_parcels}")
    if "surface" in parcels:
        _check_surface(atlas_dir, parcels["surface"], n_parcels, f"{atlas_path} surface",
                       problems)
    return n_parcels


def _check_events_file(path, problems):
    events = _load(path, problems)
    if events is None or not _need(events, ["duration_s", "tracks"], str(path), problems):
        return
    for track in events["tracks"]:
        if not _need(track, ["id", "label", "kind", "events"], f"{path} track", problems):
            continue
        if track["kind"] not in ("interval", "point"):
            problems.append(f"{path} track {track['id']}: kind must be 'interval' or 'point'")
        onsets = [event["onset_s"] for event in track["events"]]
        _check_events(onsets, 0.0, events["duration_s"], f"{path} track {track['id']}", problems)
        for k, event in enumerate(track["events"]):
            if "words" in event:
                _check_words(event["words"], events["duration_s"],
                             f"{path} track {track['id']} event {k}", problems)


def _check_words(words, duration_s, where, problems):
    """Optional `words` of an event (since 0.6.0): finite, sorted, inside [0, duration_s]."""
    if not isinstance(words, list):
        problems.append(f"{where}: words must be a list")
        return
    for word in words:
        if not _need(word, ["onset_s", "duration_s", "text"], f"{where} word", problems):
            return
        if not (is_finite_number(word["onset_s"]) and is_finite_number(word["duration_s"])
                and word["duration_s"] >= 0):
            problems.append(f"{where}: word times must be finite, duration >= 0")
            return
        if word["onset_s"] + word["duration_s"] > duration_s + 1e-9:
            problems.append(f"{where}: word {word['text']!r} ends after the lane")
            return
    _check_events([w["onset_s"] for w in words], 0.0, duration_s, f"{where} words", problems)


def _check_index_header(index, problems):
    keys = ["format_version", "kind", "time_scale", "seasons", "segments", "subjects", "runs"]
    if not _need(index, keys, "index.json", problems):
        return False
    if index["format_version"] != FORMAT_VERSION:
        found = index["format_version"]
        problems.append(f"index.json: format_version {found!r} != {FORMAT_VERSION}")
    if index["kind"] not in KINDS:
        problems.append(f"index.json: kind must be one of {KINDS}")
    if not (is_finite_number(index["time_scale"]) and index["time_scale"] > 0):
        problems.append("index.json: time_scale must be a positive number")
    return True


def _check_segments(root, index, problems):
    seg_keys = ["id", "season", "label", "video", "events", "duration_s", "width", "height",
                "fps", "has_audio", "source_start_s"]
    for segment in index["segments"]:
        if not _need(segment, seg_keys, "index.json segment", problems):
            continue
        if index["kind"] == "demo" and segment["has_audio"]:
            problems.append(f"segment {segment['id']}: a demo bundle must have no audio "
                            "(has_audio is true)")
        for key in ("video", "events"):
            if not (root / segment[key]).is_file():
                problems.append(f"segment {segment['id']}: missing file {segment[key]}")
        if (root / segment["events"]).is_file():
            _check_events_file(root / segment["events"], problems)
        if "gaze_model" in segment:
            _check_gaze_model(root / segment["gaze_model"], f"segment {segment['id']}", problems)
        if "audio_envelope" in segment:
            _check_stim_block(root / segment["audio_envelope"], "audio_envelope",
                              f"segment {segment['id']}", problems)


def _check_stim_block(json_path, lane, where, problems):
    """A stimulus-level signal block: its JSON next to its .bin."""
    block = _load(json_path, problems)
    if block is not None:
        _check_signal(json_path.parent, block, lane, where, problems)


def _check_gaze_model(json_path, where, problems):
    """A stimulus-level predicted-gaze block."""
    _check_stim_block(json_path, "gaze_model", where, problems)


def validate_bundle(path):
    """Return a list of human-readable problems; an empty list means the bundle is valid."""
    root = Path(path)
    problems = []
    index = _load(root / "index.json", problems)
    if index is None or not _check_index_header(index, problems):
        return problems
    _check_segments(root, index, problems)
    atlas_parcels = {}
    for subject in index["subjects"]:
        if _need(subject, ["id", "atlas"], "index.json subject", problems):
            if subject["atlas"] not in atlas_parcels:
                atlas_parcels[subject["atlas"]] = _check_atlas(root, subject["atlas"], problems)
    atlas_of = {s.get("id"): s.get("atlas") for s in index["subjects"]}
    for entry in index["runs"]:
        n_parcels = atlas_parcels.get(atlas_of.get(entry.get("subject")))
        _check_run(root, entry, n_parcels, problems)
    return problems
