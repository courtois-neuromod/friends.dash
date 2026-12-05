"""parcel_labels: the label-value range rule, with a fake Schaefer table (no network)."""

import nibabel
import numpy as np
import pytest

from analysis import parcel_labels as pl

NETWORKS = ["Vis", "SomMot", "DorsAttn", "SalVentAttn", "Limbic", "Cont", "Default"]


def fake_names():
    return [f"7Networks_LH_{NETWORKS[i % 7]}_{i}" for i in range(1000)]


@pytest.fixture
def fake_schaefer(monkeypatch):
    monkeypatch.setattr(pl, "schaefer_names", lambda data_dir: fake_names())


def test_range_rule():
    names = fake_names()
    assert pl.label_row(1, names) == {"atlas_label": 1, "name": names[0], "network": "Vis"}
    assert pl.label_row(1000, names)["name"] == names[999]
    assert pl.label_row(1001, names) == {
        "atlas_label": 1001, "name": "subcortex_Tian_1", "network": "subcortex"}
    assert pl.label_row(1050, names)["name"] == "subcortex_Tian_50"
    assert pl.label_row(1051, names) == {
        "atlas_label": 1051, "name": "cerebellum_Nettekoven_1", "network": "cerebellum"}
    assert pl.label_row(1176, names)["name"] == "cerebellum_Nettekoven_126"


def test_full_table_and_roundtrip(fake_schaefer, tmp_path):
    pl.write_parcel_labels(tmp_path / "labels.tsv", tmp_path)
    table = pl.read_parcel_labels(tmp_path / "labels.tsv")
    assert list(table.columns) == pl.COLUMNS
    assert len(table) == 1178
    assert not list(tmp_path.glob("*.tmp"))


def write_dseg(path, values):
    data = np.zeros((len(values), 1, 1), dtype=np.int32)
    data[:, 0, 0] = values
    nibabel.save(nibabel.Nifti1Image(data, np.eye(4)), str(path))


def test_dseg_counts_checked(fake_schaefer, tmp_path):
    write_dseg(tmp_path / "dseg.nii.gz", [1, 2, 1001, 1051])
    with pytest.raises(ValueError, match="unexpected per-network"):
        pl.build_parcel_labels(tmp_path, tmp_path / "dseg.nii.gz")


def test_dseg_expected_counts_pass(fake_schaefer, tmp_path, monkeypatch):
    values = [1, 2, 3, 1001, 1051]
    write_dseg(tmp_path / "dseg.nii.gz", values)
    monkeypatch.setattr(pl, "check_network_counts", lambda table: None)
    table = pl.build_parcel_labels(tmp_path, tmp_path / "dseg.nii.gz")
    assert list(table["atlas_label"]) == values
    assert list(table["network"]) == ["Vis", "SomMot", "DorsAttn", "subcortex", "cerebellum"]


def test_check_network_counts_accepts_expected():
    import pandas as pd

    rows = [{"atlas_label": 0, "name": "x", "network": n}
            for n, c in pl.EXPECTED_COUNTS.items() for _ in range(c)]
    pl.check_network_counts(pd.DataFrame(rows))
