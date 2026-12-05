"""Remove the outputs of one step (`clean-*` tasks), for a selection or for everything.

`runs` / `segments` / `subjects` of None means "all": outputs are then found by globbing the
bundle, so cleaning never needs the sources. Stray `*.tmp` files of the step go too.
"""

import shutil
from pathlib import Path

from analysis.bundle_paths import atlas_dir, run_dir, stim_dir
from analysis.fetch_friends import read_tsv

ROW_KEY = ("subject", "session", "segment")


def _unlink(paths):
    removed = 0
    for path in paths:
        for candidate in (Path(path), Path(f"{path}.tmp")):
            if candidate.is_file():
                candidate.unlink()
                removed += candidate.suffix != ".tmp"
    return removed


def _run_dirs(bundle, runs, ids):
    if runs is None:
        return sorted(p.parent for p in Path(bundle).glob("sub-*/*/meta.json"))
    return [run_dir(bundle, run.subject, ids[run]) for run in runs]


def clean_atlas(bundle, subjects=None):
    folders = (sorted(Path(bundle).glob("atlas/*")) if subjects is None
               else [atlas_dir(bundle, s) for s in subjects])
    existing = [folder for folder in folders if folder.is_dir()]
    for folder in existing:
        shutil.rmtree(folder)
    return len(existing)


def clean_lane(bundle, lane, filename, runs=None, ids=None):
    """Drop one run-level lane (brain or physio): its .bin and its meta.json key."""
    from analysis.run_meta import remove_lane

    removed = 0
    for folder in _run_dirs(bundle, runs, ids):
        if (folder / filename).is_file() or (folder / f"{filename}.tmp").is_file():
            removed += 1
        if folder.is_dir():
            _unlink([folder / f"{filename}.tmp"])
            remove_lane(folder, lane, filename)
    return removed


def _stim_dirs(bundle, segments):
    if segments is None:
        return sorted(p for p in Path(bundle).glob("stim/*") if p.is_dir())
    return [stim_dir(bundle, segment) for segment in segments]


def clean_video(bundle, segments=None):
    return _unlink(folder / "video.mp4" for folder in _stim_dirs(bundle, segments))


def clean_events(bundle, segments=None):
    names = ("events.json", "gaze_model.json", "gaze_model.bin")
    removed = 0
    for folder in _stim_dirs(bundle, segments):
        removed += _unlink(folder / name for name in names) > 0
    return removed


def clean_alignment(path, runs=None):
    """Remove the selected runs' rows (the whole file when runs is None)."""
    path = Path(path)
    if not path.is_file():
        return 0
    rows = read_tsv(path)
    if runs is None:
        path.unlink()
        return len(rows)
    selected = {(run.subject, run.session, run.segment) for run in runs}
    kept = [row for row in rows if tuple(row[k] for k in ROW_KEY) not in selected]
    if kept:
        from analysis.alignment import write_alignment

        write_alignment(kept, path)
    else:
        path.unlink()
    return len(rows) - len(kept)


def clean_index(bundle):
    return _unlink([Path(bundle) / "index.json"])


def prune_empty(bundle):
    """Remove empty run, stim and subject folders left behind by the clean steps."""
    bundle = Path(bundle)
    for folder in sorted(bundle.glob("**/"), key=lambda p: len(p.parts), reverse=True):
        if folder != bundle and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
