import sys
from pathlib import Path

from invoke import task

# analysis/ is imported lazily inside tasks, so `invoke --list` stays fast.
sys.path.insert(0, str(Path(__file__).parent))


# --------------------------------------------------------------------------- #
# Fetch helpers
# --------------------------------------------------------------------------- #
def _dataset_dir(c, name):
    """Where a `datasets:` entry is made available under source_data/."""
    return Path(c.config.get("datasets", {})[name]["output_dir"])


def _cneuromod_dir(c):
    return _dataset_dir(c, "cneuromod_all")


def _annotations_dir(c):
    return _dataset_dir(c, "friends_annotations")


def _friends_root(c):
    """The friends dataset inside the (symlinked) cneuromod.all superdataset."""
    return _cneuromod_dir(c) / c.config.get("friends", {}).get("dataset", "friends")


def _runs_tsv(c):
    return Path(c.config.get("source_data_dir")) / "runs.tsv"


def _availability_tsv(c):
    return Path(c.config.get("source_data_dir")) / "availability.tsv"


def _install_subdataset_once(path, dataset_root, strict=False):
    """Install a subdataset (no content) unless it is already installed.

    `airoh.datalad.install_subdataset` also runs `datalad update --merge` on an
    installed subdataset, which can move its commit inside the shared
    cneuromod.all checkout. Fetching must not change that checkout's pins, so an
    installed subdataset is left alone.
    """
    from airoh.datalad import install_subdataset

    if (Path(dataset_root) / path / ".git").exists():
        print(f"🫧 {path} already installed (left untouched).")
        return
    install_subdataset(path, dataset_root, strict=strict)


def _selected_runs(c, subject=None, season=None, episode=None):
    """Runs of the configured seasons, narrowed by the selection flags."""
    from analysis.selection import discover_runs, parse_selection, select_runs

    friends = c.config.get("friends", {})
    runs = discover_runs(_friends_root(c), friends.get("seasons", range(1, 7)))
    if not runs:
        print(f"❌ No BOLD sidecar found under {_friends_root(c) / 'bids'}.")
        print("   Run `invoke fetch-runs` first (and `invoke fetch-cneuromod` before it).")
        sys.exit(1)
    try:
        return select_runs(runs, parse_selection(subject, season, episode))
    except ValueError as error:
        print(f"❌ {error}")
        sys.exit(1)


_SELECTION_HELP = {
    "subject": "Comma-separated subjects, e.g. 01,02 or sub-01 (default: all).",
    "season": "Comma-separated seasons, e.g. 1,2 or s01 (default: all of 1-6).",
    "episode": "Comma-separated episodes, e.g. s01e02 (both halves) or s01e02a.",
}


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
@task(help={
    "source": "Existing cneuromod.all checkout to symlink instead of cloning "
              "(default: the `source:` key in invoke.yaml, ../cneuromod.all).",
})
def fetch_cneuromod(c, source=None):
    """
    Make the cneuromod.all superdataset available under source_data/.

    Symlinks an existing local checkout (or clones the remote when none is
    found). Tree only: no annexed content. Later fetch steps install
    subdatasets and get content *inside that checkout*, which is the intended
    sharing, not a side effect. No-op when source_data/cneuromod.all exists.
    """
    from airoh.datalad import install_dataset

    install_dataset(c, "cneuromod_all", source=source)


@task(help={**_SELECTION_HELP, "strict": "Fail if friends/bids cannot be installed."})
def fetch_runs(c, subject=None, season=None, episode=None, strict=False):
    """
    List the Friends BOLD runs and write source_data/runs.tsv.

    Installs friends/bids (no content; sidecars and events are plain git), then
    records per run: subject, session, segment, season, bold_volumes (from the
    sidecar's dcmmeta_shape[3]) and repetition_time. runs.tsv is a derived
    listing, regenerated on every call and gitignored. Season 7 is out of scope
    (no events, no timeseries).
    """
    from analysis.fetch_friends import write_runs_tsv

    _install_subdataset_once(
        f"{c.config.get('friends', {}).get('dataset', 'friends')}/bids",
        _cneuromod_dir(c), strict=strict,
    )
    runs = _selected_runs(c, subject, season, episode)
    n_rows = write_runs_tsv(_runs_tsv(c), runs)
    print(f"📝 {n_rows} runs written to {_runs_tsv(c)}")


