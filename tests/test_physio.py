import gzip
import json

import numpy as np
import pandas as pd

from analysis.bundle_format import read_signal_block
from analysis.physio import build_physio, channel_qc, downsample, select_events

IDENTITY = {"subject": "sub-01", "segment": "s01e01a", "run": "s01e01a", "session": "ses-001"}


def test_downsample_keeps_phase():
    t = np.arange(20000) / 1000
    out = downsample(np.sin(2 * np.pi * 5 * t), 1000, 50)
    assert len(out) == 1000
    t_out = np.arange(1000) / 50
    inner = slice(50, -50)
    assert np.abs(out - np.sin(2 * np.pi * 5 * t_out))[inner].max() < 0.01


def test_select_events_prefers_corrected_and_clips():
    events = pd.DataFrame({
        "onset": [1.0, 2.0, 3.0, 1.5, 50.0, 4.0],
        "trial_type": ["r_peak", "r_peak", "r_peak_corrected", "systolic_peak",
                       "systolic_peak", "r_peak_corrected"],
    })
    out = select_events(events, (0.0, 10.0))
    assert out["r_peak"] == [3.0, 4.0]
    assert out["systolic_peak"] == [1.5]
    assert out["scr_onset"] == []


def test_channel_qc_mapping():
    quality = {"ECG": {"PercentageValid": 0.85, "QualityAssessment": "Fail"}}
    assert channel_qc(quality, "ECG") == {"percent_valid": 85.0, "pass": False}
    assert channel_qc(quality, "PPG") == {"percent_valid": None, "pass": None}
    assert channel_qc(None, "PPG") == {"percent_valid": None, "pass": None}


def test_build_physio(tmp_path):
    n = 4000
    t = np.arange(n) / 1000
    frame = pd.DataFrame({"PPG": np.sin(t), "ECG": np.cos(t), "RSP": t, "EDA": 1 + 0 * t,
                          "EDATonic": t})
    with gzip.open(tmp_path / "p.tsv.gz", "wt") as handle:
        frame.to_csv(handle, sep="\t", index=False)
    pd.DataFrame({"onset": [0.5, 9.0], "duration": 0, "trial_type": "r_peak",
                  "channel": "ECG"}).to_csv(tmp_path / "e.tsv", sep="\t", index=False)
    (tmp_path / "q.json").write_text(
        json.dumps({"PPG": {"PercentageValid": 1.0, "QualityAssessment": "Pass"}}))
    paths = {"physio": tmp_path / "p.tsv.gz", "events": tmp_path / "e.tsv",
             "quality": tmp_path / "q.json"}
    out = tmp_path / "out"
    descriptor = build_physio(paths, out, IDENTITY)
    assert descriptor["n_samples"] == 200 and descriptor["rate_hz"] == 50
    assert [c["name"] for c in descriptor["channels"]] == ["PPG", "ECG", "RSP", "EDA"]
    assert descriptor["events"]["r_peak"] == [0.5]
    decoded = read_signal_block(out / "physio.bin", descriptor)
    assert abs(decoded["PPG"][100] - np.sin(2.0)) < 0.01
    assert json.loads((out / "meta.json").read_text())["physio"]["file"] == "physio.bin"
