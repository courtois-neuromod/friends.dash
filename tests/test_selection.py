"""The Friends adapter's names: tasks, seasons, flags; discovery through cndash."""

from pathlib import Path

import pytest
from cndash.sources.selection import discover_runs, parse_selection, segments_of, select_runs

from analysis import dataset

REAL_ROOT = Path("/home/pbellec/git/cneuromod.all/friends")
SEASONS = ["s01", "s02", "s03", "s04", "s05", "s06"]
SYNTHETIC_RUNS = [
    ("sub-01", "ses-001", "s01e01a"),
    ("sub-01", "ses-001", "s01e01b"),
    ("sub-01", "ses-002", "s01e02a"),
    ("sub-01", "ses-003", "s02e03a"),
    ("sub-02", "ses-001", "s01e01a"),
    ("sub-02", "ses-002", "s02e03b"),
    ("sub-02", "ses-003", "s07e01a"),
]


@pytest.fixture
def runs(tmp_path):
    for subject, session, segment in SYNTHETIC_RUNS:
        func_dir = tmp_path / "bids" / subject / session / "func"
        func_dir.mkdir(parents=True, exist_ok=True)
        (func_dir / f"{subject}_{session}_task-{segment}_bold.json").touch()
    return discover_runs(tmp_path, dataset, SEASONS)


def test_parse_task():
    assert dataset.parse_task("s01e02a") == ("s01", "Episode 2, part a")
    assert dataset.parse_task("s12e20b") == ("s12", "Episode 20, part b")
    for other in ("s01e02", "bourne01", "s1e2a"):
        assert dataset.parse_task(other) is None
    assert dataset.group_label("s03") == "Season 3"


def test_discovery_drops_season_7(runs):
    assert segments_of(runs) == ["s01e01a", "s01e01b", "s01e02a", "s02e03a", "s02e03b"]
    assert {run.group for run in runs} == {"s01", "s02"}


@pytest.mark.parametrize("value", ["1", "01", "s1", "s01", "S01"])
def test_season_flag(runs, value):
    picked = select_runs(runs, parse_selection(dataset, group=value))
    assert segments_of(picked) == ["s01e01a", "s01e01b", "s01e02a"]


@pytest.mark.parametrize("value, expected", [
    ("s01e01", ["s01e01a", "s01e01b"]), ("s1e1a", ["s01e01a"]), ("s02", ["s02e03a", "s02e03b"]),
])
def test_segment_flag(runs, value, expected):
    assert segments_of(select_runs(runs, parse_selection(dataset, segment=value))) == expected


@pytest.mark.parametrize("flags", [{"group": "x1"}, {"segment": "e01"}, {"segment": "s01x"}])
def test_malformed_flags(flags):
    with pytest.raises(ValueError, match="Malformed"):
        parse_selection(dataset, **flags)


def test_unknown_season_lists_valid_ones(runs):
    with pytest.raises(ValueError, match=r"valid values: \['s01', 's02'\]"):
        select_runs(runs, parse_selection(dataset, group="3"))


def test_discover_real_friends_bids():
    if not (REAL_ROOT / "bids").exists():
        pytest.skip("cneuromod.all checkout not available")
    real_runs = discover_runs(REAL_ROOT, dataset, SEASONS)
    assert len(real_runs) == 1654
    assert {run.group for run in real_runs} == set(SEASONS)
    assert all(run.bids_run is None for run in real_runs)
