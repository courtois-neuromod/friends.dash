import json

import pytest

from analysis.fetch_friends import (
    availability_rows,
    classify_attempts,
    h5_run_key,
    has_physio_entry,
    is_present,
    merge_h5_trs,
    physio_present,
    physio_relpaths,
    read_h5_trs,
    read_tsv,
    remove_link_or_tree,
    split_pending,
    stimuli_estimate,
    stimuli_guard,
    timeseries_present,
    update_runs_h5_trs,
    video_present,
    video_relpath,
    write_availability,
    write_runs_tsv,
)
from analysis.selection import discover_runs

SEGMENTS = [("sub-01", "ses-001", "s01e01a"), ("sub-02", "ses-001", "s01e01a"),
            ("sub-01", "ses-002", "s02e03b")]
TRACKS = ["manual_segmentation", "DeepgazeMr"]


@pytest.fixture
def friends_root(tmp_path):
    for subject, session, segment in SEGMENTS:
        func_dir = tmp_path / "bids" / subject / session / "func"
        func_dir.mkdir(parents=True, exist_ok=True)
        sidecar = {"RepetitionTime": 1.49, "dcmmeta_shape": [64, 64, 40, 590]}
        (func_dir / f"{subject}_{session}_task-{segment}_bold.json").write_text(json.dumps(sidecar))
    return tmp_path


@pytest.fixture
def runs(friends_root):
    return discover_runs(friends_root, range(1, 7))


