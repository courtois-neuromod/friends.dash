import os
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


def _asset_path(c, name):
    entry = c.config.get("files", {})[name]
    return Path(entry.get("output_file") or entry.get("output_dir"))


@task
def fetch_parcel_labels(c):
    """
    Write source_data/cneuromod2026_parcels.tsv (atlas_label, name, network).

    Cortical names from nilearn's Schaefer 2018 (1000 parcels, 7 networks), then
    subcortex_Tian_<n> (1001-1050) and cerebellum_Nettekoven_<n> (above 1050),
    restricted to the labels of the smoke subject's dseg and checked against the
    expected per-network counts. Needs that dseg (`fetch-timeseries`) and network
    access for nilearn (cached under source_data/nilearn). No-op if present.
    """
    from analysis.parcel_labels import write_parcel_labels
    from analysis.sources import dseg_path

    target = _asset_path(c, "parcel_labels")
    if target.is_file():
        print(f"🫧 {target} already there.")
        return
    friends = c.config.get("friends", {})
    subject = f"sub-{friends.get('smoke', {}).get('subject', '01')}"
    dseg = dseg_path(_friends_root(c), subject, friends.get("parcellation", "cneuromod2026"))
    if dseg is None:
        print(f"🛑 No dseg for {subject}: run `invoke fetch-timeseries --subject "
              f"{subject[4:]}` first.")
        return
    write_parcel_labels(target, _asset_path(c, "template_t1"), dseg_path=dseg)
    print(f"📝 {target} written from {dseg.name}")


@task
def fetch_template(c):
    """
    Download the ICBM152 2009 T1 template (nilearn) into source_data/nilearn/.

    The symmetric 09a template, used only as the atlas background under an
    asymmetric 09c parcellation: a cosmetic mismatch. No-op if cached.
    """
    from analysis.parcel_labels import fetch_template as fetch_icbm152

    print(f"📥 template T1: {fetch_icbm152(_asset_path(c, 'template_t1'))}")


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
    fetch_template(c)
    fetch_parcel_labels(c)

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
def _settings(c, smoke=False, bundle=None):
    """The steps' settings from invoke.yaml (bundle dir overridable for run-smoke)."""
    from analysis.pipeline import Settings

    friends, cfg = c.config.get("friends", {}), c.config.get("bundle", {})
    return Settings(
        bundle=Path(bundle or cfg.get("dir", "output_data/bundle")),
        friends_root=_friends_root(c), annotations_root=_annotations_dir(c),
        parcellation=friends.get("parcellation", "cneuromod2026"),
        labels_tsv=_asset_path(c, "parcel_labels"),
        template_dir=_asset_path(c, "template_t1"),
        alignment_file=Path(cfg.get("alignment_file", "output_data/alignment.tsv")),
        clip_z=float(cfg.get("clip_z", 4.0)), physio=dict(cfg.get("physio", {})),
        video=dict(cfg.get("video", {})), alignment=dict(cfg.get("alignment", {})),
        event_tracks=tuple(friends.get("event_tracks", ("scenes", "shots", "speech"))),
        gaze_track=friends.get("gaze_model", "DeepgazeMr"), smoke=smoke,
        audio_rate_hz=float(friends.get("audio_envelope", {}).get("rate_hz", 50)),
        surface=dict(cfg.get("surface", {})),
    )


def _step_runs(c, subject=None, season=None, episode=None, smoke=False):
    """Selected runs (--smoke = the friends.smoke subject and segment) and their run ids."""
    from analysis.bundle_paths import run_ids

    if smoke:
        smoke_cfg = c.config.get("friends", {}).get("smoke", {})
        subject, season, episode = smoke_cfg["subject"], None, smoke_cfg["segment"]
    runs = _selected_runs(c, subject, season, episode)
    return runs, run_ids(runs)


_STEP_HELP = {**_SELECTION_HELP,
              "smoke": "Only the friends.smoke run (sub-01 s01e02a), video cut to 60 s."}


def _report(counts, step):
    print(f"✅ {counts.line(step)}")
    return counts


@task(help=_STEP_HELP)
def run_atlas(c, subject=None, season=None, episode=None, smoke=False, bundle=None):
    """
    Build atlas/<subject>/ (labels.png, bg.png, surface pictures, parcels.json) from each dseg.
    """
    from analysis.pipeline import atlas_step

    runs, _ = _step_runs(c, subject, season, episode, smoke)
    subjects = sorted({run.subject for run in runs})
    return _report(atlas_step(_settings(c, smoke, bundle), subjects), "run-atlas")


