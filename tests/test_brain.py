import json
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from analysis.brain import build_brain, zscore_columns
from analysis.bundle_format import read_brain

IDENTITY = {"subject": "sub-01", "segment": "s01e01a", "run": "s01e01a", "session": "ses-001"}


def make_inputs(tmp_path, data, n_volumes=None, tr=1.49):
    sidecar = {"dcmmeta_shape": [2, 2, 2, n_volumes or len(data)]}
    if tr is not None:
        sidecar["RepetitionTime"] = tr
    bold_json = tmp_path / "bold.json"
    bold_json.write_text(json.dumps(sidecar))
    h5_file = tmp_path / "ts.h5"
    with h5py.File(h5_file, "w") as handle:
        handle["ses-001/ses-001_task-s01e01a_timeseries"] = data
    run = SimpleNamespace(session="ses-001", segment="s01e01a", bold_json=bold_json)
    return h5_file, run


def test_zscore_columns_and_degenerate():
    x = np.random.default_rng(0).normal(5, 3, (50, 3))
    x[:, 1] = 7.0
    x[:, 2] = np.nan
    z = zscore_columns(x)
    assert abs(z[:, 0].mean()) < 1e-12 and z[:, 0].std() == pytest.approx(1)
    assert np.isnan(z[:, 1]).all() and np.isnan(z[:, 2]).all()


def test_round_trip(tmp_path):
    data = np.random.default_rng(1).normal(size=(40, 4))
    data[:, 3] = 2.0
    h5_file, run = make_inputs(tmp_path, data)
    out = tmp_path / "out"
    descriptor = build_brain(h5_file, run, out, IDENTITY)
    assert descriptor["dt_s"] == 1.49 and descriptor["n_frames"] == 40
    decoded = read_brain(out / "brain.bin", descriptor)
    assert np.isnan(decoded[:, 3]).all()
    expected = np.clip(zscore_columns(data)[:, :3], -4, 4)
    assert np.abs(decoded[:, :3] - expected).max() <= descriptor["scale"] / 2 + 1e-6
    meta = json.loads((out / "meta.json").read_text())
    assert meta["brain"]["file"] == "brain.bin" and "h5_key" in meta["source"]["brain"]
    assert not (out / "brain.bin.tmp").exists()


def test_tr_mismatch_raises(tmp_path):
    h5_file, run = make_inputs(tmp_path, np.zeros((10, 2)), n_volumes=11)
    with pytest.raises(ValueError):
        build_brain(h5_file, run, tmp_path / "out", IDENTITY)


def test_missing_repetition_time_raises(tmp_path):
    h5_file, run = make_inputs(tmp_path, np.zeros((10, 2)), tr=None)
    with pytest.raises(ValueError):
        build_brain(h5_file, run, tmp_path / "out", IDENTITY)
