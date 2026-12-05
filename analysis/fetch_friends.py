"""Logic behind the fetch tasks: run listing, presence checks, availability table.

Pure Python, no datalad. A file counts as present only if it can be opened: a
git-annex symlink whose target is missing is *absent* (``Path.exists`` follows
symlinks, so it returns False for a broken one).
"""

import csv
import json
import os
from pathlib import Path

from analysis.selection import Run

RUNS_COLUMNS = [
    "subject", "session", "segment", "season", "bold_volumes", "repetition_time", "h5_trs",
]
AVAILABILITY_COLUMNS = [
    "segment", "season", "n_runs", "timeseries", "physio", "video", "annotations",
]
NOT_CHECKED = "unknown"
PHYSIO_SUFFIXES = ("_desc-preproc_physio.tsv.gz", "_desc-physio_events.tsv")


def is_present(path: Path) -> bool:
    """True if ``path`` exists and, for a symlink, its target exists too."""
    return Path(path).exists()


def read_sidecar(bold_json: Path) -> tuple[int, float]:
    """Return ``(bold_volumes, repetition_time)`` from a BOLD sidecar."""
    sidecar = json.loads(Path(bold_json).read_text())
    try:
        return int(sidecar["dcmmeta_shape"][3]), float(sidecar["RepetitionTime"])
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError(f"{bold_json}: no dcmmeta_shape[3] / RepetitionTime ({error!r})")


def run_rows(runs: list[Run]) -> list[dict]:
    rows = []
    for run in runs:
        bold_volumes, repetition_time = read_sidecar(run.bold_json)
        rows.append({
            "subject": run.subject, "session": run.session, "segment": run.segment,
            "season": run.season, "bold_volumes": bold_volumes,
            "repetition_time": repetition_time, "h5_trs": "",
        })
    return rows


def write_tsv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, delimiter="\t")
        writer.writeheader()
        writer.writerows(rows)


