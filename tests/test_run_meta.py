import json

from analysis.run_meta import dataset_commit, lane_built, remove_lane, update_meta

IDENTITY = {"subject": "sub-01", "segment": "s01e01a", "run": "s01e01a", "session": "ses-001"}


def test_update_twice_keeps_both_lanes(tmp_path):
    update_meta(tmp_path, IDENTITY, "brain", {"file": "brain.bin"}, {"h5": "a"})
    update_meta(tmp_path, IDENTITY, "physio", {"file": "physio.bin"}, {"physio": "b"})
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["brain"] == {"file": "brain.bin"} and meta["physio"] == {"file": "physio.bin"}
    assert meta["source"] == {"brain": {"h5": "a"}, "physio": {"physio": "b"}}
    assert meta["subject"] == "sub-01" and meta["session"] == "ses-001"


def test_lane_built_needs_file_and_key(tmp_path):
    assert not lane_built(tmp_path, "brain", "brain.bin")
    update_meta(tmp_path, IDENTITY, "brain", {}, {})
    assert not lane_built(tmp_path, "brain", "brain.bin")
    (tmp_path / "brain.bin").write_bytes(b"x")
    assert lane_built(tmp_path, "brain", "brain.bin")


def test_remove_lane_keeps_other_then_cleans_up(tmp_path):
    run = tmp_path / "run"
    update_meta(run, IDENTITY, "brain", {}, {"x": 1})
    update_meta(run, IDENTITY, "physio", {}, {"y": 2})
    (run / "brain.bin").write_bytes(b"x")
    (run / "physio.bin").write_bytes(b"y")
    remove_lane(run, "brain", "brain.bin")
    meta = json.loads((run / "meta.json").read_text())
    assert "brain" not in meta and "brain" not in meta["source"] and "physio" in meta
    assert not (run / "brain.bin").exists()
    remove_lane(run, "physio", "physio.bin")
    assert not run.exists()


def test_dataset_commit_none_outside_repo(tmp_path):
    assert dataset_commit(tmp_path / "nothing.txt") is None
