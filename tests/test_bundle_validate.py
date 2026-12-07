import json
import shutil
from pathlib import Path

import pytest

from analysis.bundle_validate import validate_bundle

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"


@pytest.fixture
def copy(tmp_path):
    target = tmp_path / "bundle"
    shutil.copytree(FIXTURE, target)
    return target


def _edit_json(path, change):
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))


def test_committed_fixture_is_valid():
    assert validate_bundle(FIXTURE) == []


def test_truncated_bin(copy):
    path = copy / "sub-01" / "s01e01a" / "brain.bin"
    path.write_bytes(path.read_bytes()[:-1])
    assert any("brain" in p for p in validate_bundle(copy))


def test_missing_video(copy):
    (copy / "stim" / "s01e01a" / "video.mp4").unlink()
    assert any("video.mp4" in p for p in validate_bundle(copy))


def test_wrong_lanes_flag(copy):
    def change(index):
        index["runs"][0]["lanes"]["gaze"] = False

    _edit_json(copy / "index.json", change)
    assert any("lanes.gaze" in p for p in validate_bundle(copy))


def test_label_out_of_range(copy):
    def change(parcels):
        parcels["parcels"].pop()

    _edit_json(copy / "atlas" / "synthetic" / "parcels.json", change)
    assert validate_bundle(copy)


def test_bad_version(copy):
    def change(index):
        index["format_version"] = "9.9.9"

    _edit_json(copy / "index.json", change)
    assert any("format_version" in p for p in validate_bundle(copy))


@pytest.mark.parametrize("value", [None, 0, -1.5])
def test_missing_or_bad_dt(copy, value):
    def change(meta):
        if value is None:
            del meta["brain"]["dt_s"]
        else:
            meta["brain"]["dt_s"] = value

    _edit_json(copy / "sub-01" / "s01e01a" / "meta.json", change)
    assert validate_bundle(copy)


def test_url_rejected(copy):
    def change(meta):
        meta["source"]["url"] = "https://example.org/x"

    _edit_json(copy / "sub-01" / "s01e01a" / "meta.json", change)
    assert any("http" in p for p in validate_bundle(copy))


def test_unsorted_events(copy):
    def change(meta):
        meta["physio"]["events"]["r_peak"].reverse()

    _edit_json(copy / "sub-01" / "s01e01a" / "meta.json", change)
    assert any("not sorted" in p for p in validate_bundle(copy))


EVENTS_JSON = Path("stim") / "s01e01a" / "events.json"


def _speech(events):
    return next(t for t in events["tracks"] if t["id"] == "speech")["events"]


def test_fixture_has_words_and_a_sentence_without():
    events = json.loads((FIXTURE / EVENTS_JSON).read_text())
    assert [("words" in e) for e in _speech(events)] == [True, True, False, True]


@pytest.mark.parametrize("tamper,expected", [
    (lambda ws: ws.reverse(), "not sorted"),
    (lambda ws: ws[0].pop("text"), "missing key 'text'"),
    (lambda ws: ws[0].update(duration_s=-1), "finite"),
    (lambda ws: ws[0].update(onset_s=None), "finite"),
    (lambda ws: ws[-1].update(duration_s=50), "ends after the lane"),
])
def test_bad_words(copy, tamper, expected):
    _edit_json(copy / EVENTS_JSON, lambda events: tamper(_speech(events)[0]["words"]))
    assert any(expected in p for p in validate_bundle(copy))


def test_words_must_be_a_list(copy):
    _edit_json(copy / EVENTS_JSON, lambda events: _speech(events)[0].update(words="one two"))
    assert any("words must be a list" in p for p in validate_bundle(copy))


GAZE_MODEL_JSON = Path("stim") / "s01e01a" / "gaze_model.json"


def test_fixture_has_gaze_model():
    index = json.loads((FIXTURE / "index.json").read_text())
    with_model = [s["id"] for s in index["segments"] if "gaze_model" in s]
    assert with_model == ["s01e01a"]


