"""Run the node tests of the player's pure JS modules against the fixture ground truth."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from analysis.bundle_format import read_brain, read_signal_block

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "tests" / "fixtures" / "bundle"


def _clean(value):
    return None if value is None or not np.isfinite(value) else float(value)


def _pick_samples(arr, extra=()):
    """A few indices spread over the array, plus the first NaN and the given ones."""
    nan = np.flatnonzero(np.isnan(arr))
    idx = {0, len(arr) // 3, len(arr) // 2, len(arr) - 1, *extra}
    if nan.size:
        idx.update([int(nan[0]), int(nan[-1])])
    return sorted(idx)


def _signal_truth(path, descriptor):
    data = read_signal_block(path, descriptor)
    return {
        name: [{"i": int(i), "value": _clean(values[i])} for i in _pick_samples(values)]
        for name, values in data.items()
    }


def _truth():
    run = BUNDLE / "sub-01" / "s01e01a"
    meta = json.loads((run / "meta.json").read_text())
    z = read_brain(run / "brain.bin", meta["brain"])
    missing_cols = np.flatnonzero(np.isnan(z).any(axis=0))
    parcels = sorted({0, 1, z.shape[1] // 2, z.shape[1] - 1, *map(int, missing_cols)})
    brain = [
        {"i": i, "p": p, "value": _clean(z[i, p])}
        for i in sorted({0, 1, z.shape[0] // 2, z.shape[0] - 1})
        for p in parcels
    ]
    gm_desc = json.loads((BUNDLE / "stim" / "s01e01a" / "gaze_model.json").read_text())
    audio_desc = json.loads((BUNDLE / "stim" / "s01e01a" / "audio_envelope.json").read_text())
    return {
        "brain": brain,
        "physio": _signal_truth(run / "physio.bin", meta["physio"]),
        "gaze": _signal_truth(run / "gaze.bin", meta["gaze"]),
        "gaze_model": _signal_truth(BUNDLE / "stim" / "s01e01a" / "gaze_model.bin", gm_desc),
        "audio_envelope": _signal_truth(
            BUNDLE / "stim" / "s01e01a" / "audio_envelope.bin", audio_desc),
    }


def test_player_js(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    truth = tmp_path / "truth.json"
    truth.write_text(json.dumps(_truth()))
    result = subprocess.run(
        ["node", "--test", *sorted(str(p) for p in (ROOT / "tests" / "js").glob("*.test.mjs"))],
        cwd=ROOT,
        env={**os.environ, "FRIENDS_DASH_TRUTH": str(truth)},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert "skipped 0" in result.stdout