@task(help=_STEP_HELP)
def run_brain(c, subject=None, season=None, episode=None, smoke=False, bundle=None):
    """
    Build <subject>/<run>/brain.bin: z-scored parcel timeseries on acquisition time.
    """
    from analysis.pipeline import brain_step

    runs, ids = _step_runs(c, subject, season, episode, smoke)
    return _report(brain_step(_settings(c, smoke, bundle), runs, ids), "run-brain")


@task(help=_STEP_HELP)
def run_physio(c, subject=None, season=None, episode=None, smoke=False, bundle=None):
    """
    Build <subject>/<run>/physio.bin (PPG ECG RSP EDA at 50 Hz, QC, peak events).
    """
    from analysis.pipeline import physio_step

    runs, ids = _step_runs(c, subject, season, episode, smoke)
    return _report(physio_step(_settings(c, smoke, bundle), runs, ids), "run-physio")


@task(help=_STEP_HELP)
def run_video(c, subject=None, season=None, episode=None, smoke=False, bundle=None):
    """
    Encode stim/<segment>/video.mp4 (640x480 H.264) for segments whose mkv is on disk.
    """
    from analysis.pipeline import video_step
    from analysis.selection import segments_of

    runs, _ = _step_runs(c, subject, season, episode, smoke)
    return _report(video_step(_settings(c, smoke, bundle), segments_of(runs)), "run-video")


@task(help=_STEP_HELP)
def run_events(c, subject=None, season=None, episode=None, smoke=False, bundle=None):
    """
    Build stim/<segment>/events.json and gaze_model.* (needs video.mp4).
    """
    from analysis.pipeline_stim import events_step
    from analysis.selection import segments_of

    runs, _ = _step_runs(c, subject, season, episode, smoke)
    return _report(events_step(_settings(c, smoke, bundle), segments_of(runs)), "run-events")


@task(help={**_STEP_HELP, "strict": "Exit 1 if any run is flagged."})
def run_alignment(c, subject=None, season=None, episode=None, smoke=False, strict=False):
    """
    Add the selected runs to output_data/alignment.tsv (durations, speech-BOLD lag).
    """
    from analysis.fetch_friends import read_tsv
    from analysis.pipeline_stim import alignment_step

    settings = _settings(c, smoke)
    runs, _ = _step_runs(c, subject, season, episode, smoke)
    counts = _report(alignment_step(settings, runs), "run-alignment")
    if strict and settings.alignment_file.is_file():
        wanted = {(r.subject, r.session, r.segment) for r in runs}
        flagged = [row for row in read_tsv(settings.alignment_file)
                   if (row["subject"], row["session"], row["segment"]) in wanted
                   and row["status"] == "flagged"]
        if flagged:
            print(f"❌ --strict: {len(flagged)} flagged run(s)")
            sys.exit(1)
    return counts


@task(help={"bundle": "Bundle directory (default: bundle.dir in invoke.yaml)."})
def run_index(c, bundle=None):
    """
    Rewrite index.json from the bundle on disk, then validate the whole bundle.
    """
    from analysis.pipeline_stim import index_step

    problems = index_step(_settings(c, bundle=bundle))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("✅ run-index: index.json written, bundle valid.")


def _player_cfg(c):
    cfg = c.config.get("player", {}) or {}
    return {"src": cfg.get("src", "player"), "dir": cfg.get("dir", "output_data/player"),
            "port": cfg.get("port", 8000)}


@task(help={"bundle_url": "URL of the bundle, relative to the player (default: bundle/)."})
def run_player(c, bundle_url="bundle/"):
    """
    Build the static player into player.dir (output_data/player).

    Idempotent: skipped when index.html is already there, so edits to player/ need
    `clean-player` first (`serve` always rebuilds).
    """
    from analysis.player_build import build_player

    cfg = _player_cfg(c)
    if (Path(cfg["dir"]) / "index.html").is_file():
        print(f"🫧 run-player: {cfg['dir']} already built (clean-player to rebuild).")
        return
    if not Path(cfg["src"]).is_dir():
        print(f"🫧 run-player: no {cfg['src']}/ source directory, nothing to build.")
        return
    build_player(cfg["src"], cfg["dir"], bundle_url=bundle_url)
    print(f"✅ run-player: player built in {cfg['dir']}")


