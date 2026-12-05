import json
from pathlib import Path

import numpy as np
import pytest

from analysis.bundle_format import read_brain, read_signal_block
from analysis.bundle_validate import validate_bundle
from analysis.fixture import MISSING_PARCEL, SQUARE_PARCEL, build_fixture, compare_bundles

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"


def _meta(subject, segment):
    return json.loads((FIXTURE / subject / segment / "meta.json").read_text())


def test_rebuild_is_byte_identical(tmp_path):
    build_fixture(tmp_path / "rebuilt", video_from=FIXTURE)
    assert compare_bundles(tmp_path / "rebuilt", FIXTURE) == []
    assert validate_bundle(tmp_path / "rebuilt") == []


def test_other_seed_differs(tmp_path):
    build_fixture(tmp_path / "rebuilt", seed=1, video_from=FIXTURE)
    assert compare_bundles(tmp_path / "rebuilt", FIXTURE)


@pytest.mark.parametrize("segment,dt_s,n_frames", [("s01e01a", 1.49, 15), ("s02e01a", 2.0, 11)])
def test_brain_ground_truth(segment, dt_s, n_frames):
    brain = _meta("sub-01", segment)["brain"]
    assert (brain["dt_s"], brain["n_frames"]) == (dt_s, n_frames)
    z = read_brain(FIXTURE / "sub-01" / segment / "brain.bin", brain)
    t = np.arange(n_frames) * dt_s
    expected_sign = np.where(np.floor(t / 5.0) % 2 == 0, 1, -1)
    assert (np.sign(z[:, SQUARE_PARCEL]) == expected_sign).all()
    assert np.isnan(z[:, MISSING_PARCEL]).all()
    assert np.isfinite(np.delete(z, MISSING_PARCEL, axis=1)).all()
    assert n_frames * dt_s > 20.0  # the lane runs past the 20 s video on purpose


def test_wave_travels_along_x():
    parcels = json.loads((FIXTURE / "atlas/synthetic/parcels.json").read_text())["parcels"]
    brain = _meta("sub-01", "s01e01a")["brain"]
    z = read_brain(FIXTURE / "sub-01/s01e01a/brain.bin", brain)
    x = np.array([p["centroid_mni"][0] for p in parcels])
    phase = (x - x.min()) / (x.max() - x.min())
    t = np.arange(brain["n_frames"]) * brain["dt_s"]
    expected = 2.0 * np.sin(2 * np.pi * (t[:, None] / 10.0 - phase[None, :]))
    keep = np.ones(len(parcels), bool)
    keep[[SQUARE_PARCEL, MISSING_PARCEL]] = False
    assert np.abs(z[:, keep] - expected[:, keep]).max() < 0.3


def test_physio_ground_truth():
    meta = _meta("sub-01", "s01e01a")["physio"]
    signals = read_signal_block(FIXTURE / "sub-01/s01e01a/physio.bin", meta)
    rate = meta["rate_hz"]
    assert meta["events"]["r_peak"] == [float(k) for k in range(20)]
    ecg_peaks = np.flatnonzero(signals["ECG"] > 0.5) / rate
    assert ecg_peaks.tolist() == meta["events"]["r_peak"]
    ppg_peaks = np.flatnonzero(signals["PPG"] > 0.5) / rate
    assert np.allclose(ppg_peaks, np.array(meta["events"]["r_peak"]) + 0.2)
    assert np.allclose(signals["RSP"][50], 1.0, atol=1e-3)  # 0.25 Hz sine peaks at t = 1 s
    assert all("qc" in channel for channel in meta["channels"])


def test_gaze_ground_truth():
    meta = _meta("sub-01", "s01e01a")["gaze"]
    gaze = read_signal_block(FIXTURE / "sub-01/s01e01a/gaze.bin", meta)
    assert (gaze["x"][0], gaze["y"][0]) == pytest.approx((0.5, 0.2), abs=1e-4)
    quarter = int(1.0 * meta["rate_hz"])  # one turn per 4 s: right of centre at t = 1 s
    assert (gaze["x"][quarter], gaze["y"][quarter]) == pytest.approx((0.8, 0.5), abs=1e-4)
    assert np.isnan(gaze["x"][int(10.1 * meta["rate_hz"])])


def test_hidden_lanes_and_missing_cell():
    index = json.loads((FIXTURE / "index.json").read_text())
    lanes = {(r["subject"], r["segment"]): r["lanes"] for r in index["runs"]}
    assert lanes[("sub-02", "s01e01a")] == {"brain": True, "physio": False, "gaze": False}
    assert lanes[("sub-02", "s02e01a")] == {"brain": True, "physio": True, "gaze": False}
    assert len(lanes) == 4
