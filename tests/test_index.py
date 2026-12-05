import json
import shutil
from pathlib import Path

import pytest

from analysis.index import build_index, segment_label, write_index

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"
FACTS = {"duration_s": 20.0, "width": 160, "height": 90, "fps": 10, "has_audio": False}


def _strip_labels(index):
    index = json.loads(json.dumps(index))
    for segment in index["segments"]:
        segment.pop("label")
    return index


@pytest.fixture
def bundle(tmp_path):
    target = tmp_path / "bundle"
    shutil.copytree(FIXTURE, target)
    (target / "index.json").unlink()
    return target


def test_index_matches_committed_fixture(bundle):
    built = build_index(bundle, kind="fixture", probe=lambda path: FACTS)
    committed = json.loads((FIXTURE / "index.json").read_text())
    assert _strip_labels(built) == _strip_labels(committed)


def test_write_index_validates(bundle):
    assert write_index(bundle, kind="fixture", probe=lambda path: FACTS) == []
    assert (bundle / "index.json").read_text().endswith("\n")


def test_run_of_unindexed_segment_is_dropped(bundle):
    shutil.rmtree(bundle / "stim" / "s02e01a")
    index = build_index(bundle, kind="fixture", probe=lambda path: FACTS)
    assert {run["segment"] for run in index["runs"]} == {"s01e01a"}
    assert [s["id"] for s in index["seasons"]] == ["s01"]


def test_lane_needs_file_and_meta_key(bundle):
    (bundle / "sub-01" / "s01e01a" / "gaze.bin").unlink()
    index = build_index(bundle, kind="fixture", probe=lambda path: FACTS)
    run = next(r for r in index["runs"] if r["path"] == "sub-01/s01e01a")
    assert run["lanes"] == {"brain": True, "physio": True, "gaze": False}


def test_labels():
    assert segment_label("s01e02a") == "Episode 2, part a"
    assert segment_label("weird") == "weird"


def test_time_scale_and_source_starts_reach_the_index(bundle):
    index = build_index(bundle, kind="demo", probe=lambda path: FACTS, time_scale=4,
                        source_starts={"s01e01a": 123.5})
    assert index["time_scale"] == 4
    starts = {s["id"]: s["source_start_s"] for s in index["segments"]}
    assert starts["s01e01a"] == 123.5
    assert all(v == 0.0 for k, v in starts.items() if k != "s01e01a")
