"""The task list in README.md / CLAUDE.md matches the real collection.

Stands in for `invoke verify`'s `task_list` check, which reads tasks.py statically and cannot
see the tasks imported from cndash (skipped in invoke.yaml for that reason).
"""

import importlib.util
import re
from pathlib import Path

from airoh.verify import documented_task_names
from invoke import Collection

ROOT = Path(__file__).resolve().parent.parent


def _task_names():
    spec = importlib.util.spec_from_file_location("friends_tasks", ROOT / "tasks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(Collection.from_module(module).task_names)


def test_every_task_is_documented_and_every_documented_task_exists():
    readme, claude = (ROOT / "README.md").read_text(), (ROOT / "CLAUDE.md").read_text()
    names = _task_names()
    assert len(names) > 30
    mentioned = set(re.findall(r"`([a-z][a-z0-9-]*[a-z0-9])`", readme))
    assert not names - mentioned, f"not in README.md: {sorted(names - mentioned)}"
    invoked = documented_task_names(readme + claude)  # `invoke <name>` in code spans
    assert not invoked - names - {"list"}, f"documented, not defined: {invoked - names}"
