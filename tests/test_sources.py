"""Where the Friends adapter finds its inputs."""

from pathlib import Path

from analysis import dataset


def test_annotation_path_glob_and_absence(tmp_path):
    folder = tmp_path / "annotation_results" / "Speech2Text" / "s1"
    folder.mkdir(parents=True)
    target = folder / "friends_s01e02a_model-AA_desc-wUtter_transcript.json"
    target.write_text("{}")
    assert dataset.annotation_path(tmp_path, "Speech2Text", "s01e02a") == target
    assert dataset.annotation_path(tmp_path, "Speech2Text", "s01e02b") is None
    roots = {"friends_annotations": tmp_path}
    assert dataset.transcript_path(roots, "s01e02a") == target
    assert dataset.gaze_model_path(roots, "s01e02a") is None
    assert dataset.annotations_status(roots, "s01e02a") == "partial"
    assert dataset.annotations_status(roots, "s02e01a") == "no"


def test_stimulus_path_season_without_leading_zero():
    assert dataset.stimulus_path(Path("f"), "s01e02a") == Path(
        "f/bids/stimuli/s1/friends_s01e02a.mkv")
    assert dataset.stimulus_path(Path("."), "s10e02a") == Path(
        "bids/stimuli/s10/friends_s10e02a.mkv")