def broken_link(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(path.parent / "missing-annex-object")
    return path


def test_runs_tsv_columns_and_values(runs, tmp_path):
    target = tmp_path / "out" / "runs.tsv"
    assert write_runs_tsv(target, runs) == 3
    rows = read_tsv(target)
    assert list(rows[0]) == ["subject", "session", "segment", "season",
                             "bold_volumes", "repetition_time", "h5_trs"]
    assert rows[0] == {"subject": "sub-01", "session": "ses-001", "segment": "s01e01a",
                       "season": "1", "bold_volumes": "590", "repetition_time": "1.49",
                       "h5_trs": ""}


def test_runs_tsv_rejects_sidecar_without_shape(friends_root):
    sidecar = next((friends_root / "bids").rglob("*_bold.json"))
    sidecar.write_text("{}")
    with pytest.raises(ValueError, match="dcmmeta_shape"):
        write_runs_tsv(friends_root / "runs.tsv", discover_runs(friends_root, [1, 2]))


def test_broken_symlink_is_absent(tmp_path):
    link = broken_link(tmp_path / "annex" / "file.h5")
    assert link.is_symlink() and not is_present(link)
    real = tmp_path / "real.h5"
    real.write_text("x")
    assert is_present(real)


def test_lane_presence(friends_root, runs):
    parcellation_dir = friends_root / "timeseries/timeseries/cneuromod2026/sub-01"
    parcellation_dir.mkdir(parents=True)
    (parcellation_dir / "sub-01_timeseries.h5").write_text("x")
    broken_link(friends_root / "timeseries/timeseries/cneuromod2026/sub-02/sub-02_timeseries.h5")
    assert timeseries_present(friends_root, "sub-01", "cneuromod2026")
    assert not timeseries_present(friends_root, "sub-02", "cneuromod2026")
    assert not timeseries_present(friends_root, "sub-03", "cneuromod2026")

    func_dir = friends_root / "physprep/sub-01/ses-001/func"
    func_dir.mkdir(parents=True)
    stem = "sub-01_ses-001_task-s01e01a"
    (func_dir / f"{stem}_desc-preproc_physio.tsv.gz").write_text("x")
    broken_link(func_dir / f"{stem}_desc-physio_events.tsv")
    assert not physio_present(friends_root, runs[0])
    (func_dir / f"{stem}_desc-physio_events.tsv").unlink()
    (func_dir / f"{stem}_desc-physio_events.tsv").write_text("x")
    assert physio_present(friends_root, runs[0])

    video = friends_root / "bids/stimuli/s1/friends_s01e01a.mkv"
    broken_link(video)
    assert not video_present(friends_root, "s01e01a")


def test_availability_annotations_only(runs, tmp_path):
    root = tmp_path / "annotations"
    (root / "annotation_results/manual_segmentation/s1").mkdir(parents=True)
    (root / "annotation_results/manual_segmentation/s1/friends_s01e01a_seg.json").write_text("{}")
    rows = availability_rows(runs, root, TRACKS)
    by_segment = {row["segment"]: row for row in rows}
    assert by_segment["s01e01a"]["n_runs"] == 2
    assert by_segment["s01e01a"]["annotations"] == "partial"
    assert by_segment["s02e03b"]["annotations"] == "no"
    assert by_segment["s01e01a"]["timeseries"] == "unknown"
    target = tmp_path / "availability.tsv"
    write_availability(target, rows)
    assert read_tsv(target)[0]["segment"] == "s01e01a"


def test_availability_all_lanes(friends_root, runs, tmp_path):
    rows = availability_rows(runs, tmp_path / "none", TRACKS, friends_root, "cneuromod2026")
    assert {row["timeseries"] for row in rows} == {"no"}
    assert {row["video"] for row in rows} == {"no"}


def test_remove_symlink_does_not_follow(tmp_path):
    target = tmp_path / "shared"
    target.mkdir()
    (target / "keep.txt").write_text("x")
    link = tmp_path / "link"
    link.symlink_to(target)
    assert remove_link_or_tree(link) == "unlinked"
    assert (target / "keep.txt").exists() and not link.is_symlink()
    assert remove_link_or_tree(link) == "absent"


def test_remove_real_directory_needs_clone_flag(tmp_path):
    folder = tmp_path / "clone"
    folder.mkdir()
    with pytest.raises(RuntimeError):
        remove_link_or_tree(folder)
    assert remove_link_or_tree(folder, is_clone=True) == "removed"


def test_video_relpath_season_without_leading_zero():
    assert video_relpath("friends", "s01e02a") == "friends/bids/stimuli/s1/friends_s01e02a.mkv"
    assert video_relpath("friends", "s06e24b") == "friends/bids/stimuli/s6/friends_s06e24b.mkv"


def test_physio_relpaths(runs):
    assert physio_relpaths("friends", runs[0]) == [
        "friends/physprep/sub-01/ses-001/func/sub-01_ses-001_task-s01e01a_desc-preproc_physio.tsv.gz",
        "friends/physprep/sub-01/ses-001/func/sub-01_ses-001_task-s01e01a_desc-physio_events.tsv",
    ]


def test_physio_entry_distinguishes_unretrieved_from_absent(tmp_path, runs):
    paths = physio_relpaths("friends", runs[0])
    assert not has_physio_entry(tmp_path, paths)
    for path in paths:
        broken_link(tmp_path / path)
    assert has_physio_entry(tmp_path, paths)


def test_stimuli_estimate_and_guard():
    segments = ["s01e01a", "s01e01b"]
    assert stimuli_estimate(segments) == (2, 1.16)
    message = stimuli_guard(segments, None, None, False)
    assert "2 segments" in message and "1 GB" in message and "--all" in message
    assert stimuli_guard(segments, "1", None, False) is None
    assert stimuli_guard(segments, None, "s01e01a", False) is None
    assert stimuli_guard(segments, None, None, True) is None


def test_split_pending_and_classify(tmp_path):
    (tmp_path / "here").write_text("x")
    broken_link(tmp_path / "gone")
    present, attempt, skipped = split_pending(tmp_path, ["here", "gone", "other"], {"other"})
    assert (present, attempt, skipped) == (["here"], ["gone"], ["other"])
    (tmp_path / "gone").unlink()
    (tmp_path / "gone").write_text("x")
    assert classify_attempts(tmp_path, ["gone", "missing"]) == ({"gone"}, {"missing"})


def make_h5(path, shapes):
    import h5py

    path.parent.mkdir(parents=True, exist_ok=True)
    with h5py.File(path, "w") as handle:
        for (session, segment), n_trs in shapes.items():
            handle.create_dataset(h5_run_key(session, segment), data=[[0.0] * 3] * n_trs)


def test_read_and_merge_h5_trs(tmp_path):
    h5_path = tmp_path / "sub-01.h5"
    make_h5(h5_path, {("ses-001", "s01e01a"): 590})
    rows = [
        {"subject": "sub-01", "session": "ses-001", "segment": "s01e01a", "h5_trs": ""},
        {"subject": "sub-01", "session": "ses-002", "segment": "s02e03b", "h5_trs": ""},
        {"subject": "sub-02", "session": "ses-001", "segment": "s01e01a", "h5_trs": ""},
    ]
    trs = read_h5_trs(h5_path, rows[:2])
    assert trs == {("ses-001", "s01e01a"): 590}
    merged = merge_h5_trs(rows, {"sub-01": trs})
    assert [row["h5_trs"] for row in merged] == [590, "", ""]
    assert rows[0]["h5_trs"] == ""  # inputs are not mutated


def test_update_runs_h5_trs_only_for_present_subjects(friends_root, runs, tmp_path):
    runs_tsv = tmp_path / "runs.tsv"
    write_runs_tsv(runs_tsv, runs)
    folder = friends_root / "timeseries/timeseries/cneuromod2026"
    make_h5(folder / "sub-01/sub-01_timeseries.h5", {("ses-001", "s01e01a"): 590})
    broken_link(folder / "sub-02/sub-02_timeseries.h5")
    summary = update_runs_h5_trs(runs_tsv, friends_root, "cneuromod2026")
    assert summary == {"sub-01": (2, 1, 0)}
    by_run = {(r["subject"], r["segment"]): r["h5_trs"] for r in read_tsv(runs_tsv)}
    assert by_run == {("sub-01", "s01e01a"): "590", ("sub-01", "s02e03b"): "",
                      ("sub-02", "s01e01a"): ""}
