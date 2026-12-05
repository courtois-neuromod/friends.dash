from pathlib import Path

from analysis.selection import Run
from analysis.sources import annotation_path, h5_path, physio_paths, video_path


def test_annotation_path_glob_and_absence(tmp_path):
    folder = tmp_path / "annotation_results" / "Speech2Text" / "s1"
    folder.mkdir(parents=True)
    target = folder / "friends_s01e02a_model-AA_desc-wUtter_transcript.json"
    target.write_text("{}")
    assert annotation_path(tmp_path, "Speech2Text", "s01e02a") == target
    assert annotation_path(tmp_path, "Speech2Text", "s01e02b") is None


def test_broken_symlink_is_absent(tmp_path):
    folder = tmp_path / "timeseries" / "timeseries" / "p" / "sub-01"
    folder.mkdir(parents=True)
    (folder / "sub-01_timeseries.h5").symlink_to(tmp_path / "missing")
    assert h5_path(tmp_path, "sub-01", "p") is None


def test_physio_and_video_paths():
    run = Run("sub-01", "ses-001", "s01e02a", 1, "s01e02", "a", Path("x"))
    paths = physio_paths(Path("f"), run)
    assert paths["quality"].name == "sub-01_ses-001_task-s01e02a_desc-quality.json"
    assert video_path(Path("f"), "s01e02a") == Path("f/bids/stimuli/s1/friends_s01e02a.mkv")
