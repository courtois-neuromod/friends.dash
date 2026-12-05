"""Discover Friends BIDS runs and filter them by subject, season and episode.

Pure Python: only file names are inspected, no file is ever opened (sidecars
may be git-annex symlinks that are not retrieved).
"""

import re
from dataclasses import dataclass
from pathlib import Path

SIDECAR_GLOB = "bids/sub-*/ses-*/func/sub-*_ses-*_task-s*_bold.json"
SIDECAR_NAME = re.compile(
    r"^(?P<subject>sub-[^_]+)_(?P<session>ses-[^_]+)"
    r"_task-(?P<segment>s(?P<season>\d{2})e(?P<episode>\d{2})(?P<half>[a-z]))_bold\.json$"
)
SUBJECT_LABEL = re.compile(r"^(?:sub-)?(\w+)$")
SEASON_LABEL = re.compile(r"^s?(\d{1,2})$")
EPISODE_LABEL = re.compile(r"^s(\d{1,2})e(\d{1,2})([a-z])?$")


@dataclass(frozen=True)
class Run:
    subject: str
    session: str
    segment: str
    season: int
    episode: str
    half: str
    bold_json: Path


@dataclass(frozen=True)
class Selection:
    """None for a field means "all"."""

    subjects: frozenset[str] | None = None
    seasons: frozenset[int] | None = None
    episodes: frozenset[str] | None = None  # "s01e02" (both halves) or "s01e02a"


def discover_runs(friends_root: Path, seasons) -> list[Run]:
    """List runs from BIDS sidecar file names, restricted to ``seasons``."""
    wanted_seasons = set(seasons)
    runs = []
    for sidecar_path in Path(friends_root).glob(SIDECAR_GLOB):
        match = SIDECAR_NAME.match(sidecar_path.name)
        if match is None or int(match["season"]) not in wanted_seasons:
            continue
        runs.append(
            Run(
                subject=match["subject"],
                session=match["session"],
                segment=match["segment"],
                season=int(match["season"]),
                episode=f"s{match['season']}e{match['episode']}",
                half=match["half"],
                bold_json=sidecar_path,
            )
        )
    return sorted(runs, key=lambda run: (run.subject, run.session, run.segment))


def _split_values(flag_name: str, raw_value: str) -> list[str]:
    values = [value.strip().lower() for value in raw_value.split(",")]
    if not all(values):
        raise ValueError(f"Empty value in --{flag_name} {raw_value!r}")
    return values


def _normalise_subject(value: str) -> str:
    match = SUBJECT_LABEL.match(value)
    if match is None:
        raise ValueError(f"Malformed subject {value!r}; use e.g. 01 or sub-01")
    return f"sub-{match[1]}"


def _normalise_season(value: str) -> int:
    match = SEASON_LABEL.match(value)
    if match is None:
        raise ValueError(f"Malformed season {value!r}; use e.g. 1, 01 or s01")
    return int(match[1])


def _normalise_episode(value: str) -> str:
    match = EPISODE_LABEL.match(value)
    if match is None:
        raise ValueError(f"Malformed episode {value!r}; use e.g. s01e02 or s01e02a")
    return f"s{int(match[1]):02d}e{int(match[2]):02d}{match[3] or ''}"


def parse_selection(subject=None, season=None, episode=None) -> Selection:
    """Turn comma-separated flag strings into a normalised Selection."""
    def parse(flag_name, raw_value, normalise):
        if raw_value is None:
            return None
        return frozenset(normalise(v) for v in _split_values(flag_name, raw_value))

    return Selection(
        subjects=parse("subject", subject, _normalise_subject),
        seasons=parse("season", season, _normalise_season),
        episodes=parse("episode", episode, _normalise_episode),
    )


def _episode_matches(run: Run, episodes: frozenset[str]) -> bool:
    return run.episode in episodes or run.segment in episodes


def _check_values_exist(runs, selection: Selection) -> None:
    checks = [
        ("subject", selection.subjects, {run.subject for run in runs}),
        ("season", selection.seasons, {run.season for run in runs}),
    ]
    for flag_name, requested, available in checks:
        unknown = (requested or frozenset()) - available
        if unknown:
            raise ValueError(
                f"Unknown {flag_name} {sorted(unknown)}; valid values: {sorted(available)}"
            )
    available_episodes = {run.episode for run in runs} | {run.segment for run in runs}
    unknown = (selection.episodes or frozenset()) - available_episodes
    if unknown:
        raise ValueError(
            f"Unknown episode {sorted(unknown)}; valid values: {sorted(available_episodes)}"
        )


def select_runs(runs: list[Run], selection: Selection) -> list[Run]:
    """Filter runs; a requested value matching no run is an error."""
    _check_values_exist(runs, selection)
    return [
        run
        for run in runs
        if (selection.subjects is None or run.subject in selection.subjects)
        and (selection.seasons is None or run.season in selection.seasons)
        and (selection.episodes is None or _episode_matches(run, selection.episodes))
    ]


def segments_of(runs: list[Run]) -> list[str]:
    """Sorted unique segment ids."""
    return sorted({run.segment for run in runs})