@task
def clean_player(c):
    """Remove the built player (output_data/player)."""
    import shutil

    out = Path(_player_cfg(c)["dir"])
    existed = out.exists()
    shutil.rmtree(out, ignore_errors=True)
    print(f"🧹 clean-player: {'removed' if existed else 'nothing to remove'}")


@task(help={
    "bundle": "Bundle directory to serve (default: bundle.dir in invoke.yaml).",
    "fixture": "Serve the committed synthetic bundle (fixture_dir) instead.",
    "demo": "Serve the demo bundle (demo.dir) with the demo.player config overrides.",
    "port": "Port (default: player.port).",
    "host": "Interface to bind (default 127.0.0.1: the data is registered-access).",
})
def serve(c, bundle=None, fixture=False, demo=False, port=None, host="127.0.0.1"):
    """
    Rebuild the player, then serve it with the bundle under /bundle/.

    Always rebuilds output_data/player from player/. With --demo, serves the demo bundle
    and builds the player with the `demo.player` overrides of invoke.yaml. Not part of `run`.
    """
    from analysis.player_build import build_player
    from analysis.serve import make_server

    cfg = _player_cfg(c)
    demo_cfg = _demo_cfg(c)
    if demo:
        bundle_dir = Path(bundle or demo_cfg.get("dir", "output_data/demo"))
    else:
        bundle_dir = Path(c.config.get("fixture_dir") if fixture else
                          (bundle or c.config.get("bundle", {}).get("dir", "output_data/bundle")))
    if not bundle_dir.is_dir():
        print(f"❌ Bundle directory not found: {bundle_dir} "
              "(run `invoke run`, `invoke run-demo`, or use --fixture).")
        sys.exit(1)
    build_player(cfg["src"], cfg["dir"], bundle_url="bundle/",
                 config_overrides=dict(demo_cfg.get("player", {})) if demo else None)
    wanted = int(port or cfg["port"])
    server = make_server(cfg["dir"], bundle_dir, host, wanted, fallback=20)
    if server.server_port != wanted:
        print(f"Port {wanted} is busy; using {server.server_port} instead.")
    print(f"🌐 Player: http://{host}:{server.server_port}/  (bundle: {bundle_dir}; Ctrl-C stops)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped.")
    finally:
        server.server_close()


def _demo_cfg(c):
    return c.config.get("demo", {}) or {}


def _demo_settings(c, bundle=None, demo=None):
    """DemoSettings from the `demo:` block (dseg and template found like the atlas step)."""
    from analysis.demo import settings_from_config
    from analysis.pipeline import template_t1
    from analysis.sources import dseg_path

    cfg = _demo_cfg(c)
    subjects = [f"sub-{str(s).removeprefix('sub-')}" for s in cfg["subjects"]]
    parcellation = c.config.get("friends", {}).get("parcellation", "cneuromod2026")
    dsegs = {s: dseg_path(_friends_root(c), s, parcellation) for s in subjects}
    return settings_from_config(
        cfg, bundle or _bundle_dir(c), demo or cfg["dir"], subjects, cfg["clips"], dsegs,
        template_t1(_asset_path(c, "template_t1")))


def _print_pinned_starts(settings, starts):
    """The chosen start of each clip, as lines to paste into `demo.clips` of invoke.yaml."""
    print("start_s of each clip (paste into demo.clips of invoke.yaml once reviewed):")
    for entry in settings.clips:
        if entry["segment"] in starts:
            print(f"    - {{segment: {entry['segment']}, "
                  f"start_s: {starts[entry['segment']]:g}}}")


