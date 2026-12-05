
import numpy as np

from analysis import alignment
from analysis.alignment import (
    _flags,
    hrf,
    lag_scan,
    speech_regressor,
    summarize,
    write_alignment,
)

TR = 1.49
N_VOLUMES = 400


def _words(rng, duration=600.0):
    starts = np.sort(rng.uniform(0, duration, 600))
    return np.column_stack([starts, starts + rng.uniform(0.1, 0.4, len(starts))])


def _run(rng, true_lag, noise_only=False):
    words = _words(rng)
    signal = speech_regressor(words, N_VOLUMES, TR, true_lag)
    data = rng.normal(size=(N_VOLUMES, 240))
    if not noise_only:
        data[:, :40] += 3 * signal[:, None] / signal.std()
    return data, words


def test_hrf_peaks_around_five_seconds():
    kernel = hrf(0.05)
    assert 4.5 <= np.argmax(kernel) * 0.05 <= 6.5


def test_lag_scan_recovers_known_shift():
    data, words = _run(np.random.default_rng(0), 1.5)
    result = lag_scan(data, words, TR)
    assert abs(result["best_lag_s"] - 1.5) <= 0.25
    assert result["peak_r"] > 0.6
    assert len(result["r_curve"]) == len(result["lags"])


def test_lag_scan_zero_shift():
    data, words = _run(np.random.default_rng(1), 0.0)
    assert abs(lag_scan(data, words, TR)["best_lag_s"]) <= 0.25


def test_noise_run_is_inconclusive():
    data, words = _run(np.random.default_rng(2), 0.0, noise_only=True)
    peak_r = lag_scan(data, words, TR)["peak_r"]
    status, _ = _flags(N_VOLUMES, TR, None, None, 5.0, peak_r, alignment.DEFAULT_CONFIG)
    assert status == "inconclusive"


def test_flags_duration_gaps_and_lag():
    cfg = alignment.DEFAULT_CONFIG
    bold_s = N_VOLUMES * TR
    assert _flags(N_VOLUMES, TR, bold_s, (N_VOLUMES - 1) * TR, 0.0, 0.7, cfg) == ("ok", [])
    status, flags = _flags(N_VOLUMES, TR, bold_s + 4 * TR, None, 0.0, 0.7, cfg)
    assert (status, flags) == ("flagged", ["bold_video_gap"])
    status, flags = _flags(N_VOLUMES, TR, bold_s, (N_VOLUMES - 1) * TR + 3, 2.0, 0.7, cfg)
    assert status == "flagged" and flags == ["physio_gap", "lag"]


def test_write_and_summarize(tmp_path):
    rows = [dict.fromkeys(alignment.COLUMNS, "") | {"status": s} for s in ("ok", "ok", "flagged")]
    write_alignment(rows, tmp_path / "out" / "alignment.tsv")
    header = (tmp_path / "out" / "alignment.tsv").read_text().splitlines()[0]
    assert header.split("\t") == alignment.COLUMNS
    assert summarize(rows) == "flagged: 1\nok: 2"


def test_read_word_intervals_and_physio_duration(tmp_path):
    import gzip
    import json
    transcript = tmp_path / "t.json"
    transcript.write_text(json.dumps({"words": [{"word": "a", "start": 1, "end": 2}]}))
    assert alignment.read_word_intervals(transcript).tolist() == [[1.0, 2.0]]
    tsv = tmp_path / "x_physio.tsv.gz"
    with gzip.open(tsv, "wt") as handle:
        handle.write("a\tb\n" + "1\t2\n" * 10)
    assert alignment.physio_duration(tsv) == (10, 1000.0)


def test_sign_video_started_after_first_volume():
    """Speech at video time w reaches the scanner at w + 2 s: best_lag_s must be +2."""
    rng = np.random.default_rng(3)
    words = _words(rng)
    delayed = speech_regressor(words + 2.0, N_VOLUMES, TR, 0.0)  # scanner clock, no lag
    data = rng.normal(size=(N_VOLUMES, 240))
    data[:, :40] += 3 * delayed[:, None] / delayed.std()
    assert abs(lag_scan(data, words, TR)["best_lag_s"] - 2.0) <= 0.25