def _friends_dataset(c):
    return c.config.get("friends", {}).get("dataset", "friends")


def _get_paths(c, relpaths, failures):
    """`datalad get` root-relative paths, tolerantly, remembering what fails.

    Mutates `failures` (the running set of paths this environment could not
    retrieve) and returns ``(present, fetched, skipped, failed)`` counts.
    """
    from airoh.datalad import datalad_get

    from analysis.fetch_friends import classify_attempts, split_pending

    root = _cneuromod_dir(c)
    present, to_attempt, skipped = split_pending(root, relpaths, failures)
    fetched, failed = set(), set()
    if to_attempt:
        datalad_get(to_attempt, root)
        fetched, failed = classify_attempts(root, to_attempt)
    failures |= failed
    failures -= fetched | set(present)
    return len(present), len(fetched), len(skipped), len(failed)


def _print_counts(label, counts):
    present, fetched, skipped, failed = counts
    print(f"   {label}: {present} present, {fetched} fetched, "
          f"{skipped} skipped (known failures), {failed} failed")


@task(help={**_SELECTION_HELP, "strict": "Fail if friends/timeseries cannot be installed."})
def fetch_timeseries(c, subject=None, season=None, episode=None, strict=False):
    """
    Retrieve the parcel timeseries (h5, dseg, mask) of the selected subjects.

    One h5 per subject holds every season, so --season / --episode only decide
    which subjects are needed. Installs friends/timeseries (no content), then
    gets the files of the configured parcellation. Content needs CNeuroMod S3
    credentials: without them this warns and skips (exit 0), remembering the
    failure in source_data/.fetch_failures.json. Adds `h5_trs` to runs.tsv for
    subjects whose h5 is present.
    """
    from airoh.datalad import load_known_failures, prefetch_pattern, save_known_failures

    from analysis.fetch_friends import update_runs_h5_trs

    friends = c.config.get("friends", {})
    root, dataset = _cneuromod_dir(c), _friends_dataset(c)
    parcellation = friends.get("parcellation", "cneuromod2026")
    runs = _selected_runs(c, subject, season, episode)
    subjects = {run.subject for run in runs}
    _install_subdataset_once(f"{dataset}/timeseries", root, strict=strict)

    source_dir = Path(c.config.get("source_data_dir"))
    failures = load_known_failures(source_dir)
    subdir = f"{dataset}/timeseries/timeseries/{parcellation}"
    totals = [0, 0, 0, 0]
    print(f"📥 Timeseries ({parcellation}) for {len(subjects)} subject(s): "
          f"{', '.join(sorted(subjects))}")
    for pattern in ("*_timeseries.h5", "*_dseg.nii.gz", "*_mask.nii.gz"):
        present, fetched, skipped, new_failures, resolved = prefetch_pattern(
            root, pattern, subdir=subdir, skip_set=failures,
            match=lambda path: path.parent.name in subjects,
        )
        failures |= new_failures
        failures -= resolved
        for index, value in enumerate((present, fetched, skipped, len(new_failures))):
            totals[index] += value
    save_known_failures(source_dir, failures)
    _print_counts("files", totals)
    if totals[2] or totals[3]:
        print("   Inaccessible content is expected without CNeuroMod S3 credentials; "
              "see source_data/CONTENT.md.")

    if _runs_tsv(c).is_file():
        summary = update_runs_h5_trs(_runs_tsv(c), _friends_root(c), parcellation)
        for sub, (n_runs, n_found, n_mismatch) in summary.items():
            print(f"   {sub}: h5_trs filled for {n_found}/{n_runs} runs, "
                  f"{n_mismatch} differ from bold_volumes")
        absent = sorted(subjects - set(summary))
        if absent:
            print(f"   h5 not present for {', '.join(absent)}: h5_trs left empty.")