@task(help={
    "strict": "Exit 1 if any clip was skipped because a full-bundle input is missing.",
    "bundle": "Full bundle to cut the demo from (default: bundle.dir in invoke.yaml).",
    "demo": "Where to write the demo (default: demo.dir in invoke.yaml).",
})
def run_demo(c, strict=False, bundle=None, demo=None):
    """
    Build the public demo bundle (demo.dir) from the full bundle, then check it.

    Idempotent by existence: skipped when `<demo>/index.json` exists (`clean-demo` first
    to rebuild). A clip whose inputs are not in the full bundle is skipped with the
    `fetch` and `run` commands that produce them. NOT called by `run` or `clean`: the demo
    is a tracked release artifact built from a fixed clip list (like the fixture), so
    `run --force` on a selection must never delete or rebuild it.
    """
    from analysis.demo import build_demo
    from analysis.demo_check import check_demo
    from analysis.index import write_index

    settings = _demo_settings(c, bundle, demo)
    if (settings.demo_dir / "index.json").is_file():
        print(f"🫧 run-demo: {settings.demo_dir} already built (clean-demo to rebuild).")
        return
    counts = build_demo(settings)
    print(f"✅ {counts.line('run-demo')}")
    if not counts.built:
        sys.exit(1 if strict and counts.skipped else 0)
    write_index(settings.demo_dir, kind="demo", time_scale=settings.time_scale,
                source_starts=counts.starts)
    problems = check_demo(settings.demo_dir, _demo_cfg(c))
    for problem in problems:
        print(f"PROBLEM: {problem}")
    _print_pinned_starts(settings, counts.starts)
    if counts.skipped:
        print("Some clips were skipped: `clean-demo`, then `run-demo` again once built.")
    sys.exit(1 if problems or (strict and counts.skipped) else 0)


@task(help={"demo": "Demo directory to remove (default: demo.dir in invoke.yaml)."})
def clean_demo(c, demo=None):
    """
    Remove the demo bundle (demo.dir).

    NOT called by `clean`: the demo is a tracked release artifact built from a fixed clip
    list, so a routine `clean` must never delete it.
    """
    import shutil

    out = Path(demo or _demo_cfg(c).get("dir", "output_data/demo"))
    existed = out.exists()
    shutil.rmtree(out, ignore_errors=True)
    print(f"🧹 clean-demo: {'removed' if existed else 'nothing to remove'}")


@task
def run_demo_player(c):
    """
    Build the standalone demo player (demo.player_dir, output_data/demo_player).

    The player/ sources plus the pinned brainsprite.js and a config.json made of the
    `demo.player` overrides, bundle URL `bundle/`. A tracked release
    artifact: cneuromod.dash copies it to site/<id>/ and the demo bundle to site/<id>/bundle/.
    Idempotent by existence (`clean-demo-player` first to rebuild). NOT part of `run` or `clean`.
    """
    from analysis.player_build import build_player

    cfg, demo_cfg = _player_cfg(c), _demo_cfg(c)
    out = Path(demo_cfg.get("player_dir", "output_data/demo_player"))
    if (out / "index.html").is_file():
        print(f"🫧 run-demo-player: {out} already built (clean-demo-player to rebuild).")
        return
    build_player(cfg["src"], out, bundle_url="bundle/",
                 config_overrides=dict(demo_cfg.get("player", {})))
    print(f"✅ run-demo-player: demo player built in {out}")


@task
def clean_demo_player(c):
    """Remove the demo player (demo.player_dir). NOT called by `clean`."""
    import shutil

    out = Path(_demo_cfg(c).get("player_dir", "output_data/demo_player"))
    existed = out.exists()
    shutil.rmtree(out, ignore_errors=True)
    print(f"🧹 clean-demo-player: {'removed' if existed else 'nothing to remove'}")


@task(help={**_STEP_HELP, "force": "Clean the selection's outputs first, then run."})
def run(c, subject=None, season=None, episode=None, smoke=False, force=False):
    """
    Full pipeline: atlas, brain, physio, video, events, alignment, index.

    Steps are called in the body (not pre=), so the flags reach each of them.
    Does not call `run-fixture`: the fixture is a tracked test asset.
    """
    from airoh.provenance import record_run

    selection = {"subject": subject, "season": season, "episode": episode, "smoke": smoke}
    if force:
        print("--force: removing the selection's outputs before running")
        clean(c, subject=subject, season=season, episode=episode, smoke=smoke)
    for step in (run_atlas, run_brain, run_physio, run_video, run_events):
        step(c, **selection)
    run_alignment(c, **selection)
    run_index(c)
    run_player(c)
    record_run(c, tasks="run-atlas run-brain run-physio run-video run-events "
                        "run-alignment run-index run-player")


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
    Smoke test: fixture leg, demo leg, then a real-data leg when sub-01's h5 is local.

    Fixture leg: rebuild the fixture into a temp dir, validate it and compare it
    byte for byte with the committed one (video.mp4 excluded). Demo leg: build a tiny
    demo from the committed fixture and check it (needs ffmpeg). Real-data leg:
    check the fetched smoke run, then build it (run --smoke) into a temp bundle
    and validate it; video and events only when the smoke mkv is on disk.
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
    _smoke_demo(c)
    _smoke_player(c)
    _smoke_real_data(c)
    print("Smoke test complete.")


