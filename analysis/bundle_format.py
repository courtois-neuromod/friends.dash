"""The bundle binary format (version 0.3.0): the only module that writes or reads it.

Spec: output_data/CONTENT.md. Every binary is headerless and little-endian; shape, dtype and
scaling live in the JSON descriptors returned by the write functions and stored in meta.json.
A format change bumps FORMAT_VERSION, the spec and the fixture in one commit.
"""

import copy
import json
import math
import os
from pathlib import Path

import numpy as np

FORMAT_VERSION = "0.6.0"

BRAIN_DTYPE = "int8"
BRAIN_MISSING = -128
BRAIN_MAX = 127
DEFAULT_CLIP_Z = 4.0

SIGNAL_DTYPE = "int16"
SIGNAL_MISSING = -32768
SIGNAL_MAX = 32767


def _round_floats(obj):
    """Round every float to 9 significant digits so the JSON output is byte-stable."""
    if isinstance(obj, float):
        return float(f"{obj:.9g}")
    if isinstance(obj, dict):
        return {key: _round_floats(value) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_round_floats(value) for value in obj]
    return obj


def write_json(path, obj):
    """Write JSON with sorted keys, rounded floats and a trailing newline.

    Written to `<name>.tmp` then renamed, so an interrupted write never leaves a file that
    looks complete.
    """
    text = json.dumps(_round_floats(obj), sort_keys=True, indent=1, allow_nan=False)
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text + "\n")
    os.replace(tmp, path)


def _stable(value):
    """Round a scale/offset exactly as write_json will, so data and descriptor agree."""
    return float(f"{value:.9g}")


# --------------------------------------------------------------------------- #
# Brain lane
# --------------------------------------------------------------------------- #
def quantize_brain(z, clip_z=DEFAULT_CLIP_Z):
    """z-scores (n_frames, n_parcels), NaN allowed -> (int8 array, scale). z = q * scale."""
    scale = _stable(clip_z / BRAIN_MAX)
    z = np.asarray(z, dtype=np.float64)
    q = np.clip(np.rint(z / scale), -BRAIN_MAX, BRAIN_MAX)
    q = np.where(np.isnan(z), BRAIN_MISSING, q)
    return q.astype(BRAIN_DTYPE), scale


def write_brain(path, z, start_s, dt_s, clip_z=DEFAULT_CLIP_Z, name=None):
    """Write brain.bin frame-major and return its meta.json `brain` descriptor.

    `name` is the file name recorded in the descriptor (default: the name of `path`); pass the
    final name when `path` is a temporary file renamed afterwards.
    """
    if not dt_s > 0:
        raise ValueError(f"dt_s must be positive, got {dt_s!r}")
    q, scale = quantize_brain(z, clip_z)
    Path(path).write_bytes(q.astype("<i1").tobytes())
    return {
        "file": name or Path(path).name,
        "dtype": BRAIN_DTYPE,
        "n_frames": int(q.shape[0]),
        "n_parcels": int(q.shape[1]),
        "start_s": float(start_s),
        "dt_s": float(dt_s),
        "scale": scale,
        "missing": BRAIN_MISSING,
    }


def read_brain(path, descriptor):
    """Read brain.bin -> float32 (n_frames, n_parcels), NaN where missing."""
    shape = (descriptor["n_frames"], descriptor["n_parcels"])
    q = np.fromfile(path, dtype="<i1").reshape(shape)
    z = q.astype(np.float32) * np.float32(descriptor["scale"])
    z[q == descriptor["missing"]] = np.nan
    return z


def _check_range(first, stop, total, what):
    if not 0 <= first < stop <= total:
        raise ValueError(f"need 0 <= first < stop <= {total} {what}, got [{first}, {stop})")


def slice_brain(src, descriptor, first, stop, dst, name=None):
    """Copy frames [first, stop) of a brain.bin to `dst`, quantized values untouched.

    Returns a copy of `descriptor` with the new `n_frames` and `file` (default: the name of
    `dst`, as in `write_brain`); the caller sets `start_s` and `dt_s`.
    """
    _check_range(first, stop, descriptor["n_frames"], "frames")
    shape = (descriptor["n_frames"], descriptor["n_parcels"])
    q = np.fromfile(src, dtype="<i1").reshape(shape)
    Path(dst).write_bytes(q[first:stop].astype("<i1").tobytes())
    return {**descriptor, "n_frames": stop - first, "file": name or Path(dst).name}


