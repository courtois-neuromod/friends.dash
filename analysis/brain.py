"""Build brain.bin of one run from the subject's parcel timeseries h5."""

import warnings
from pathlib import Path

import h5py
import numpy as np

from analysis.bundle_format import DEFAULT_CLIP_Z, write_brain
from analysis.bundle_paths import atomic_output
from analysis.fetch_friends import h5_run_key, read_sidecar
from analysis.run_meta import dataset_commit, update_meta

BRAIN_FILE = "brain.bin"


def zscore_columns(x) -> np.ndarray:
    """z-score each column over rows (ddof=0); zero-variance or all-NaN columns become NaN."""
    x = np.where(np.isfinite(np.asarray(x, dtype=np.float64)), x, np.nan)
    with np.errstate(invalid="ignore", divide="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        mean, std = np.nanmean(x, axis=0), np.nanstd(x, axis=0)
        z = (x - mean) / std
    z[:, ~(std > 0)] = np.nan
    return z


def read_run_timeseries(h5_path, run) -> np.ndarray:
    """The run's (n_TR, n_parcels) array from the subject h5."""
    key = h5_run_key(run.session, run.segment)
    with h5py.File(h5_path, "r") as handle:
        if key not in handle:
            raise ValueError(f"{h5_path}: no run key {key}")
        return np.asarray(handle[key][()], dtype=np.float64)


def build_brain(h5_path, run, run_dir, identity: dict, clip_z=DEFAULT_CLIP_Z) -> dict:
    """Write run_dir/brain.bin and update meta.json; return the brain descriptor.

    Raises ValueError if RepetitionTime is missing or the h5 row count differs from the
    sidecar's volume count.
    """
    n_volumes, repetition_time = read_sidecar(run.bold_json)
    data = read_run_timeseries(h5_path, run)
    if data.shape[0] != n_volumes:
        raise ValueError(f"{run.segment}: h5 has {data.shape[0]} TRs, sidecar {n_volumes}")
    run_dir = Path(run_dir)
    with atomic_output(run_dir / BRAIN_FILE) as tmp:
        descriptor = write_brain(
            tmp, zscore_columns(data), 0.0, repetition_time, clip_z, name=BRAIN_FILE
        )
    source = {
        "h5": str(h5_path),
        "h5_key": h5_run_key(run.session, run.segment),
        "bold_json": str(run.bold_json),
        "commits": {"timeseries": dataset_commit(h5_path), "bids": dataset_commit(run.bold_json)},
    }
    update_meta(run_dir, identity, "brain", descriptor, source)
    return descriptor
