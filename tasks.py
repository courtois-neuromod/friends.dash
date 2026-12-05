import sys
from pathlib import Path

from invoke import task

# analysis/ is imported lazily inside tasks, so `invoke --list` stays fast.
sys.path.insert(0, str(Path(__file__).parent))


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
@task
def fetch(c):
    """
    Retrieve all data assets (stub: Part 2 adds the CNeuroMod sources).

    Records what each asset resolved to in source_data/MANIFEST.json.
    """
    from airoh.provenance import record_sources

    print("TODO: no data sources defined yet (Part 2 adds the CNeuroMod sources).")
    record_sources(c)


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

    fetch(c)
    committed = Path(c.config.get("fixture_dir"))
    with tempfile.TemporaryDirectory() as tmp:
        rebuilt = Path(tmp) / "bundle"
        build_fixture(rebuilt, video=False, reuse_videos_from=committed)
        problems = validate(rebuilt) + compare_bundles(rebuilt, committed)
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("Smoke test complete.")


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


@task
def clean_source(c):
    """
    Remove all downloaded source data (stub).
    """
    print("TODO: no source data to clean yet (Part 2 adds it).")