def _smoke_demo(c):
    """Demo leg: cut a tiny demo from the committed fixture bundle and check it.

    Clip of 4 s played 2x faster, atlas copied (no dseg), small video. Needs ffmpeg.
    """
    import shutil
    import tempfile

    from analysis.demo import FIXTURE_DEMO, build_demo, settings_from_config
    from analysis.demo_check import check_demo
    from analysis.index import write_index

    if shutil.which("ffmpeg") is None:
        print("Demo leg skipped: ffmpeg not on PATH.")
        return
    fixture = Path(c.config.get("fixture_dir"))
    with tempfile.TemporaryDirectory() as tmp:
        settings = settings_from_config(FIXTURE_DEMO, fixture, Path(tmp) / "demo", ["sub-01"],
                                        [{"segment": "s01e01a", "start_s": 6.0}])
        counts = build_demo(settings)
        write_index(settings.demo_dir, kind="demo", time_scale=settings.time_scale,
                    source_starts=counts.starts)
        problems = check_demo(settings.demo_dir, FIXTURE_DEMO)
        if not counts.built:
            problems.append("demo leg: nothing was built")
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("Demo leg complete.")


def _smoke_player(c):
    """Player leg: build the player into a temp dir and run the node tests against it."""
    import shutil
    import subprocess
    import tempfile

    from analysis.player_build import build_player

    cfg = _player_cfg(c)
    if not Path(cfg["src"]).is_dir():
        print(f"Player leg skipped: no {cfg['src']}/ directory yet.")
        return
    with tempfile.TemporaryDirectory() as tmp:
        build_player(cfg["src"], Path(tmp) / "player")
        tests = Path("tests/js")
        if shutil.which("node") is None:
            print("Player leg: built OK; node tests skipped (node not on PATH).")
            return
        if not tests.is_dir() or not any(tests.glob("*.test.*js")):
            print("Player leg: built OK; node tests skipped (no tests/js test files yet).")
            return
        # node 24 reads a directory argument as a module path: pass the files.
        files = sorted(str(p) for p in tests.glob("*.test.mjs"))
        result = subprocess.run(["node", "--test", *files],
                                env={**os.environ, "PLAYER_DIR": str(Path(tmp) / "player")})
    if result.returncode:
        print("PROBLEM: node tests failed")
        sys.exit(1)
    print("Player leg complete.")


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
    _smoke_bundle(c)
    print("Real-data leg complete.")


def _smoke_bundle(c):
    """Build the smoke run into a temporary bundle (alignment row included) and validate it.

    Without the smoke segment's mkv, only atlas, brain and physio are built and checked.
    """
    import tempfile

    from analysis.fetch_friends import read_tsv, video_present
    from analysis.pipeline_stim import alignment_step, index_step

    segment = c.config.get("friends", {})["smoke"]["segment"]
    has_video = video_present(_friends_root(c), segment)
    with tempfile.TemporaryDirectory() as tmp:
        steps = [run_atlas, run_brain, run_physio] + ([run_video, run_events] if has_video else [])
        built = [step(c, smoke=True, bundle=tmp) for step in steps]
        settings = _settings(c, smoke=True, bundle=tmp)
        settings.alignment_file = Path(tmp) / "alignment.tsv"
        alignment_step(settings, _step_runs(c, smoke=True)[0])
        rows = read_tsv(settings.alignment_file) if settings.alignment_file.is_file() else []
        problems = [f"{step.__name__}: nothing built" for step, counts in zip(steps, built)
                    if counts.built == 0] + index_step(settings)
        problems += [f"alignment {row['segment']}: {row['status']} {row['flags']}"
                     for row in rows if row["status"] != "ok"]
    if not has_video:
        print(f"   no mkv for {segment}: video, events and gaze_model not built or checked.")
    for problem in problems:
        print(f"PROBLEM: {problem}")
    if problems:
        sys.exit(1)
    print("Smoke bundle built and valid.")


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
def _clean_selection(c, subject, season, episode, smoke):
    """(runs, ids) for a selection, or (None, None) for "everything" (no flags)."""
    if not (subject or season or episode or smoke):
        return None, None
    return _step_runs(c, subject, season, episode, smoke)