@task(help={**_SELECTION_HELP, "strict": "Fail if friends/physprep cannot be installed."})
def fetch_physprep(c, subject=None, season=None, episode=None, strict=False):
    """
    Retrieve the physio files (preproc physio and events) of the selected runs.

    Installs friends/physprep (no content), then gets explicit paths for the
    selected runs only. A run with no physprep files (about 280 of the 1898
    BOLD runs) is reported as "no physio", not as a failure. Content retrieval
    warns and skips on failure (exit 0) and is remembered in
    source_data/.fetch_failures.json.
    """
    from airoh.datalad import load_known_failures, save_known_failures

    from analysis.fetch_friends import has_physio_entry, physio_relpaths

    root, dataset = _cneuromod_dir(c), _friends_dataset(c)
    runs = _selected_runs(c, subject, season, episode)
    _install_subdataset_once(f"{dataset}/physprep", root, strict=strict)

    source_dir = Path(c.config.get("source_data_dir"))
    failures = load_known_failures(source_dir)
    relpaths, no_physio = [], 0
    for run in runs:
        paths = physio_relpaths(dataset, run)
        if has_physio_entry(root, paths):
            relpaths += paths
        else:
            no_physio += 1
    print(f"📥 Physio for {len(runs)} run(s): {len(runs) - no_physio} with physio, "
          f"{no_physio} no physio")
    counts = _get_paths(c, relpaths, failures)
    save_known_failures(source_dir, failures)
    _print_counts("files", counts)
    if counts[2] or counts[3]:
        print("   Retrieval refused or unavailable without credentials; "
              "see source_data/CONTENT.md.")


@task(help={
    **_SELECTION_HELP,
    "all": "Fetch every selected segment's video even with no --season / --episode.",
    "strict": "Fail if friends.stimuli cannot be installed.",
})
def fetch_stimuli(c, subject=None, season=None, episode=None, all_=False, strict=False):
    """
    Retrieve the .mkv of the selected segments (about 580 MB each).

    Segments come from the selected runs, so --subject 04 never pulls seasons
    5-6. With no --season and no --episode this prints the segment count and
    estimated size and stops (exit 0) unless --all is passed. Installs the
    nested friends.stimuli subdataset (no recursion, no content). Content needs
    credentials: failures warn, skip and are cached.
    """
    from airoh.datalad import load_known_failures, save_known_failures

    from analysis.fetch_friends import stimuli_estimate, stimuli_guard, video_relpath
    from analysis.selection import segments_of

    segments = segments_of(_selected_runs(c, subject, season, episode))
    refusal = stimuli_guard(segments, season, episode, all_)
    if refusal:
        print(f"🛑 {refusal}")
        return
    root, dataset = _cneuromod_dir(c), _friends_dataset(c)
    _install_subdataset_once(f"{dataset}/bids/stimuli", root, strict=strict)

    n_segments, gigabytes = stimuli_estimate(segments)
    print(f"📥 Video: {n_segments} segment(s), up to {gigabytes:.1f} GB")
    source_dir = Path(c.config.get("source_data_dir"))
    failures = load_known_failures(source_dir)
    counts = _get_paths(c, [video_relpath(dataset, seg) for seg in segments], failures)
    save_known_failures(source_dir, failures)
    _print_counts("videos", counts)
    if counts[2] or counts[3]:
        print("   Videos need credentials; see source_data/CONTENT.md.")


@task(help={
    "source": "Existing friends_annotations clone to symlink instead of cloning.",
})
def fetch_annotations(c, source=None):
    """
    Make the public friends_annotations repository available under source_data/.

    Plain git (about 530 MB): installing the tree is retrieving the data. Its
    nested submodules (sourcedata/friends.stimuli, PySceneDetect) are never
    installed. Reports which configured annotation tracks exist.
    """
    from airoh.datalad import install_dataset

    install_dataset(c, "friends_annotations", source=source)
    root = _annotations_dir(c)
    for track in c.config.get("friends", {}).get("annotation_tracks", []):
        found = (root / "annotation_results" / track).is_dir()
        print(f"   {track}: {'found' if found else 'MISSING'}")