def test_gaze_model_truncated_bin(copy):
    path = copy / "stim" / "s01e01a" / "gaze_model.bin"
    path.write_bytes(path.read_bytes()[:-2])
    assert any("gaze_model" in p for p in validate_bundle(copy))


def test_gaze_model_missing_json(copy):
    (copy / GAZE_MODEL_JSON).unlink()
    assert any("gaze_model.json" in p for p in validate_bundle(copy))


@pytest.mark.parametrize("key", ["kind", "model", "label"])
def test_gaze_model_missing_key(copy, key):
    _edit_json(copy / GAZE_MODEL_JSON, lambda block: block.pop(key))
    assert any(f"'{key}'" in p for p in validate_bundle(copy))


def test_gaze_model_kind_must_be_model(copy):
    _edit_json(copy / GAZE_MODEL_JSON, lambda block: block.update(kind="measured"))
    assert any("kind must be 'model'" in p for p in validate_bundle(copy))


def test_gaze_model_requires_xy(copy):
    def change(block):
        block["channels"] = [c for c in block["channels"] if c["name"] != "y"]

    _edit_json(copy / GAZE_MODEL_JSON, change)
    assert any("required channel 'y'" in p for p in validate_bundle(copy))


AUDIO_JSON = Path("stim") / "s01e01a" / "audio_envelope.json"


def test_fixture_has_audio_envelope():
    index = json.loads((FIXTURE / "index.json").read_text())
    assert all("audio_envelope" in s for s in index["segments"])
    assert validate_bundle(FIXTURE) == []


def test_audio_envelope_truncated_bin(copy):
    path = copy / "stim" / "s01e01a" / "audio_envelope.bin"
    path.write_bytes(path.read_bytes()[:-2])
    assert any("audio_envelope" in p for p in validate_bundle(copy))


def test_audio_envelope_requires_rms(copy):
    _edit_json(copy / AUDIO_JSON, lambda block: block["channels"][0].update(name="loud"))
    assert any("required channel 'rms'" in p for p in validate_bundle(copy))


@pytest.mark.parametrize("has_audio,ok", [(True, False), (False, True)])
def test_demo_bundle_must_have_no_audio(copy, has_audio, ok):
    def change(index):
        index["kind"] = "demo"
        for segment in index["segments"]:
            segment["has_audio"] = has_audio

    _edit_json(copy / "index.json", change)
    problems = validate_bundle(copy)
    assert (problems == []) == ok
    assert ok or any("a demo bundle must have no audio" in p for p in problems)


SURFACE = ("atlas", "synthetic", "parcels.json")


def test_fixture_has_a_surface_with_absent_parcels():
    surface = json.loads(FIXTURE.joinpath(*SURFACE).read_text())["surface"]
    assert any(c is None for c in surface["centers"])
    assert any(c is not None for c in surface["centers"])


def test_atlas_without_surface_is_valid(copy):
    _edit_json(copy.joinpath(*SURFACE), lambda parcels: parcels.pop("surface"))
    for name in ("surf_bg.png", "surf_labels.png"):
        (copy / "atlas" / "synthetic" / name).unlink()
    assert validate_bundle(copy) == []


def test_surface_centre_outside_its_parcel(copy):
    def change(parcels):
        centers = parcels["surface"]["centers"]
        centers[0], centers[1] = centers[1], centers[0]

    _edit_json(copy.joinpath(*SURFACE), change)
    problems = validate_bundle(copy)
    assert any("centre of parcel 0" in p for p in problems)
    assert any("centre of parcel 1" in p for p in problems)


def test_surface_centers_length(copy):
    _edit_json(copy.joinpath(*SURFACE), lambda parcels: parcels["surface"]["centers"].pop())
    assert any("centers" in p for p in validate_bundle(copy))


def test_surface_missing_picture(copy):
    (copy / "atlas" / "synthetic" / "surf_bg.png").unlink()
    assert any("surf_bg.png" in p for p in validate_bundle(copy))
