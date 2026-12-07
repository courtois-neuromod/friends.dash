"""friends.dash tasks: the shared dashboard tasks of cndash, plus the Friends annotations.

Everything generic (fetch-*, run-*, clean-*, run-demo, serve, run-smoke, ...) lives in the
pinned `cndash` package (cneuromod.dash.code); the Friends adapter is analysis/dataset.py.
"""

import sys
from pathlib import Path

from cndash.tasks import *  # noqa: F403
from cndash.tasks import __all__ as _shared
from invoke import task

sys.path.insert(0, str(Path(__file__).parent))


@task(help={"source": "Existing friends_annotations clone to symlink instead of cloning."})
def fetch_annotations(c, source=None):
    """
    Make the public friends_annotations repository available under source_data/.

    Plain git (about 530 MB): installing the tree is retrieving the data. Its nested
    submodules (sourcedata/friends.stimuli, PySceneDetect) are never installed. Reports which
    annotation tracks exist. `fetch` calls it through the adapter's `extra_fetch`.
    """
    from analysis.dataset import extra_fetch

    extra_fetch(c, source=source)


@task
def clean_annotations(c):
    """
    Remove the friends_annotations clone (or symlink) under source_data/.
    """
    from analysis.dataset import extra_clean_source

    extra_clean_source(c)


@task(help={
    "skip": "Comma-separated check names to skip.",
    "strict": "Treat warnings as failures.",
})
def verify(c, skip=None, strict=False):
    """
    Check that the code, config, data and docs still agree (not part of `run`).
    """
    from airoh.verify import verify as airoh_verify

    airoh_verify(c, skip=skip, strict=strict)


__all__ = [*_shared, "clean_annotations", "fetch_annotations", "verify"]
