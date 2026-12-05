from pathlib import Path

import pytest

from analysis.selection import (
    discover_runs,
    parse_selection,
    segments_of,
    select_runs,
)

REAL_BIDS = Path("/home/pbellec/git/cneuromod.all/friends/bids")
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
def friends_root(tmp_path):
    for subject, session, segment in SYNTHETIC_RUNS:
        func_dir = tmp_path / "bids" / subject / session / "func"
        func_dir.mkdir(parents=True, exist_ok=True)
        (func_dir / f"{subject}_{session}_task-{segment}_bold.json").touch()
        (func_dir / f"{subject}_{session}_task-{segment}_bold.nii.gz").touch()
    return tmp_path


@pytest.fixture
def runs(friends_root):
    return discover_runs(friends_root, range(1, 7))


def test_discover_parses_entities_and_sorts(runs):
    first = runs[0]
    assert (first.subject, first.session, first.segment) == ("sub-01", "ses-001", "s01e01a")
    assert (first.season, first.episode, first.half) == (1, "s01e01", "a")
    assert first.bold_json.name == "sub-01_ses-001_task-s01e01a_bold.json"
    keys = [(r.subject, r.session, r.segment) for r in runs]
    assert keys == sorted(keys)


def test_season_7_excluded(friends_root, runs):
    assert len(runs) == 6
    assert all(run.season != 7 for run in runs)
    assert any(r.season == 7 for r in discover_runs(friends_root, [7]))


@pytest.mark.parametrize("label", ["01", "sub-01", "SUB-01", "1x"])
def test_subject_labels(runs, label):
    if label == "1x":
        with pytest.raises(ValueError, match="Unknown subject"):
            select_runs(runs, parse_selection(subject=label))
        return
    selected = select_runs(runs, parse_selection(subject=label))
    assert {run.subject for run in selected} == {"sub-01"}


@pytest.mark.parametrize("label", ["2", "02", "s02", "s2", "S02"])
def test_season_labels(runs, label):
    selected = select_runs(runs, parse_selection(season=label))
    assert {run.season for run in selected} == {2}


@pytest.mark.parametrize("label", ["s01e02a", "S01E02A", "s1e2a"])
def test_episode_label_with_half(runs, label):
    selected = select_runs(runs, parse_selection(episode=label))
    assert segments_of(selected) == ["s01e02a"]


def test_episode_without_half_matches_both_halves(runs):
    selected = select_runs(runs, parse_selection(episode="s01e01"))
    assert segments_of(selected) == ["s01e01a", "s01e01b"]


def test_comma_lists(runs):
    selection = parse_selection(subject="01,sub-02", season="1,s2")
    assert selection.subjects == frozenset({"sub-01", "sub-02"})
    assert selection.seasons == frozenset({1, 2})
    assert len(select_runs(runs, selection)) == 6


def test_no_selection_keeps_everything(runs):
    assert select_runs(runs, parse_selection()) == runs


def test_combined_filters(runs):
    selection = parse_selection(subject="02", season="2", episode="s02e03")
    selected = select_runs(runs, selection)
    assert [(r.subject, r.segment) for r in selected] == [("sub-02", "s02e03b")]


@pytest.mark.parametrize(
    ("flag_name", "value"),
    [
        ("subject", "06"),
        ("season", "5"),
        ("season", "7"),
        ("episode", "s01e09"),
        ("episode", "s01e01c"),
    ],
)
def test_unknown_value_lists_valid_ones(runs, flag_name, value):
    with pytest.raises(ValueError, match="valid values"):
        select_runs(runs, parse_selection(**{flag_name: value}))


@pytest.mark.parametrize(
    ("flag_name", "value"),
    [
        ("subject", "sub-"),
        ("subject", "01,,02"),
        ("season", "first"),
        ("season", "s001"),
        ("episode", "s01"),
        ("episode", "e02"),
        ("episode", "s01e02ab"),
    ],
)
def test_malformed_value_raises(flag_name, value):
    with pytest.raises(ValueError):
        parse_selection(**{flag_name: value})


def test_segments_of_sorted_unique(runs):
    assert segments_of(runs) == ["s01e01a", "s01e01b", "s01e02a", "s02e03a", "s02e03b"]


def test_discover_real_friends_bids():
    if not REAL_BIDS.exists():
        pytest.skip("cneuromod.all checkout not available")
    real_runs = discover_runs(REAL_BIDS.parent, range(1, 7))
    assert len(real_runs) > 1000
    assert all(run.season != 7 for run in real_runs)