@task(help={
    **_SELECTION_HELP,
    "source": "Existing cneuromod.all checkout to symlink.",
    "annotations_source": "Existing friends_annotations clone to symlink.",
    "all": "Fetch videos even with no --season / --episode (about 580 MB per segment).",
    "strict": "Fail if a subdataset cannot be installed (content stays tolerant).",
})
def fetch(c, subject=None, season=None, episode=None, source=None,
          annotations_source=None, all_=False, strict=False):
    """
    Retrieve every source for the selection and record where it came from.

    Writes source_data/runs.tsv and source_data/availability.tsv (which lanes
    exist per segment) and source_data/MANIFEST.json. Retrieval only: no
    run-* step ever pulls.
    """
    from airoh.provenance import record_sources

    from analysis.fetch_friends import availability_rows, format_table, write_availability

    friends = c.config.get("friends", {})
    fetch_cneuromod(c, source=source)
    fetch_runs(c, subject=subject, season=season, episode=episode, strict=strict)
    fetch_timeseries(c, subject=subject, season=season, episode=episode, strict=strict)
    fetch_physprep(c, subject=subject, season=season, episode=episode, strict=strict)
    fetch_stimuli(c, subject=subject, season=season, episode=episode, all_=all_, strict=strict)
    fetch_annotations(c, source=annotations_source)

    runs = _selected_runs(c, subject, season, episode)
    rows = availability_rows(
        runs, _annotations_dir(c), friends.get("annotation_tracks", []),
        _friends_root(c), friends.get("parcellation", "cneuromod2026"),
    )
    write_availability(_availability_tsv(c), rows)
    print(format_table(rows))
    print(f"📝 availability written to {_availability_tsv(c)}")
    record_sources(c)
    print("✅ fetch complete.")


# --------------------------------------------------------------------------- #
# Pipeline
# --------------------------------------------------------------------------- #
@task(help={"force": "Delete every computed output first, then run from scratch."})
def run(c, force=False):
    """
    Full pipeline (stub: Part 3 adds the bundle-building steps).

    Does not call `run-fixture`: the fixture is a tracked test asset, not a
    computed output.
    """
    from airoh.provenance import record_run

    if force:
        print("--force: removing every computed output before running")
        clean(c)
    print("TODO: no pipeline steps yet (Part 3 adds them).")
    record_run(c, tasks="")


@task(help={"video": "Also re-encode the two fixture videos (depends on the ffmpeg build)."})
def run_fixture(c, video=False):
    """
    Regenerate the synthetic fixture bundle in tests/fixtures/bundle/.

    Deterministic, except video.mp4: it is committed and only re-encoded with
    --video. Not called by `run`, and `clean` never touches it: the fixture is
    a tracked test asset, not a computed output.
    """
    from analysis.fixture import build_fixture

    fixture_dir = Path(c.config.get("fixture_dir"))
    build_fixture(fixture_dir, video=video)
    print(f"Fixture written to {fixture_dir}")


@task(help={"bundle": "Path to the bundle directory to validate."})
def validate_bundle(c, bundle):
    """
    Validate any bundle against the format spec; exit non-zero on problems.
    """
    from analysis.bundle_validate import validate_bundle as validate

    problems = validate(Path(bundle))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print(f"{bundle}: no problem found.")


@task
def run_smoke(c):
    """
    Smoke test: build the fixture into a temp dir, validate it, and compare it
    byte for byte with the committed one (video.mp4 excluded).
    """
    import tempfile

    from analysis.bundle_validate import validate_bundle as validate
    from analysis.fixture import build_fixture, compare_bundles

    committed = Path(c.config.get("fixture_dir"))
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "bundle"
        build_fixture(rebuilt, video=False, video_from=committed)
        problems = validate(rebuilt) + compare_bundles(rebuilt, committed)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("Fixture leg complete.")
    _smoke_real_data(c)
    print("Smoke test complete.")


