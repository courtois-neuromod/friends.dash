"""The demo bundle: window arithmetic by hand, then a fixture-based build and release check."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from analysis.bundle_format import read_brain, read_signal_block
from analysis.demo import FIXTURE_DEMO, build_demo, settings_from_config
from analysis.demo_check import check_demo
from analysis.demo_clip import (
    Clip,
    clip_event_lists,
    clip_time,
    clip_tracks,
    frame_window,
    propose_start,
    public_source,
    resample_gaze_model,
    sample_window,
)
from analysis.index import write_index
from analysis.video import probe

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")


def test_clip_time_maps_and_divides():
    clip = Clip(10, 60, 4)
    assert (clip_time(10, clip), clip_time(70, clip), clip_time(0, clip)) == (0, 15, -2.5)
    assert clip.video_s == 15 and clip.end_s == 70


@pytest.mark.parametrize("start,clip_start,duration,expected", [
    (0.0, 10, 60, (5, 35)),  # frame boundaries on the clip edges: no extra frame
    (0.0, 11, 60, (5, 36)),  # straddles the clip start (frame 5 = [10, 12)) and its end
    (-3.0, 0, 10, (1, 7)),   # a lane that starts before 0: frame 1 = [-1, 1)
    (0.0, -20, 10, (0, 0)),  # the clip ends before the lane: empty
])
def test_frame_window(start, clip_start, duration, expected):
    lane = {"start_s": start, "dt_s": 2.0, "n_frames": 100}
    assert frame_window(lane, Clip(clip_start, duration, 4)) == expected


def test_frame_window_clamps_to_the_lane():
    assert frame_window({"start_s": 0.0, "dt_s": 2.0, "n_frames": 20}, Clip(10, 60, 4)) == (5, 20)


@pytest.mark.parametrize("start,clip_start,duration,expected", [
    (0.0, 10, 2, (500, 600)),        # exact boundaries, end excluded
    (0.0, 10.005, 2, (501, 601)),    # first sample after the start, last one before the end
    (-0.01, 0, 1, (1, 51)),          # lane starts before 0: sample 0 is at -0.01, outside
])
def test_sample_window(start, clip_start, duration, expected):
    lane = {"start_s": start, "rate_hz": 50.0, "n_samples": 5000}
    assert sample_window(lane, Clip(clip_start, duration, 4)) == expected


def test_sample_window_clamps_to_the_lane():
    lane = {"start_s": 0.0, "rate_hz": 50.0, "n_samples": 550}
    assert sample_window(lane, Clip(10, 2, 4)) == (500, 550)


def test_clip_event_lists_filters_then_maps():
    events = {"a": [1, 5, 9, 12], "b": []}
    assert clip_event_lists(events, 4, 10, Clip(4, 8, 2)) == {"a": [0.5, 2.5], "b": []}


def _events_json():
    scenes = [{"onset_s": 0, "duration_s": 8, "label": "ends at the clip start"},
              {"onset_s": 5, "duration_s": 10, "label": "straddles the start"},
              {"onset_s": 14, "duration_s": 10, "label": "straddles the end"},
              {"onset_s": 16, "duration_s": 3, "label": "after the clip"}]
    shots = [{"onset_s": t, "duration_s": 0.0, "label": "cut"} for t in (7.99, 8, 12, 16)]
    return {"duration_s": 100, "tracks": [
        {"id": "scenes", "label": "Scenes", "kind": "interval", "events": scenes},
        {"id": "shots", "label": "Shot cuts", "kind": "point", "events": shots},
        {"id": "speech", "label": "Speech", "kind": "interval", "events": scenes}]}


def test_clip_tracks_trims_maps_and_drops_other_tracks():
    clipped = clip_tracks(_events_json(), ("scenes", "shots"), Clip(8, 8, 2))
    assert clipped["duration_s"] == 4
    scenes, shots = clipped["tracks"]
    assert [t["id"] for t in clipped["tracks"]] == ["scenes", "shots"]
    assert [(e["label"], e["onset_s"], e["duration_s"]) for e in scenes["events"]] == [
        ("straddles the start", 0.0, 3.5), ("straddles the end", 3.0, 1.0)]
    assert [e["onset_s"] for e in shots["events"]] == [0.0, 2.0]  # 8 kept, 16 (the end) not


def test_clip_tracks_maps_and_clamps_words():
    words = [{"onset_s": t, "duration_s": 1.0, "text": w}
             for t, w in ((5, "before"), (7.5, "across"), (10, "inside"), (16.5, "after"))]
    events = {"duration_s": 100, "tracks": [{"id": "speech", "label": "Speech",
              "kind": "interval", "events": [{"onset_s": 5, "duration_s": 12.5,
                                              "label": "before across inside after",
                                              "words": words}]}]}
    (event,) = clip_tracks(events, ("speech",), Clip(8, 8, 2))["tracks"][0]["events"]
    assert [(w["text"], w["onset_s"], w["duration_s"]) for w in event["words"]] == [
        ("before", 0.0, 0.0), ("across", 0.0, 0.25), ("inside", 1.0, 0.5), ("after", 4.0, 0.0)]


def test_resample_gaze_model_takes_the_nearest_source_sample_per_output_frame():
    values = {"x": np.arange(200.0)}
    out = resample_gaze_model(values, 0.0, 10.0, Clip(2, 4, 2), fps_out=5, n_out=10)
    assert out["x"].tolist() == [20, 24, 28, 32, 36, 40, 44, 48, 52, 56]
    late = resample_gaze_model(values, 0.0, 10.0, Clip(19, 4, 2), fps_out=5, n_out=10)
    assert late["x"][:3].tolist() == [190, 194, 198]  # 200 and later are past the lane
    assert np.isnan(late["x"][3:]).all()


def test_propose_start_first_scene_at_or_after_that_leaves_a_whole_clip():
    scenes = [{"onset_s": t, "duration_s": 1, "label": ""} for t in (0, 71, 76, 197, 400, 650)]
    events = {"duration_s": 700, "tracks": [{"id": "scenes", "events": scenes}]}
    assert propose_start(events, 120, 60) == 197
    assert propose_start(events, 197, 60) == 197
    assert propose_start(events, 500, 60) == 500  # 650 + 60 > 700: falls back to the time
    assert propose_start(events, 690, 60) == 640  # clamped so the clip fits


def test_propose_start_without_scenes_or_with_a_short_stimulus():
    events = {"duration_s": 700, "tracks": [{"id": "shots", "events": []}]}
    assert propose_start(events, 120, 60) == 120
    assert propose_start({"duration_s": 30, "tracks": []}, 120, 60) == 0


def test_public_source_keeps_commits_and_drops_every_path():
    meta = {"source": {
        "brain": {"commits": {"bids": "a1", "timeseries": "b2"}, "h5": "source_data/x.h5",
                  "bold_json": "/home/someone/x.json"},
        "physio": {"commit": "c3", "physio": "source_data/p.tsv.gz"},
        "gaze": {"origin": "synthetic", "seed": 0}}}
    source = public_source(meta, Clip(120.5, 60, 4))
    assert source == {
        "brain": {"commits": {"bids": "a1", "timeseries": "b2"}},
        "physio": {"commit": "c3"},
        "demo": {"source_start_s": 120.5, "duration_s": 60, "time_scale": 4}}
    assert "source_data" not in json.dumps(source) and "/home" not in json.dumps(source)


def _settings(tmp_path, subjects=("sub-01",), segment="s01e01a"):
    return settings_from_config(FIXTURE_DEMO, FIXTURE, tmp_path / "demo", list(subjects),
                                [{"segment": segment, "start_s": 6.0}])


def test_missing_inputs_are_reported_with_the_commands_that_produce_them(tmp_path, capsys):
    counts = build_demo(_settings(tmp_path, subjects=("sub-09",)))
    out = capsys.readouterr().out
    assert (counts.built, counts.skipped) == (0, 1)
    assert "uv run invoke fetch --subject 09 --episode s01e01a" in out
    assert "uv run invoke run --subject 09 --episode s01e01a" in out


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    settings = _settings(tmp_path_factory.mktemp("demo_build"))
    counts = build_demo(settings)
    write_index(settings.demo_dir, kind="demo", time_scale=2, source_starts=counts.starts)
    return settings.demo_dir, counts


@needs_ffmpeg
def test_fixture_demo_is_valid_and_releasable(demo):
    demo_dir, counts = demo
    assert (counts.built, counts.skipped) == (1, 0)
    assert check_demo(demo_dir, FIXTURE_DEMO) == []
    index = json.loads((demo_dir / "index.json").read_text())
    assert (index["kind"], index["time_scale"]) == ("demo", 2)
    assert index["segments"][0]["source_start_s"] == 6.0
    facts = probe(demo_dir / "stim/s01e01a/video.mp4")
    assert not facts["has_audio"] and (facts["width"], facts["height"]) == (96, 72)
    assert abs(facts["duration_s"] - 2.0) <= 0.1


@needs_ffmpeg
def test_demo_brain_frame_j_is_full_frame_first_plus_j(demo):
    demo_dir, _ = demo
    full_meta = json.loads((FIXTURE / "sub-01/s01e01a/meta.json").read_text())["brain"]
    meta = json.loads((demo_dir / "sub-01/s01e01a/meta.json").read_text())["brain"]
    full = read_brain(FIXTURE / "sub-01/s01e01a/brain.bin", full_meta)
    cut = read_brain(demo_dir / "sub-01/s01e01a/brain.bin", meta)
    first = 4  # floor(6 / 1.49)
    assert meta["n_frames"] == 3  # frames 4, 5, 6 of 1.49 s intersect [6, 10)
    np.testing.assert_array_equal(cut, full[first:first + 3])
    assert meta["dt_s"] == pytest.approx(0.745)
    assert meta["start_s"] == pytest.approx((4 * 1.49 - 6) / 2)  # starts before the clip


@needs_ffmpeg
def test_demo_physio_samples_and_events_map_to_the_full_ones(demo):
    demo_dir, _ = demo
    full_meta = json.loads((FIXTURE / "sub-01/s01e01a/meta.json").read_text())["physio"]
    meta = json.loads((demo_dir / "sub-01/s01e01a/meta.json").read_text())["physio"]
    full = read_signal_block(FIXTURE / "sub-01/s01e01a/physio.bin", full_meta)
    cut = read_signal_block(demo_dir / "sub-01/s01e01a/physio.bin", meta)
    assert (meta["n_samples"], meta["rate_hz"], meta["start_s"]) == (200, 100.0, 0.0)
    for name, values in full.items():
        np.testing.assert_array_equal(cut[name], values[300:500])  # [6 s, 10 s) at 50 Hz
    assert meta["events"]["r_peak"] == [0.0, 0.5, 1.0, 1.5, 2.0]  # 6, 7, 8, 9, 10 s


@needs_ffmpeg
def test_demo_gaze_model_has_one_sample_per_output_frame(demo):
    demo_dir, _ = demo
    full_meta = json.loads((FIXTURE / "stim/s01e01a/gaze_model.json").read_text())
    meta = json.loads((demo_dir / "stim/s01e01a/gaze_model.json").read_text())
    full = read_signal_block(FIXTURE / "stim/s01e01a/gaze_model.bin", full_meta)
    cut = read_signal_block(demo_dir / "stim/s01e01a/gaze_model.bin", meta)
    n_frames = probe(demo_dir / "stim/s01e01a/video.mp4")["n_frames"]
    assert meta["n_samples"] == n_frames and meta["rate_hz"] == pytest.approx(10.0)
    assert (meta["kind"], meta["model"], meta["label"]) == tuple(
        full_meta[k] for k in ("kind", "model", "label"))
    # frame j is the full sample at 6 s + j * 2 / 10 s, i.e. index 60 + 2 j
    np.testing.assert_array_equal(cut["x"], full["x"][60:60 + 2 * n_frames:2])


@needs_ffmpeg
def test_demo_audio_envelope_is_cut_like_physio(demo):
    demo_dir, _ = demo
    full_meta = json.loads((FIXTURE / "stim/s01e01a/audio_envelope.json").read_text())
    meta = json.loads((demo_dir / "stim/s01e01a/audio_envelope.json").read_text())
    full = read_signal_block(FIXTURE / "stim/s01e01a/audio_envelope.bin", full_meta)
    cut = read_signal_block(demo_dir / "stim/s01e01a/audio_envelope.bin", meta)
    assert (meta["n_samples"], meta["rate_hz"], meta["start_s"]) == (200, 100.0, 0.0)
    np.testing.assert_array_equal(cut["rms"], full["rms"][300:500])  # [6 s, 10 s) at 50 Hz
    assert not probe(demo_dir / "stim/s01e01a/video.mp4")["has_audio"]


@needs_ffmpeg
def test_demo_meta_and_events_are_public(demo):
    demo_dir, _ = demo
    meta = json.loads((demo_dir / "sub-01/s01e01a/meta.json").read_text())
    assert meta["source"] == {"demo": {"source_start_s": 6.0, "duration_s": 4, "time_scale": 2}}
    events = json.loads((demo_dir / "stim/s01e01a/events.json").read_text())
    assert [t["id"] for t in events["tracks"]] == ["scene", "tick"]
    assert events["duration_s"] == 2


@needs_ffmpeg
@pytest.mark.parametrize("tamper,expected", [
    ("path", "source_data"), ("track", "not in demo.event_tracks"), ("big", "max_file_bytes"),
    ("config", "time_scale")])
def test_check_demo_reports_release_problems(demo, tmp_path, tamper, expected):
    copy = tmp_path / "demo"
    shutil.copytree(demo[0], copy)
    cfg = dict(FIXTURE_DEMO)
    meta_path = copy / "sub-01/s01e01a/meta.json"
    if tamper == "path":
        meta = json.loads(meta_path.read_text())
        meta["source"]["brain"] = {"h5": "source_data/x.h5"}
        meta_path.write_text(json.dumps(meta))
    elif tamper == "track":
        path = copy / "stim/s01e01a/events.json"
        events = json.loads(path.read_text())
        events["tracks"].append({"id": "extra", "label": "X", "kind": "interval", "events": []})
        path.write_text(json.dumps(events))
    elif tamper == "big":
        cfg["max_file_bytes"] = 1000
    else:
        cfg["time_scale"] = 4
    assert any(expected in problem for problem in check_demo(copy, cfg))
