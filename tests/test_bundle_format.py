import numpy as np
import pytest

from analysis.bundle_format import (
    pack_labels,
    quantize_brain,
    read_brain,
    read_signal_block,
    unpack_labels,
    write_brain,
    write_json,
    write_signal_block,
)


def test_brain_round_trip_within_half_step(tmp_path):
    z = np.random.default_rng(0).uniform(-3.9, 3.9, (7, 5))
    descriptor = write_brain(tmp_path / "brain.bin", z, start_s=0.0, dt_s=1.49)
    back = read_brain(tmp_path / "brain.bin", descriptor)
    assert back.shape == (7, 5)
    assert np.abs(back - z).max() <= descriptor["scale"] / 2 + 1e-6
    assert (tmp_path / "brain.bin").stat().st_size == 35


def test_brain_clipping_and_missing():
    q, scale = quantize_brain(np.array([[10.0, -10.0, np.nan, 0.0]]))
    assert q.tolist() == [[127, -127, -128, 0]]
    assert scale == pytest.approx(4 / 127)


def test_brain_rejects_non_positive_dt(tmp_path):
    with pytest.raises(ValueError):
        write_brain(tmp_path / "b.bin", np.zeros((2, 2)), 0.0, 0.0)


def test_signal_round_trip_and_missing(tmp_path):
    t = np.linspace(0, 1, 200)
    values = np.sin(2 * np.pi * t) * 5 + 100
    values[10:12] = np.nan
    channels = [{"name": "A", "unit": "a.u.", "values": values},
                {"name": "B", "unit": "mm", "values": t, "scale": 1e-4, "offset": 0.0}]
    descriptor = write_signal_block(tmp_path / "s.bin", channels, start_s=-1.0, rate_hz=200.0)
    back = read_signal_block(tmp_path / "s.bin", descriptor)
    assert (tmp_path / "s.bin").stat().st_size == 2 * 200 * 2
    assert np.isnan(back["A"][10:12]).all() and np.isfinite(back["A"][:10]).all()
    step = descriptor["channels"][0]["scale"]
    ok = np.isfinite(values)
    assert np.abs(back["A"][ok] - values[ok]).max() <= step / 2 + 1e-9
    assert np.abs(back["B"] - t).max() <= 0.5e-4 + 1e-9
    assert descriptor["start_s"] == -1.0


def test_signal_constant_channel(tmp_path):
    channels = [{"name": "c", "unit": "a.u.", "values": np.full(10, 3.0)}]
    descriptor = write_signal_block(tmp_path / "s.bin", channels, 0.0, 10.0)
    assert np.allclose(read_signal_block(tmp_path / "s.bin", descriptor)["c"], 3.0)


@pytest.mark.parametrize("index", [-1, 0, 255, 256, 65534])
def test_label_packing(index):
    rgba = pack_labels(np.array([index]))
    v = index + 1
    assert rgba[0].tolist() == [v & 255, v >> 8, 0, 255]
    assert unpack_labels(rgba)[0] == index


def test_label_packing_rejects_overflow():
    with pytest.raises(ValueError):
        pack_labels(np.array([65535]))


def test_write_json_is_stable(tmp_path):
    write_json(tmp_path / "a.json", {"b": 1.0 / 3.0, "a": [1, 2]})
    text = (tmp_path / "a.json").read_text()
    assert text.endswith("\n") and text.index('"a"') < text.index('"b"')
    assert "0.333333333" in text and "0.3333333333" not in text