def _smoke_real_data(c):
    """Real-data leg: fetch the smoke run and check runs.tsv, h5 and physio agree.

    Skipped with a message when the smoke subject's h5 is not present locally.
    Video is not fetched here (580 MB, credentialed). Rewrites runs.tsv for the
    smoke selection only.
    """
    from analysis.fetch_friends import (
        has_physio_entry,
        is_present,
        physio_relpaths,
        read_h5_trs,
        read_tsv,
        timeseries_present,
    )
    from analysis.selection import discover_runs

    friends = c.config.get("friends", {})
    smoke = friends.get("smoke", {})
    subject, segment = f"sub-{smoke['subject']}", smoke["segment"]
    parcellation = friends.get("parcellation", "cneuromod2026")
    if not timeseries_present(_friends_root(c), subject, parcellation):
        print(f"Real-data leg skipped: no {parcellation} h5 for {subject} under "
              f"{_friends_root(c)} (needs the local cneuromod.all and S3 access).")
        return

    fetch_runs(c, subject=smoke["subject"], episode=segment, strict=True)
    fetch_timeseries(c, subject=smoke["subject"], episode=segment, strict=True)
    fetch_physprep(c, subject=smoke["subject"], episode=segment, strict=True)

    rows = [r for r in read_tsv(_runs_tsv(c))
            if r["subject"] == subject and r["segment"] == segment]
    problems = []
    if not rows:
        problems.append(f"runs.tsv has no row for {subject} {segment}")
    for row in rows:
        h5_dir = _friends_root(c) / "timeseries" / "timeseries" / parcellation / subject
        h5_path = next(p for p in sorted(h5_dir.glob("*_timeseries.h5")) if is_present(p))
        trs = read_h5_trs(h5_path, [row]).get((row["session"], row["segment"]))
        if trs is None:
            problems.append(f"{h5_path.name}: no key for {row['session']} {segment}")
        elif trs != int(row["bold_volumes"]) or row["h5_trs"] != str(trs):
            problems.append(f"{segment}: h5 has {trs} TRs, runs.tsv bold_volumes "
                            f"{row['bold_volumes']}, h5_trs {row['h5_trs']!r}")
        run = next(r for r in discover_runs(_friends_root(c), [int(segment[1:3])])
                   if (r.subject, r.session, r.segment) == (subject, row["session"], segment))
        paths = physio_relpaths(_friends_dataset(c), run)
        if not has_physio_entry(_cneuromod_dir(c), paths):
            print(f"   {segment} {row['session']}: no physio for this run (not a failure).")
        elif all(is_present(_cneuromod_dir(c) / p) for p in paths):
            print(f"   {segment} {row['session']}: physio files present.")
        else:
            print(f"   {segment} {row['session']}: physio retrieval refused or unavailable "
                  "(warning, not a failure).")
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("Real-data leg complete.")


@task(help={
    "skip": "Comma-separated check names to skip.",
    "strict": "Treat warnings as failures.",
})
def verify(c, skip=None, strict=False):
    """
    Check that the code, config, data and docs still agree.

    Run this before committing. It is deliberately NOT part of `run`:
    reproducing results should never depend on documentation hygiene. See
    CLAUDE.md, "Verification", for what each check covers.
    """
    from airoh.verify import verify as airoh_verify
    airoh_verify(c, skip=skip, strict=strict)


# --------------------------------------------------------------------------- #
# Clean
# --------------------------------------------------------------------------- #
@task
def clean(c):
    """
    Remove all computed outputs (stub). Never touches tests/fixtures/.
    """
    print("TODO: no outputs to clean yet (Part 3 adds them).")


def _remove_source(c, name, is_clone):
    from analysis.fetch_friends import remove_link_or_tree

    path = _dataset_dir(c, name)
    outcome = remove_link_or_tree(path, is_clone=is_clone)
    print(f"{path}: {outcome}")


@task
def clean_cneuromod(c):
    """
    Remove the source_data/cneuromod.all symlink (never its target).
    """
    _remove_source(c, "cneuromod_all", is_clone=False)


@task
def clean_annotations(c):
    """
    Remove the friends_annotations clone (or symlink) under source_data/.
    """
    _remove_source(c, "friends_annotations", is_clone=True)


@task
def clean_source(c):
    """
    Remove all downloaded source data: both datasets and the derived listings.

    Never drops or removes anything inside the shared cneuromod.all checkout.
    """
    clean_cneuromod(c)
    clean_annotations(c)
    for listing in (_runs_tsv(c), _availability_tsv(c)):
        listing.unlink(missing_ok=True)
