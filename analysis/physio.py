"""Build physio.bin of one run from the physprep outputs (50 Hz, four channels, events)."""

import json
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.signal import resample_poly

from analysis.bundle_format import write_signal_block
from analysis.bundle_paths import atomic_output
from analysis.run_meta import dataset_commit, update_meta

PHYSIO_FILE = "physio.bin"
DEFAULT_SOURCE_HZ = 1000.0  # physprep writes no sampling-rate sidecar for Friends
DEFAULT_CHANNELS = ("PPG", "ECG", "RSP", "EDA")
# Output event name -> (corrected trial_type or None, raw trial_type)
EVENT_TYPES = {
    "r_peak": ("r_peak_corrected", "r_peak"),
    "systolic_peak": ("systolic_peak_corrected", "systolic_peak"),
    "scr_onset": (None, "scr_onset"),
    "scr_peak": (None, "scr_peak"),
    "inhale_max": (None, "inhale_max"),
    "exhale_max": (None, "exhale_max"),
}


def downsample(values, source_hz: float, target_hz: float) -> np.ndarray:
    """Anti-aliased, zero-phase polyphase resampling (no time shift)."""
    ratio = Fraction(target_hz / source_hz).limit_denominator(10000)
    return resample_poly(np.asarray(values, dtype=np.float64), ratio.numerator, ratio.denominator)


def channel_qc(quality: dict | None, name: str) -> dict:
    """`{percent_valid, pass}` of a channel; both None when the quality file lacks it.

    percent_valid is PercentageValid * 100; NaN is not JSON-safe, hence None.
    """
    entry = (quality or {}).get(name)
    if not isinstance(entry, dict):
        return {"percent_valid": None, "pass": None}
    valid = entry.get("PercentageValid")
    return {
        "percent_valid": None if valid is None else float(valid) * 100,
        "pass": entry.get("QualityAssessment") == "Pass",
    }


def select_events(events: pd.DataFrame, span: tuple[float, float]) -> dict:
    """Sorted onset lists per output event, corrected variants preferred, clipped to span."""
    low, high = span
    out = {}
    for name, (corrected, raw) in EVENT_TYPES.items():
        kinds = set(events["trial_type"])
        kind = corrected if corrected in kinds else raw
        onsets = events.loc[events["trial_type"] == kind, "onset"].astype(float)
        onsets = np.sort(onsets.to_numpy())
        out[name] = [float(t) for t in onsets[(onsets >= low) & (onsets <= high)]]
    return out


def _read_json(path) -> dict | None:
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else None


def _physio_timing(physio_path: Path) -> tuple[float, float]:
    """(source_hz, start_s) from the BIDS sidecar when present, else the defaults."""
    sidecar = _read_json(str(physio_path).removesuffix(".tsv.gz") + ".json") or {}
    return (float(sidecar.get("SamplingFrequency", DEFAULT_SOURCE_HZ)),
            float(sidecar.get("StartTime", 0.0)))


def build_physio(paths: dict, run_dir, identity: dict, rate_hz=50, channels=DEFAULT_CHANNELS):
    """Write run_dir/physio.bin and update meta.json; return the physio descriptor.

    `paths` holds `physio`, `events` and `quality` (as `sources.physio_paths`).
    """
    source_hz, start_s = _physio_timing(Path(paths["physio"]))
    frame = pd.read_csv(paths["physio"], sep="\t", usecols=list(channels))
    quality = _read_json(paths["quality"])
    signals = [
        {"name": name, "unit": "a.u.", "values": downsample(frame[name], source_hz, rate_hz),
         "qc": channel_qc(quality, name)}
        for name in channels
    ]
    run_dir = Path(run_dir)
    with atomic_output(run_dir / PHYSIO_FILE) as tmp:
        descriptor = write_signal_block(tmp, signals, start_s, rate_hz, name=PHYSIO_FILE)
    span = (start_s, start_s + descriptor["n_samples"] / rate_hz)
    descriptor["events"] = select_events(pd.read_csv(paths["events"], sep="\t"), span)
    source = {key: str(value) for key, value in paths.items()}
    source["commit"] = dataset_commit(paths["physio"])
    update_meta(run_dir, identity, "physio", descriptor, source)
    return descriptor
