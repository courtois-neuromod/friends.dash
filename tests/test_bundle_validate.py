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
