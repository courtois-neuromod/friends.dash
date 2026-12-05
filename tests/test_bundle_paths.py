from pathlib import Path

import pytest

from analysis.bundle_paths import atomic_output, run_ids
from analysis.selection import Run


def _run(subject, session, segment):
    return Run(subject, session, segment, int(segment[1:3]), segment[:6], segment[6], Path("x"))


def test_run_ids_first_viewing_is_segment():
    runs = [_run("sub-01", "ses-001", "s01e02a"), _run("sub-01", "ses-001", "s01e02b")]
    assert set(run_ids(runs).values()) == {"s01e02a", "s01e02b"}


def test_run_ids_repeat_numbered_in_session_order():
    late, early = _run("sub-01", "ses-009", "s01e02a"), _run("sub-01", "ses-002", "s01e02a")
    other = _run("sub-02", "ses-005", "s01e02a")
    ids = run_ids([late, other, early])
    assert (ids[early], ids[late], ids[other]) == ("s01e02a", "s01e02a_run-2", "s01e02a")


def test_atomic_output_renames_on_success(tmp_path):
    target = tmp_path / "a" / "file.bin"
    with atomic_output(target) as tmp:
        assert tmp.name == "file.bin.tmp"
        tmp.write_bytes(b"x")
    assert target.read_bytes() == b"x" and not tmp.exists()


def test_atomic_output_leaves_nothing_on_error(tmp_path):
    target = tmp_path / "file.bin"
    with pytest.raises(RuntimeError), atomic_output(target) as tmp:
        tmp.write_bytes(b"half")
        raise RuntimeError("interrupted")
    assert list(tmp_path.iterdir()) == []
