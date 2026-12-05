"""Bundle layout (where each output goes), run ids and atomic file output.

Layout (output_data/CONTENT.md): `atlas/<subject>/`, `stim/<segment>/`, `<subject>/<run>/`.
"""

import contextlib
import os
from collections import defaultdict
from pathlib import Path


def atlas_dir(bundle: Path, subject: str) -> Path:
    """One atlas per subject, built from that subject's own dseg."""
    return Path(bundle) / "atlas" / subject


def stim_dir(bundle: Path, segment: str) -> Path:
    return Path(bundle) / "stim" / segment


def run_dir(bundle: Path, subject: str, run_id: str) -> Path:
    return Path(bundle) / subject / run_id


def run_ids(runs) -> dict:
    """Map each Run to its bundle run id.

    The first viewing of a segment by a subject (in session order) is the segment id; the k-th
    one is `<segment>_run-k`. Seasons 1-6 have no repeated viewing, so every id is the segment.
    """
    ids, seen = {}, defaultdict(int)
    for run in sorted(runs, key=lambda r: (r.subject, r.session, r.segment)):
        seen[(run.subject, run.segment)] += 1
        count = seen[(run.subject, run.segment)]
        ids[run] = run.segment if count == 1 else f"{run.segment}_run-{count}"
    return ids


def tmp_path(path: Path) -> Path:
    """The temporary name `<name>.tmp` a file is written under before being renamed."""
    path = Path(path)
    return path.with_name(path.name + ".tmp")


@contextlib.contextmanager
def atomic_output(path: Path):
    """Yield `<name>.tmp` to write into; rename it to `path` on success, delete it on error.

    An interrupted step (ffmpeg killed, exception) never leaves a file that looks complete.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tmp_path(path)
    try:
        yield tmp
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, path)
