import json

import pytest
from cndash.lanes.events import build_events

from analysis import dataset

SEGMENT = "s01e02a"


def _put(root, track, name, text):
    folder = root / "annotation_results" / track / "s1"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text)


@pytest.fixture
def root(tmp_path):
    cols = "scene\tonset\toffset\tloc_apt1_Mon_Rach\tloc_coffeeshop\tloc_other"
    _put(tmp_path, "manual_segmentation", f"friends_{SEGMENT}_manualseg.tsv",
         f"{cols}\n1\t0.0\t4.0\tFalse\tTrue\tFalse\n1\t4.0\t6.0\tFalse\tFalse\tFalse\n"
         f"2\t6.0\t9.0\tFalse\tFalse\tFalse\n3\t9.0\t20.0\tTrue\tFalse\tFalse\n"
         f"4\t25.0\t30.0\tFalse\tFalse\tFalse\n")
    _put(tmp_path, "TSVpyscene", f"friends_{SEGMENT}_pyscene.tsv",
         "onset\tduration\tonset_frame\n0.000\t3.0\t1\n3.000\t4.0\t90\n7.000\t5.0\t210\n")
    sentences = [{"text": " Hi there. ", "start": 1.0, "end": 2.5,
                  "words": [{"word": "Hi", "start": 1.0, "end": 1.4},
                            {"word": " there.", "start": 1.6, "end": 2.5}]},
                 {"text": "Late now", "start": 9.5, "end": 12.0,
                  "words": [{"word": "Late", "start": 9.5, "end": 10.5},
                            {"word": "now", "start": 11.0, "end": 12.0}]}]
    _put(tmp_path, "Speech2Text", f"friends_{SEGMENT}_model-AA_transcript.json",
         json.dumps({"sentences": sentences}))
    return {"friends_annotations": tmp_path}


def _events(roots, duration_s, tracks=("scenes", "shots", "speech")):
    return build_events(dataset, roots, SEGMENT, duration_s, tracks)


def test_scenes_merge_rows_and_label_location(root):
    events, skipped = _events(root, 10.0, tracks=("scenes",))
    scenes = events["tracks"][0]
    assert scenes["label"] == "Scenes" and scenes["kind"] == "interval" and not skipped
    assert [e["label"] for e in scenes["events"]] == [
        "Scene 1 · coffee shop", "Scene 2", "Scene 3 · apartment (Monica & Rachel)"]
    assert scenes["events"][0]["duration_s"] == 6.0


def test_clipping_truncates_and_drops(root):
    events, _ = _events(root, 10.0)
    scenes = events["tracks"][0]["events"]
    assert scenes[-1]["onset_s"] == 9.0 and scenes[-1]["duration_s"] == 1.0
    speech = events["tracks"][2]["events"]
    assert speech[-1]["duration_s"] == pytest.approx(0.5)
    assert events["duration_s"] == 10.0


def test_shot_at_zero_dropped(root):
    events, _ = _events(root, 100.0, tracks=("shots",))
    shots = events["tracks"][0]
    assert shots["kind"] == "point" and shots["label"] == "Shot cuts"
    assert [e["onset_s"] for e in shots["events"]] == [3.0, 7.0]
    assert all(e["duration_s"] == 0 and e["label"] == "cut" for e in shots["events"])


def test_speech_text_stripped_and_sorted(root):
    events, _ = _events(root, 100.0, tracks=("speech",))
    assert [e["label"] for e in events["tracks"][0]["events"]] == ["Hi there.", "Late now"]


def test_speech_words_read_and_clamped(root):
    events, _ = _events(root, 10.0, tracks=("speech",))
    first, late = events["tracks"][0]["events"]
    assert first["words"] == [{"onset_s": 1.0, "duration_s": pytest.approx(0.4), "text": "Hi"},
                              {"onset_s": 1.6, "duration_s": pytest.approx(0.9),
                               "text": "there."}]
    # cut at 10 s: "Late" truncated, "now" (11 to 12 s) kept at the end with duration 0
    assert [(w["text"], w["onset_s"], w["duration_s"]) for w in late["words"]] == [
        ("Late", 9.5, 0.5), ("now", 10.0, 0.0)]


def test_missing_track_is_skipped(tmp_path):
    events, skipped = _events({"friends_annotations": tmp_path}, 10.0)
    assert events["tracks"] == [] and skipped == ["scenes", "shots", "speech"]
