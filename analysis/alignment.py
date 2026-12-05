"""Check that video time t=0 coincides with the first BOLD volume (a report, not bundle data).

Method: a speech regressor (word boxcar convolved with an HRF) is correlated, over a range of
time shifts, with the mean of the parcels that respond most to speech. The shift maximising
the correlation is the run's `best_lag_s`.

Sign convention: the regressor of volume i is evaluated at video time `(i + 0.5) * tr - lag_s`.
So `best_lag_s > 0` means the BOLD at scan time t reflects speech heard at video time t - lag:
the video started `lag` seconds AFTER the first volume (the brain responds later than
t_video = t_bold assumes). `best_lag_s < 0` means the video started before the first volume.
"""

import gzip
import json
from pathlib import Path

import numpy as np
from scipy.stats import gamma

from analysis.bundle_paths import atomic_output
from analysis.fetch_friends import h5_run_key, read_sidecar, write_tsv

COLUMNS = [
    "subject", "session", "segment", "tr", "n_volumes", "bold_s", "video_s", "physio_s",
    "dur_bold_video_s", "dur_physio_bold_s", "best_lag_s", "peak_r", "status", "flags",
]
DEFAULT_CONFIG = {"max_lag_tr": 1.0, "min_peak_r": 0.3, "max_duration_gap_tr": 2.0}
DEFAULT_LAGS = np.arange(-8, 8.001, 0.25)
PHYSIO_TOLERANCE_S = 1.0


def hrf(dt: float, duration: float = 32.0) -> np.ndarray:
    """SPM canonical double-gamma HRF sampled every `dt` s (peak ~5 s, undershoot ~15 s)."""
    t = np.arange(0, duration, dt)
    kernel = gamma.pdf(t, 6) - gamma.pdf(t, 16) / 6
    return kernel / kernel.sum()


def speech_regressor(word_intervals, n_volumes, tr, lag_s, dt=0.05) -> np.ndarray:
    """HRF-convolved word boxcar sampled at video times `(i + 0.5) * tr - lag_s`, i < n_volumes."""
    intervals = np.asarray(word_intervals, dtype=float).reshape(-1, 2)
    end = max(intervals.max() if len(intervals) else 0, n_volumes * tr + abs(lag_s)) + 40
    boxcar = np.zeros(int(end / dt) + 1)
    for start, stop in intervals:
        boxcar[int(round(start / dt)):max(int(round(stop / dt)), int(round(start / dt)) + 1)] = 1
    smooth = np.convolve(boxcar, hrf(dt))[: len(boxcar)]
    times = (np.arange(n_volumes) + 0.5) * tr - lag_s
    return np.interp(times, np.arange(len(smooth)) * dt, smooth, left=0.0, right=0.0)


def _zscore(values: np.ndarray, axis: int = 0) -> np.ndarray:
    std = values.std(axis=axis, keepdims=True)
    return (values - values.mean(axis=axis, keepdims=True)) / np.where(std > 0, std, 1.0)


def _correlations(zscored: np.ndarray, regressor: np.ndarray) -> np.ndarray:
    """Correlation of each column of z-scored data (time x k) with a regressor."""
    return _zscore(regressor) @ zscored / len(regressor)


def lag_scan(timeseries, word_intervals, tr, lags=DEFAULT_LAGS, n_best=30) -> dict:
    """Correlation of the speech regressor with the best parcels, for each lag.

    The `n_best` parcels are those with the highest correlation at any lag (not at lag 0,
    which would bias the result towards 0).
    """
    data = _zscore(np.asarray(timeseries, dtype=float))
    regressors = [speech_regressor(word_intervals, len(data), tr, lag) for lag in lags]
    per_parcel = np.array([_correlations(data, regressor) for regressor in regressors])
    best_parcels = np.argsort(per_parcel.max(axis=0))[-n_best:]
    mean_series = data[:, best_parcels].mean(axis=1, keepdims=True)
    r_curve = np.array([_correlations(mean_series, reg)[0] for reg in regressors])
    best = int(np.argmax(r_curve))
    return {"best_lag_s": float(lags[best]), "peak_r": float(r_curve[best]),
            "lags": np.asarray(lags), "r_curve": r_curve}