# --------------------------------------------------------------------------- #
# Signal block (physio and gaze)
# --------------------------------------------------------------------------- #
def _channel_scaling(values, scale, offset):
    """Return (scale, offset) for one channel, auto-fitting the finite range if not given."""
    if scale is not None:
        return _stable(scale), _stable(offset or 0.0)
    finite = values[np.isfinite(values)]
    low, high = (finite.min(), finite.max()) if finite.size else (0.0, 0.0)
    span = high - low
    scale = _stable(span / (2 * SIGNAL_MAX - 2)) if span > 0 else 1.0
    return scale, _stable((low + high) / 2)


def write_signal_block(path, channels, start_s, rate_hz, name=None):
    """Write a planar int16 block and return its descriptor.

    `channels` is a list of dicts: name, unit, values, and optionally scale, offset
    (auto-fitted when scale is absent) and any extra keys (e.g. qc) copied to the descriptor.
    `name` is the file name recorded in the descriptor, as in `write_brain`.
    """
    n_samples = len(channels[0]["values"])
    planes, entries = [], []
    for channel in channels:
        values = np.asarray(channel["values"], dtype=np.float64)
        if values.shape != (n_samples,):
            raise ValueError(f"channel {channel['name']} has {values.shape}, want ({n_samples},)")
        scale, offset = _channel_scaling(values, channel.get("scale"), channel.get("offset"))
        q = np.clip(np.rint((values - offset) / scale), -SIGNAL_MAX, SIGNAL_MAX)
        planes.append(np.where(np.isnan(values), SIGNAL_MISSING, q).astype("<i2"))
        extra = {k: v for k, v in channel.items() if k not in ("values", "scale", "offset")}
        entries.append({**extra, "scale": scale, "offset": offset})
    Path(path).write_bytes(np.concatenate(planes).tobytes())
    return {
        "file": name or Path(path).name,
        "dtype": SIGNAL_DTYPE,
        "n_samples": n_samples,
        "start_s": float(start_s),
        "rate_hz": float(rate_hz),
        "missing": SIGNAL_MISSING,
        "channels": entries,
    }


def read_signal_block(path, descriptor):
    """Read a signal block -> {channel name: float64 array}, NaN where missing."""
    n_samples = descriptor["n_samples"]
    n_channels = len(descriptor["channels"])
    q = np.fromfile(path, dtype="<i2").reshape(n_channels, n_samples)
    out = {}
    for plane, channel in zip(q, descriptor["channels"]):
        values = plane.astype(np.float64) * channel["scale"] + channel["offset"]
        values[plane == descriptor["missing"]] = np.nan
        out[channel["name"]] = values
    return out


def slice_signal_block(src, descriptor, first, stop, dst, name=None):
    """Copy samples [first, stop) of every channel of a signal block to `dst`, untouched.

    Returns a deep copy of `descriptor` with the new `n_samples` and `file`; channel entries and
    extra keys are kept, the caller sets `start_s` and `rate_hz`.
    """
    _check_range(first, stop, descriptor["n_samples"], "samples")
    shape = (len(descriptor["channels"]), descriptor["n_samples"])
    q = np.fromfile(src, dtype="<i2").reshape(shape)
    Path(dst).write_bytes(np.ascontiguousarray(q[:, first:stop]).astype("<i2").tobytes())
    out = copy.deepcopy(descriptor)
    out.update(n_samples=stop - first, file=name or Path(dst).name)
    return out


# --------------------------------------------------------------------------- #
# Label sprite packing
# --------------------------------------------------------------------------- #
def pack_labels(indices):
    """Parcel column indices (-1 = background) -> RGBA uint8 (..., 4).

    The stored value is v = index + 1 (0 = background): R = v & 255, G = v >> 8, B = 0, A = 255.
    """
    v = np.asarray(indices, dtype=np.int64) + 1
    if v.min() < 0 or v.max() > 0xFFFF:
        raise ValueError("label values must fit in 16 bits")
    rgba = np.zeros(v.shape + (4,), dtype=np.uint8)
    rgba[..., 0] = v & 255
    rgba[..., 1] = v >> 8
    rgba[..., 3] = 255
    return rgba


def unpack_labels(rgba):
    """Inverse of pack_labels: RGBA (..., 4) -> parcel column indices (-1 = background)."""
    rgba = np.asarray(rgba)
    return rgba[..., 0].astype(np.int64) + (rgba[..., 1].astype(np.int64) << 8) - 1


def is_finite_number(value):
    """True for a real, finite int or float (bool excluded)."""
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