def read_tsv(path: Path) -> list[dict]:
    with Path(path).open(newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


def write_runs_tsv(path: Path, runs: list[Run]) -> int:
    rows = run_rows(runs)
    write_tsv(path, RUNS_COLUMNS, rows)
    return len(rows)


def _status(n_present: int, n_total: int) -> str:
    if n_total == 0 or n_present == 0:
        return "no"
    return "yes" if n_present == n_total else "partial"


def annotation_tracks_present(annotations_root: Path, tracks, segment: str) -> dict:
    """Per track, whether ``annotation_results/<track>/s<N>/`` holds a file for ``segment``."""
    season_dir = f"s{int(segment[1:3])}"
    result = {}
    for track in tracks:
        folder = Path(annotations_root) / "annotation_results" / track / season_dir
        result[track] = folder.is_dir() and any(
            is_present(path) for path in folder.glob(f"*{segment}*")
        )
    return result


def annotations_status(annotations_root: Path, tracks, segment: str) -> str:
    found = annotation_tracks_present(annotations_root, tracks, segment)
    return _status(sum(found.values()), len(found))


def timeseries_present(friends_root: Path, subject: str, parcellation: str) -> bool:
    """True if the subject's parcel timeseries h5 can be read."""
    folder = Path(friends_root) / "timeseries" / "timeseries" / parcellation / subject
    return folder.is_dir() and any(is_present(p) for p in folder.glob("*_timeseries.h5"))


def physio_present(friends_root: Path, run: Run) -> bool:
    """True if every physprep file of the run is readable."""
    func_dir = Path(friends_root) / "physprep" / run.subject / run.session / "func"
    stem = f"{run.subject}_{run.session}_task-{run.segment}"
    return all(is_present(func_dir / f"{stem}{suffix}") for suffix in PHYSIO_SUFFIXES)


def video_present(friends_root: Path, segment: str) -> bool:
    return is_present(
        Path(friends_root) / "bids" / "stimuli" / season_folder(segment) / f"friends_{segment}.mkv"
    )


MB_PER_SEGMENT = 580  # one friends_sNNeMMx.mkv


def season_folder(segment: str) -> str:
    """``s01e02a`` -> ``s1`` (the stimuli folders carry no leading zero)."""
    return f"s{int(segment[1:3])}"


def video_relpath(friends_dataset: str, segment: str) -> str:
    """Path of a segment's mkv relative to the cneuromod.all root."""
    return f"{friends_dataset}/bids/stimuli/{season_folder(segment)}/friends_{segment}.mkv"


def physio_relpaths(friends_dataset: str, run: Run) -> list[str]:
    """Annexed physprep files of a run, relative to the cneuromod.all root."""
    stem = f"{run.subject}_{run.session}_task-{run.segment}"
    folder = f"{friends_dataset}/physprep/{run.subject}/{run.session}/func"
    return [f"{folder}/{stem}{suffix}" for suffix in PHYSIO_SUFFIXES]


def has_physio_entry(root: Path, relpaths: list[str]) -> bool:
    """True if the physprep files are listed in the tree (even if not retrieved).

    ``os.path.lexists`` is True for a broken git-annex symlink, which marks a
    run that has physio; a run with no entry at all has no physio.
    """
    return all(os.path.lexists(Path(root) / relpath) for relpath in relpaths)


def stimuli_estimate(segments: list[str]) -> tuple[int, float]:
    """``(n_segments, gigabytes)`` to retrieve for ``segments``."""
    return len(segments), len(segments) * MB_PER_SEGMENT / 1000


def stimuli_guard(segments: list[str], season, episode, all_: bool) -> str | None:
    """Refusal message when no season / episode is given and --all is not set."""
    if all_ or season is not None or episode is not None:
        return None
    n_segments, gigabytes = stimuli_estimate(segments)
    return (
        f"Refusing to fetch every video: {n_segments} segments, about {gigabytes:.0f} GB "
        f"({MB_PER_SEGMENT} MB each). Narrow with --season or --episode, or pass --all."
    )


def split_pending(root: Path, relpaths, failures) -> tuple[list[str], list[str], list[str]]:
    """Sort root-relative paths into ``(present, to_attempt, skipped_known_failures)``."""
    present, to_attempt, skipped = [], [], []
    for relpath in relpaths:
        if is_present(Path(root) / relpath):
            present.append(relpath)
        elif relpath in failures:
            skipped.append(relpath)
        else:
            to_attempt.append(relpath)
    return present, to_attempt, skipped


def classify_attempts(root: Path, attempted) -> tuple[set[str], set[str]]:
    """After a get: ``(fetched, failed)`` among the attempted root-relative paths."""
    fetched = {r for r in attempted if is_present(Path(root) / r)}
    return fetched, set(attempted) - fetched


def h5_run_key(session: str, segment: str) -> str:
    return f"{session}/{session}_task-{segment}_timeseries"


def read_h5_trs(h5_path: Path, rows: list[dict]) -> dict:
    """Map ``(session, segment)`` to the run's TR count in the subject h5.

    Runs whose key is missing from the file are absent from the result.
    """
    import h5py

    trs = {}
    with h5py.File(h5_path, "r") as handle:
        for row in rows:
            key = h5_run_key(row["session"], row["segment"])
            if key in handle:
                trs[(row["session"], row["segment"])] = int(handle[key].shape[0])
    return trs


def merge_h5_trs(rows: list[dict], trs_by_subject: dict) -> list[dict]:
    """Fill ``h5_trs`` for subjects present in ``trs_by_subject``; others stay empty."""
    merged = []
    for row in rows:
        row = dict(row)
        trs = trs_by_subject.get(row["subject"])
        if trs is not None:
            found = trs.get((row["session"], row["segment"]))
            row["h5_trs"] = "" if found is None else found
        merged.append(row)
    return merged


def update_runs_h5_trs(runs_tsv: Path, friends_root: Path, parcellation: str) -> dict:
    """Rewrite runs.tsv with ``h5_trs`` filled for subjects whose h5 is readable.

    Returns ``{subject: (n_runs, n_with_key, n_mismatch)}`` for the subjects read.
    """
    rows = read_tsv(runs_tsv)
    trs_by_subject = {}
    for subject in sorted({row["subject"] for row in rows}):
        if not timeseries_present(friends_root, subject, parcellation):
            continue
        folder = Path(friends_root) / "timeseries" / "timeseries" / parcellation / subject
        h5_path = next(p for p in sorted(folder.glob("*_timeseries.h5")) if is_present(p))
        trs_by_subject[subject] = read_h5_trs(h5_path, [r for r in rows if r["subject"] == subject])
    merged = merge_h5_trs(rows, trs_by_subject)
    write_tsv(runs_tsv, RUNS_COLUMNS, merged)
    summary = {}
    for subject in trs_by_subject:
        own = [r for r in merged if r["subject"] == subject]
        found = [r for r in own if r["h5_trs"] != ""]
        mismatch = [r for r in found if int(r["h5_trs"]) != int(r["bold_volumes"])]
        summary[subject] = (len(own), len(found), len(mismatch))
    return summary


def lane_status(flags: list[bool]) -> str:
    return _status(sum(flags), len(flags))


def availability_rows(runs, annotations_root, tracks, friends_root=None, parcellation=None):
    """One row per segment. Lanes not yet checked by a fetch step read ``unknown``.

    Pass ``friends_root`` (and ``parcellation``) to also fill timeseries,
    physio and video, each as ``yes`` / ``partial`` / ``no`` over the selected
    runs of the segment.
    """
    rows = []
    for segment in sorted({run.segment for run in runs}):
        segment_runs = [run for run in runs if run.segment == segment]
        row = {
            "segment": segment, "season": segment_runs[0].season,
            "n_runs": len(segment_runs), "timeseries": NOT_CHECKED,
            "physio": NOT_CHECKED, "video": NOT_CHECKED,
            "annotations": annotations_status(annotations_root, tracks, segment),
        }
        if friends_root is not None:
            row["timeseries"] = lane_status(
                [timeseries_present(friends_root, r.subject, parcellation) for r in segment_runs]
            )
            row["physio"] = lane_status([physio_present(friends_root, r) for r in segment_runs])
            row["video"] = "yes" if video_present(friends_root, segment) else "no"
        rows.append(row)
    return rows


def write_availability(path: Path, rows: list[dict]) -> None:
    write_tsv(path, AVAILABILITY_COLUMNS, rows)


def format_table(rows: list[dict], columns=AVAILABILITY_COLUMNS) -> str:
    widths = {c: max(len(c), *(len(str(r[c])) for r in rows)) if rows else len(c) for c in columns}
    lines = ["  ".join(c.ljust(widths[c]) for c in columns)]
    lines += ["  ".join(str(r[c]).ljust(widths[c]) for c in columns) for r in rows]
    return "\n".join(lines)


def _make_writable_and_retry(function, path, _error):
    """Annex object stores are read-only; make the entry writable and retry."""
    import os

    os.chmod(Path(path).parent, 0o755)
    os.chmod(path, 0o755)
    function(path)


def remove_link_or_tree(path: Path, is_clone: bool = False) -> str:
    """Remove a symlink (never following it) or, if ``is_clone``, a real directory."""
    import shutil

    path = Path(path)
    if path.is_symlink():
        path.unlink()
        return "unlinked"
    if not path.exists():
        return "absent"
    if is_clone and path.is_dir():
        shutil.rmtree(path, onexc=_make_writable_and_retry)
        return "removed"
    raise RuntimeError(f"{path} is not a symlink; refusing to delete it")