def read_word_intervals(transcript_path: Path) -> np.ndarray:
    """(n, 2) array of word (start, end) seconds from a Speech2Text transcript json."""
    transcript = json.loads(Path(transcript_path).read_text())
    words = transcript.get("words") or [
        word for sentence in transcript.get("sentences", []) for word in sentence["words"]
    ]
    return np.array([(w["start"], w["end"]) for w in words], dtype=float).reshape(-1, 2)


def physio_duration(physio_tsv_gz: Path, rate_hz: float = 1000.0) -> tuple[int, float]:
    """(n_samples, rate_hz) of a physprep tsv.gz (rows counted, header excluded).

    The rate comes from the `*_desc-preproc_physio.json` sidecar when present, else
    `rate_hz`. Physprep files have no such sidecar in the Friends dataset at the time of writing.
    """
    path = Path(physio_tsv_gz)
    sidecar = path.with_name(path.name.replace(".tsv.gz", ".json"))
    if sidecar.exists():
        rate_hz = float(json.loads(sidecar.read_text())["SamplingFrequency"])
    with gzip.open(path, "rt") as handle:
        n_lines = sum(1 for _ in handle)
    return n_lines - 1, rate_hz


def _flags(n_volumes, tr, video_s, physio_s, best_lag_s, peak_r, cfg) -> tuple[str, list[str]]:
    flags = []
    if video_s is not None and abs(n_volumes * tr - video_s) > cfg["max_duration_gap_tr"] * tr:
        flags.append("bold_video_gap")
    if physio_s is not None and abs(physio_s - (n_volumes - 1) * tr) > PHYSIO_TOLERANCE_S:
        flags.append("physio_gap")
    if peak_r < cfg["min_peak_r"]:
        return "inconclusive", flags
    if abs(best_lag_s) > cfg["max_lag_tr"] * tr:
        flags.append("lag")
    return ("flagged" if flags else "ok"), flags


def run_alignment(run, h5_path, transcript_path, video_duration_s=None, physio_n_samples=None,
                  physio_rate_hz=None, cfg=None) -> dict:
    """One report row for a run (see COLUMNS); empty string for unavailable measures."""
    import h5py

    cfg = {**DEFAULT_CONFIG, **(cfg or {})}
    n_volumes, tr = read_sidecar(run.bold_json)
    with h5py.File(h5_path, "r") as handle:
        timeseries = handle[h5_run_key(run.session, run.segment)][()]
    scan = lag_scan(timeseries, read_word_intervals(transcript_path), tr)
    physio_s = (physio_n_samples / physio_rate_hz
                if physio_n_samples is not None and physio_rate_hz else None)
    status, flags = _flags(len(timeseries), tr, video_duration_s, physio_s,
                           scan["best_lag_s"], scan["peak_r"], cfg)
    blank = lambda value, digits: "" if value is None else round(value, digits)  # noqa: E731
    return {
        "subject": run.subject, "session": run.session, "segment": run.segment, "tr": tr,
        "n_volumes": n_volumes, "bold_s": round(n_volumes * tr, 3),
        "video_s": blank(video_duration_s, 3), "physio_s": blank(physio_s, 3),
        "dur_bold_video_s": blank(None if video_duration_s is None
                                  else n_volumes * tr - video_duration_s, 3),
        "dur_physio_bold_s": blank(None if physio_s is None
                                   else physio_s - (n_volumes - 1) * tr, 3),
        "best_lag_s": scan["best_lag_s"], "peak_r": round(scan["peak_r"], 4),
        "status": status, "flags": ";".join(flags),
    }


def write_alignment(rows: list[dict], path: Path) -> None:
    """Write the report atomically with the fixed column order."""
    with atomic_output(path) as tmp:
        write_tsv(tmp, COLUMNS, rows)


def summarize(rows: list[dict]) -> str:
    """One line per status: `ok: 12`."""
    counts = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return "\n".join(f"{status}: {counts[status]}" for status in sorted(counts))