def _bundle_dir(c):
    return Path(c.config.get("bundle", {}).get("dir", "output_data/bundle"))


@task(help=_STEP_HELP)
def clean_atlas(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove atlas/<subject>/ for the selection (all atlases without flags).
    """
    from analysis.pipeline_clean import clean_atlas as remove

    runs, _ = _clean_selection(c, subject, season, episode, smoke)
    subjects = None if runs is None else sorted({run.subject for run in runs})
    print(f"🧹 clean-atlas: {remove(_bundle_dir(c), subjects)} removed")


def _clean_lane(c, lane, filename, selection):
    from analysis.pipeline_clean import clean_lane

    runs, ids = _clean_selection(c, *selection)
    print(f"🧹 clean-{lane}: {clean_lane(_bundle_dir(c), lane, filename, runs, ids)} removed")


@task(help=_STEP_HELP)
def clean_brain(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove brain.bin and its meta.json entry for the selection.
    """
    _clean_lane(c, "brain", "brain.bin", (subject, season, episode, smoke))


@task(help=_STEP_HELP)
def clean_physio(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove physio.bin and the `physio` key of meta.json for the selection.
    """
    _clean_lane(c, "physio", "physio.bin", (subject, season, episode, smoke))


def _clean_segments(c, selection):
    from analysis.selection import segments_of

    runs, _ = _clean_selection(c, *selection)
    return None if runs is None else segments_of(runs)


@task(help=_STEP_HELP)
def clean_video(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove stim/<segment>/video.mp4 for the selection's segments.
    """
    from analysis.pipeline_clean import clean_video as remove

    segments = _clean_segments(c, (subject, season, episode, smoke))
    print(f"🧹 clean-video: {remove(_bundle_dir(c), segments)} removed")


@task(help=_STEP_HELP)
def clean_events(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove events.json and gaze_model.* for the selection's segments.
    """
    from analysis.pipeline_clean import clean_events as remove

    segments = _clean_segments(c, (subject, season, episode, smoke))
    print(f"🧹 clean-events: {remove(_bundle_dir(c), segments)} segment(s) cleaned")


@task(help=_STEP_HELP)
def clean_alignment(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove the selection's rows from alignment.tsv (the whole file without flags).
    """
    from analysis.pipeline_clean import clean_alignment as remove

    runs, _ = _clean_selection(c, subject, season, episode, smoke)
    path = Path(c.config.get("bundle", {}).get("alignment_file", "output_data/alignment.tsv"))
    print(f"🧹 clean-alignment: {remove(path, runs)} row(s) removed")


@task
def clean_index(c):
    """
    Remove index.json (rewritten by every run-index).
    """
    from analysis.pipeline_clean import clean_index as remove

    print(f"🧹 clean-index: {remove(_bundle_dir(c))} removed")


@task(help=_STEP_HELP)
def clean(c, subject=None, season=None, episode=None, smoke=False):
    """
    Remove computed outputs (the selection's, or all of them without flags).

    Never touches tests/fixtures/ or source_data/.
    """
    from analysis.pipeline_clean import prune_empty

    selection = {"subject": subject, "season": season, "episode": episode, "smoke": smoke}
    for step in (clean_atlas, clean_brain, clean_physio, clean_video, clean_events,
                 clean_alignment):
        step(c, **selection)
    clean_index(c)
    if not (subject or season or episode or smoke):
        clean_player(c)
    if _bundle_dir(c).is_dir():
        prune_empty(_bundle_dir(c))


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
    Remove all downloaded source data: datasets, nilearn assets, derived listings.

    Never drops or removes anything inside the shared cneuromod.all checkout.
    """
    import shutil

    clean_cneuromod(c)
    clean_annotations(c)
    _asset_path(c, "parcel_labels").unlink(missing_ok=True)
    shutil.rmtree(_asset_path(c, "template_t1"), ignore_errors=True)
    for listing in (_runs_tsv(c), _availability_tsv(c)):
        listing.unlink(missing_ok=True)
