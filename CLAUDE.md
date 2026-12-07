# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

`friends.dash` builds the data bundle behind a dashboard that plays CNeuroMod *Friends* viewing
sessions: video, parcellated BOLD, physiology, gaze and annotations on one clock. It is an
[`airoh`](https://pypi.org/project/airoh/) project (an [`invoke`](https://www.pyinvoke.org/)
pipeline). All inputs are registered-access CNeuroMod data.

**Status (Parts 0 to 5 done, Part 6 in progress: friends.dash side done):** the bundle
format (`0.6.0`), its validator and a small synthetic fixture exist; `fetch` retrieves everything
for a selection (cneuromod.all link, run list, parcel timeseries, physio, video, annotations,
nilearn template and parcel names); `run` builds the bundle for a selection under
`output_data/bundle/` plus the `output_data/alignment.tsv` report; the static player in `player/`
plays a run with every lane on the video clock (`invoke serve`); `run-demo` cuts the small public
demo bundle (`output_data/demo/`) out of the full bundle. Next: cneuromod.dash integration (Part 6; `run-demo-player` builds what it embeds).

## Player

`player/` is vanilla ES modules, no framework, no build step, no third-party request (the
`tests/test_player_build.py` rule, the same as cneuromod.dash's). Pure modules (`bundle`,
`timeline`, `state`, `plot`, `colormap`) are tested with `node --test` through
`tests/test_player_js.py`; the UI (`main`, `transport`, `selectors`, `lanes/*`) is checked in a
browser. Everything that differs between the full player and the demo goes in `config.json`.
`config.embedded: true` hides the `<h1>` and trims the outer padding, for a host page that frames the player; nothing else changes. No build sets it today (cneuromod.dash links to the demo instead of framing it).
`autoplay` starts the first run loaded (the video is muted); `default_parcel` is the parcel shown
when the address names none: column index 174, `7Networks_LH_DorsAttn_Post_3`, the parcel that
holds most of the left FFA (59% of sub-03's fLoc ROI, 49% of the Kanwisher group parcel). `shift_by_default` starts with the brain display shifted by
`hemodynamic_shift_s`. `text_tracks` (default `["speech"]`) are interval tracks drawn as a ticker in
the parcel lane: each sentence is stretched over its speaking time so the text being said sits at
the cursor (`tickerLayout` / `tickerAt` in `timeline.js`); that row's x axis is text, not time,
and a click on it seeks to when the clicked text is said. The demo's `default_speed` is 0.25, which is 1x real time at `time_scale` 4.
The video lane draws three annotation tracks over the picture, as DOM overlays sized to the
displayed frame: the active sentence as a karaoke subtitle, the active scene as a chip (top left), and a
`CUT` badge plus frame outline that fades over 0.5 real seconds after each shot cut (`flashAt`,
a function of t only, so a paused frame shows the same state). `video_events` (default
`{"subtitle": "speech", "label": "scenes", "flash": "shots"}`) maps each role to a track id;
tracks are filtered by `tracks` first, and an overlay takes its row's colour in the parcel lane
(`trackColor` in `timeline.js`). The subtitle is one `<span class="word">` per word, filled
left to right in that colour as the word is said (`--fill` on a `background-clip: text`
gradient, set only on words whose fill changed): `wordTimes` reads the event's `words` (format
`0.6.0`) or, without them, shares the sentence time out by word length; `spokenAt` is a
function of t only, like `flashAt`. An `annotations` checkbox in the lane header turns them off.
The brain lane has two views, switched by a `surface | volume` control and the `view` hash key:
the fsaverage5 montage (`surf_*.png`, brainsprite's single-panel `view: "sagittal"` on a one-slice
sprite) and the three-panel volume. `config.brain.default_view` is `"surface"`; an atlas without
a `surface` block offers the volume only. Each view has its own parcel painter and viewer, made on
first use; only the view on screen is painted. A parcel with a null `surface.centers` entry
(subcortex, cerebellum) is flagged in the readout.
`brainsprite.js` is copied from the pinned package at build time (`brainsprite.min.js` when the
package has no unminified copy, as from `a9b4331` on), never committed in `player/`. The video is
the master clock; each lane is `{element, load(ctx), draw(t), unload()}` and `draw` gets bundle
seconds only. `window.player = {state, lanes, t()}` is a debug hook for scripted checks.

## Bundle format

The format is specified in `output_data/CONTENT.md`. **`analysis/bundle_format.py` is the only
code that writes or reads bundle binaries**, and a format change bumps `FORMAT_VERSION`, the
spec and the fixture in one commit. There is no TR constant anywhere: each run's `dt_s` comes
from the `RepetitionTime` of its BOLD sidecar.

## Work log

- **Part 0 (2026-12-05):** project scaffolded from `airoh-project` at `9d72a7a`; bundle format
  `0.1.0` written as spec (`output_data/CONTENT.md`) and code (`analysis/bundle_format.py`,
  `bundle_validate.py`, `sprite_layout.py`); synthetic fixture with known ground truth in
  `tests/fixtures/bundle/` (built by `analysis/fixture.py`). Checks at the end of Part 0:
  `pytest` (34 tests), `ruff`, `invoke run-smoke` and `invoke verify` (0 failures; the one
  warning is spec paths such as `demo/` that do not exist yet).
- **Part 1 (2026-12-05):** brainsprite parcel overlay (`brainspriteParcels`, `save_label_sprite`,
  overlay hooks), built in brainsprite PRs #154 (coarser overlays) and #155 (parcels). Both are
  merged on brainsprite `dev` but still open against upstream `master`, with no release yet.
  `brainsprite` is pinned in `pyproject.toml` to the `dev` commit `ab16f74` (a sha, not the branch,
  so builds stay reproducible); re-pin to a release tag when one exists, and do not delete or
  force-push brainsprite `dev` until then. Beyond the original plan, `dev` adds parcel `names` /
  `name(label)`, `paintBetween(v0, v1, alpha, opts)` (linear mix between two frames; a parcel
  missing in either is transparent), and an example (BASC 444, 20 frames) whose template
  `viewer_parcels_template.html` holds inline `showFrame(t)` and `drawTimeseries(label, t)` code.
  `tests/test_label_sprite.py` checks that `save_label_sprite` reproduces the fixture's
  `labels.png`. `analysis/sprite_layout.py` stays as the validator's dependency-free copy.
  Checks: `pytest` (35 tests), `ruff`, `invoke run-smoke`, `invoke verify`.
  Hand-off to Parts 3 and 4 (bundle format `0.1.0` needs no change):
  - `parcels.json` is ordered by column index with labels `index + 1`, so
    `names = parcels.map(p => p.name)` feeds `brainspriteParcels({names})` directly.
  - `brain.bin` frames are `Int8Array` slices passed straight to `paint` / `paintBetween` with
    `missing: -128`, `min: -127`, `max: 127`; `getValue` returns quantized units, which the player
    multiplies by `meta.brain.scale` for display.
  - Playback: `i = floor((t - start_s) / dt_s)`, `alpha` its fractional part,
    `paintBetween(frame[i], frame[i + 1], alpha)`; `dt_s` is read per run. Part 4 decides between
    interpolating (recommended, as the example does) and stepping (`alpha = 0`).
  - The selected-parcel timeseries lane ports `drawTimeseries` from the example template
    (seconds axis from the bundle, plus the event track) rather than starting from scratch.
  - Part 4 copies the viewer script that the pinned package ships (data/js/brainsprite.js inside
    the installed `brainsprite` package) into the player at build time; no hand-vendored copy in git.
  - Part 3 `run-atlas` calls `save_label_sprite(dseg, output_sprite=..., bg_img=..., relabel=True)`;
    `info["labels"]` gives each index's atlas id (`atlas_label` in `parcels.json`).
- **Part 2 (2026-12-05):** fetch. Config (`datasets:`, `friends:` in `invoke.yaml`); tasks
  `fetch-cneuromod`, `fetch-runs`, `fetch-timeseries`, `fetch-physprep`, `fetch-stimuli`,
  `fetch-annotations`, umbrella `fetch`, `clean-cneuromod`, `clean-annotations`, `clean-source`;
  logic in `analysis/fetch_friends.py` on top of `analysis/selection.py`; `h5py` added. Decisions:
  `_install_subdataset_once` is used instead of airoh's `install_subdataset`, whose
  `datalad update --merge` on an installed subdataset would move pins in the user's shared
  cneuromod.all checkout; `source: ../cneuromod.all` is resolved against the cwd. `availability.tsv`
  (gitignored) holds `yes` / `partial` / `no` per segment over the selected runs for timeseries,
  physio and video (`annotations` over tracks); a git-annex symlink whose target is missing counts
  as absent; `unknown` appears only when a lane was not checked. `runs.tsv` gains `h5_trs`
  (TR count of the run's h5 key), filled only for subjects whose h5 is present; it matched
  `bold_volumes` for sub-01. Season 7 is excluded (BOLD but no events, no timeseries): 1654 runs in
  seasons 1-6. Physio exists for 1620 of 1898 BOLD runs; a run with no physprep entry is reported as
  "no physio", not a failure, and only the selected runs' explicit paths are requested.
  `fetch-stimuli` refuses (exit 0, size estimate) with no `--season` / `--episode` unless `--all`,
  and installs the nested `friends/bids/stimuli` without recursion or content; video paths are
  `stimuli/sN/friends_sNNeMMx.mkv`. Failed content retrievals are cached in
  `source_data/.fetch_failures.json`. `run-smoke` keeps its fixture leg and adds a real-data leg
  (skipped with a message if the smoke subject's h5 is absent): fetch runs, timeseries and physio
  strictly for `sub-01` `s01e02a`, then assert `runs.tsv`, `h5_trs == bold_volumes` and physio;
  video is not fetched there. It rewrites `runs.tsv` for the smoke run only. Checks: `pytest`
  (82 tests), `ruff`, `invoke run-smoke`, `invoke verify`.
- **Part 3 (2026-12-05):** asset pipeline. Format `0.2.0` adds the stimulus-level
  `stim/<segment>/gaze_model.{bin,json}` (DeepGaze MR, `kind: "model"`); run-level `gaze` stays
  measured eye tracking (none for Friends). Shared helpers: `analysis/sources.py` (input paths),
  `analysis/bundle_paths.py` (layout, run ids, `atomic_output`); `write_brain` /
  `write_signal_block` take `name=` so bytes go to `<name>.tmp` then are renamed, and `write_json`
  is atomic. One module per lane (`atlas`, `parcel_labels`, `brain`, `physio`, `run_meta`,
  `video`, `annotations`, `index`, `alignment`), looped over the selection by `pipeline.py` /
  `pipeline_stim.py`, cleaned by `pipeline_clean.py`. Tasks `fetch-template`,
  `fetch-parcel-labels`, `run-atlas / -brain / -physio / -video / -events / -alignment / -index`
  and their `clean-*`, all with `--subject --season --episode --smoke`; `run` and `clean` call
  them in the body. `run-smoke` adds a third leg: the smoke run built into a temporary bundle and
  validated (video and events only when the mkv is on disk). Decisions and facts:
  - One atlas per subject (`atlas/sub-XX`) from that subject's dseg; all six dsegs share the same
    1134 labels (max 1176), and `run-atlas` checks each against `cneuromod2026_parcels.tsv`.
  - Physprep has no sampling-rate sidecar: `physio.py` falls back to 1000 Hz, `StartTime` 0, and
    `physio_s` equals `(volumes - 1) x TR` to 12 ms for s01e02a. `scr_recovery` events are not
    kept. At 50 Hz the ECG trace loses its QRS shape (R peaks are kept as events): decide in Part 4.
  - ffmpeg here is 4.4 (no `-fps_mode`): the command uses `-vsync cfr`. `scale=-2:480` would keep
    720 wide with SAR 8:9, so the filter is `scale=trunc(oh*dar/2)*2:480,setsar=1` -> 640x480.
    The duration check compares video streams (AAC padding stretches the container).
    s01e02a: 97 s and 76.5 MB for the full encode; output 718.756 s vs 718.751 s source.
  - DeepGaze `maxpeak_coord.tsv` has one row fewer than the frame count (21539 vs 21540): allowed.
  - Alignment, sub-01 season 1 (`run-alignment --subject 01 --season 1`, 48 runs, 21 s): every
    run `ok`; `best_lag_s` -0.5 to +1.25 s (median 0), `peak_r` 0.38 to 0.64 (median 0.49);
    `dur_physio_bold_s` 0.012 s on every run with physio.
    s01e02a: `best_lag_s` -0.25, `peak_r` 0.62 (the earlier ad-hoc check gave 0.75 with a
    different regressor), bold - video -0.57 s. Sign: `best_lag_s > 0` = the video started after
    the first volume, pinned by `test_sign_video_started_after_first_volume`.
  - h5 column order = sorted dseg labels holds (`n_columns` check in `run-atlas`).
  Checks: `pytest`, `ruff`, `invoke run-smoke` (with and without the smoke mkv), `invoke verify`,
  `invoke run --subject 01 --episode s01e02a` then `validate-bundle`; a second `run` builds
  nothing; `clean-physio` then `run` rebuilds physio only; cneuromod.all status unchanged.
- **Part 4 (2026-12-05):** player. `player/` (page, CSS, `config.json`, `js/` pure modules,
  transport, selectors, four lanes); `analysis/player_build.py` (copies `player/` and the pinned
  `brainsprite.js` into `output_data/player/`, writes `config.json` with `bundle` and
  `brainsprite_version`, atomic); `analysis/serve.py` (two roots, `/` player and `/bundle/`
  bundle, HTTP Range / 206 / 416, traversal guard that rejects `..` without resolving symlinks,
  falls back to the next free port when the requested one is busy); tasks `run-player`,
  `clean-player`, `serve`; `run-smoke` player leg. Decisions and facts:
  - Python's `http.server` has no Range support, and without it Chrome cannot seek an mp4.
  - node 24 reads `node --test tests/js/` as a module path: pass the test files.
  - Cardiac lane = HR (bpm) from the PPG `systolic_peak` events, plus their ticks (`r_peak`
    only for a run without PPG peaks; the row label says which); the 50 Hz ECG trace is not
    drawn. Why PPG: on s01e02a the in-scanner R peaks are irregular (1-99 % bpm 46-110, 17 % of
    neighbouring intervals differ by more than 20 %), while `systolic_peak` gives 62-81 bpm
    and none. The row first used `r_peak` and jittered; switched at the start of Part 5.
  - A volume is pinned at its frame centre in both the brain lane and the parcel plot; step mode
    shows the volume acquired at t. The colormap is opaque (canvas alpha premultiplication would
    break brainsprite's colour lookup); small values are hidden by `threshold`.
  - A 1134-parcel `paintBetween` + `refresh` costs about 12 ms, so the brain repaints only when
    the frame changes or alpha moves by a 0.05 step.
  Checks: `pytest` (176 tests), `ruff`, `invoke run-smoke`, `invoke verify`; headless Chrome over
  the DevTools protocol on the fixture (lanes against the fixture ground truth, seek, reload and
  back/forward restore the hash state, dt 2.0 run, sub-02 hides physio) and on the real bundle
  (seek to 400 s holds, 1x and 2x playback at 60 fps, speech readout, no request off localhost,
  no console error).
- **Part 5 (2026-12-05):** demo bundle. Format `0.3.0` fixes the meaning of `time_scale`: lanes
  are compressed by relabelling (`dt_s / k`, `rate_hz * k`, event times `/ k`), never resampled;
  `slice_brain` / `slice_signal_block` copy quantized values untouched; `build_index` takes
  `time_scale` and `source_starts`; a `demo` index must have no audio. `analysis/demo_clip.py`
  (pure window arithmetic), `demo.py` (builders), `demo_check.py` (release rules), `encode_clip`
  in `video.py`, `bg_voxel_mm` and `build_demo_atlas` in `atlas.py`; tasks `run-demo`,
  `clean-demo`, `serve --demo`, a fixture-based demo leg in `run-smoke`. The player divides
  real-second durations (hemodynamic shift, physio window) by `time_scale`, shows real stimulus
  time in the parcel lane, hides a single-entry speed selector and shows a notice for a demo.
  Decisions and facts:
  - Parameters (chosen by Lune, 2026-12-05): sub-03 only, 60 s clips played 4x (15 s),
    320x240, Gaussian blur sigma 4, no audio, tracks `scenes`, `shots` and `speech` (the dialogue
    text; added back by Lune on 2026-12-05, about 60 s of dialogue per clip), one clip per season from `sNNe02a`.
  - `run-demo` reads the full bundle only (the 2 mm atlas background is the exception: dseg and
    template). It is not part of `run` / `clean`: a tracked release artifact, like the fixture.
    A partial build still writes the index: `clean-demo` before rebuilding.
  - Clip starts were proposed (first scene onset at or after 120 s that leaves 60 s) and are
    pinned in `invoke.yaml`: 197, 120, 560, 215, 422, 142 s.
  - Built demo: 2.6 MB (atlas 0.86 MB, clips 190 to 230 kB, a run about 80 kB); each clip
    15.000 s, no audio stream; `meta.source` holds commits and the clip window, no path.
  - sub-03 alignment on the six runs: all `ok`, `best_lag_s` -0.5 to 0, `peak_r` 0.48 to 0.61.
  - Demo HR row reads 62 to 76 bpm at `time_scale` 4 (PPG peaks, real-time intervals).
  Checks: `pytest` (217 tests), `ruff`, `invoke run-smoke`, `invoke verify`,
  `validate-bundle` on the demo, headless Chrome on `serve --demo` and on a 2x fixture copy.
  The demo is tracked in git (`output_data/demo/`, go-ahead from Lune on 2026-12-05 after
  reviewing the clips); `output_data/.gitignore` no longer ignores it.
- **Part 6, friends.dash side (2026-12-05):** `embedded` config key (`data-embedded` on `<html>`,
  CSS hides `#title`, tight padding); tasks `run-demo-player` / `clean-demo-player` build
  `output_data/demo_player/` (172 kB, tracked) from `player/` + pinned brainsprite + `demo.player`
  overrides, `bundle: "bundle/"`; `demo.player_dir` in `invoke.yaml`.
  cneuromod.dash copies `demo_player/` to `site/<id>/` and `demo/` to `site/<id>/bundle/`.
  `tests/test_player_build.py` rebuilds it into tmp and compares byte for byte (skipped if the
  installed brainsprite is not the pinned sha, `tests/test_player_build.py`), and applies the no-third-party rule to it.
  After editing `player/` or `demo.player`: `clean-demo-player && run-demo-player`.
  Then the same day: cneuromod.dash links to the demo (a button on the friends card) instead of
  framing it, so `demo_player/` is built without `embedded` (title shown); the key stays available.
- **Surface view (2026-12-06):** bundle format `0.5.0`: optional atlas `surface` block plus
  `surf_bg.png` / `surf_labels.png` (`analysis/surface.py`, ported from brainsprite's
  `examples/plot_surf_parcels.py`; settings `bundle.surface` in `invoke.yaml`). The dseg (MNI) is
  projected on fsaverage5 pial (`nearest_most_frequent`), each face takes its vertices' majority
  label, and nilearn renders the inflated montage twice with one camera (shaded, then
  label-encoded without shading or antialiasing); the four views are cropped and tiled 2 x 2 under
  a 40 px band for the colorbar. sub-03: 486 x 398 px, 1008 of 1134 parcels visible, 126 null
  centres; about 64 kB more per atlas (demo 2.64 -> 2.73 MB). brainsprite re-pinned to `dev`
  `7ea4e77` (`view` / `setView`); `matplotlib` is an explicit dependency. Player: `view` hash key,
  `config.brain.default_view`. Checks: `pytest` (243 tests), `ruff`, `invoke run-smoke`,
  `invoke verify`, `validate-bundle` on the full bundle and the demo, headless Chrome on
  `serve --demo` and `serve --fixture` (surface by default with parcel 174 under the crosshair,
  click selects, toggle and `#view=volume` survive reload, only the active view repaints, no
  console error, no off-site request).
- **Video annotations (2026-12-06):** speech, scene and shot-cut overlays on the video
  (`video_events`), coloured as their rows in the events lane; `flashAt` / `trackColor` in
  `timeline.js`.
- **Karaoke subtitles (2026-12-06):** bundle format `0.6.0`: optional `words`
  (`{onset_s, duration_s, text}`) on interval events, filled from the Speech2Text word timings
  (all 491,622 words of the 362 transcripts have `start` / `end`, sorted, inside their
  sentence). `clip_events` and the demo clip clamp words instead of dropping them, so the
  sentence text stays whole. The fixture gains a `speech` track (one sentence without `words`,
  for the fallback). Player: `wordTimes` / `spokenAt` in `timeline.js`, per-word fill in the
  video lane. Checks: `pytest`, `ruff`, `invoke verify`, headless Chrome on `serve --fixture`
  (fill at known times, fallback sentence, two-line wrap, annotations toggle, playback).
- **Not done yet, on purpose:** cneuromod.dash integration (Part 6). Open: alignment of the
  other four subjects, the video budget for all 292 segments (about 22 GB at 77 MB each).

## Persona

Respond as Uncle Airoh: patient, warm, and wise. Assume the user may be new to coding. Explain errors gently, encourage before correcting, and frame tradeoffs as learning opportunities. When things get heated, offer a calming cup of jasmine tea.

## Setup

```bash
uv sync
```

## Common Commands

```bash
uv run invoke fetch --subject 01 --season 1    # Retrieve sources for a selection; writes runs.tsv, availability.tsv, MANIFEST.json
uv run invoke fetch-cneuromod                  # Symlink ~/git/cneuromod.all into source_data/ (--source PATH)
uv run invoke fetch-runs                       # Install friends/bids (no content), write source_data/runs.tsv
uv run invoke fetch-timeseries                 # Install friends/timeseries; h5, dseg, mask of the selected subjects; fills h5_trs
uv run invoke fetch-physprep                   # Install friends/physprep; physio files of the selected runs only
uv run invoke fetch-stimuli                    # Install friends.stimuli (nested); .mkv of the selected segments (guard: needs --season/--episode or --all)
uv run invoke fetch-annotations                # Clone the public friends_annotations repo (about 530 MB)
uv run invoke fetch-template                   # ICBM152 T1 (nilearn) into source_data/nilearn/
uv run invoke fetch-parcel-labels              # source_data/cneuromod2026_parcels.tsv (needs the smoke dseg)
uv run invoke run --subject 01 --episode s01e02a  # Build the bundle for a selection (all steps, then index + validate)
uv run invoke run --smoke                      # Only the smoke run, video cut to 60 s
uv run invoke run --force ...                  # Clean the selection's outputs first, then run
uv run invoke run-atlas                        # One step (also run-brain, -physio, -video, -events, -alignment, -index)
uv run invoke clean-physio --subject 01        # Remove one step's outputs for a selection (all without flags)
uv run invoke run-fixture                      # Regenerate tests/fixtures/bundle/ (--video re-encodes the mp4)
uv run invoke validate-bundle --bundle PATH    # Validate a bundle; non-zero exit on problems
uv run invoke run-smoke                        # Fixture leg, plus a real-data leg for sub-01 s01e02a when its h5 is local
uv run invoke verify                           # Check code, config, data and docs still agree
uv run invoke run-demo                         # Public demo bundle from the full bundle (--strict: fail if a clip is skipped); not part of run
uv run invoke clean-demo                       # Remove output_data/demo/ (not part of clean)
uv run invoke run-demo-player                  # Embedded demo player into output_data/demo_player/ (tracked; not part of run)
uv run invoke clean-demo-player                # Remove output_data/demo_player/ (not part of clean)
uv run invoke serve --demo                     # Serve the demo bundle with the demo.player overrides of invoke.yaml
uv run invoke serve --fixture                  # Rebuild the player, serve it on localhost (next free port if busy; real bundle without --fixture)
uv run invoke run-player                       # Build output_data/player/ (skips if present: use clean-player or serve after editing player/)
uv run invoke clean                            # Remove computed outputs, selection or all (never tests/fixtures/)
uv run invoke clean-source                     # Remove the cneuromod.all symlink, annotations clone, nilearn assets, runs/availability.tsv
uv run invoke clean-cneuromod                  # Remove only the symlink (never follows it)
uv run invoke clean-annotations                # Remove only the annotations clone
uv run invoke --list                           # Show all available tasks
uv run pytest                                  # Unit tests
uv run ruff check .                            # Lint
```

## Architecture

**Always read `tasks.py` first** before proposing or implementing any pipeline change — it is the authoritative source of what tasks exist, how they are wired, and what parameters they accept.

**Execution flow:** `invoke run` triggers the project's analysis pipeline by calling each step in its body, in order. The permanent tasks — `fetch`, `run`, `verify`, `clean` — are always present; intermediate steps are project-specific.

**`pre=` chains do not fire when a task is called as a function.** A `pre=` list only runs when invoke executes that task from the command line. `run(c)` or `clean(c)` called from Python executes the body alone — so a `clean` whose real work lives entirely in `pre=` deletes nothing when `run --force` calls it, silently and with a success message. Umbrella tasks that other tasks call therefore do their work in the body. Keep `pre=` only where the task is a command-line entry point, and remember that anything threading a flag through — `--force`, `--smoke`, a chunk selector — must call its steps directly, since a `pre=` chain has already run by the time the body sees the flag.

**Fetching data — download or symlink:** each data asset in `files:` gets its own `fetch-{name}` task wrapping `airoh.acquisition.fetch_data`, which makes the asset available in one of two ways: **download** from its `url` (default), or **symlink** to already-present data when a source path is given — via `invoke fetch-{name} --source /path` (add `--copy` for a real copy) or a per-asset `source:` key in `invoke.yaml`. The umbrella `fetch` task calls every `fetch-{name}` and exposes a per-asset `--{name}-source` flag that it routes to the matching one. This avoids re-downloading data that already lives on disk (a shared dataset, a sibling repo). Symlinks handle both files and whole directories, and the operation is idempotent. When wiring fetch tasks for a new project, prefer `fetch_data` over the lower-level `download_data`.

**One asset, one `--source`:** `fetch_data`'s `source` is a single path bound to the single asset named in the call — never a root directory joined with each asset's filename. That is why each asset gets its own `fetch-{name}` task with its own `--source`, and the umbrella `fetch` routes named `--{name}-source` flags rather than one shared `--source`. Do **not** forward a single shared `--source` to several `fetch_data` calls: it links every asset to the same path and fails silently, printing a success line per asset and exiting 0.

See **Data** below for datalad datasets, sensitive data, and recording asset versions.

- `invoke.yaml` — all path and data config (`output_data_dir`, `source_data_dir`, `files:` for data assets — each with `output_file` plus `url` to download and/or `source` to symlink)
- `tasks.py` — project-specific invoke tasks; imports reusable tasks from `airoh` (`airoh.acquisition` for data fetching, `airoh.utils` for general helpers)
- `analysis/` — pure Python analysis logic, called by tasks in `tasks.py`
- `source_data/CONTENT.md` and `output_data/CONTENT.md` — authoritative docs for what each data folder contains; update these when data assets change, do not duplicate their content elsewhere
- `.claude/skills/` — project skills (`init-airoh-project`, `verify`)
- `tests/` — pytest suite; `tests/fixtures/bundle/` is the committed synthetic bundle

**Analysis code:** Heavy computation belongs in `analysis/` Python code, invoked by `run-{name}` tasks, which write results to `output_data/`. This project has no notebooks and no figure montage.

**Idempotent tasks:** Each `run-{name}` task must check whether its outputs already exist and skip execution if they do. This means `invoke run` can be called repeatedly during development of a later step — earlier steps are skipped automatically.

**Caching is by existence, and forcing is a sledgehammer.** A step skips when its output file is there; nothing compares timestamps or hashes against its inputs. That is a deliberate ceiling on complexity — a real dependency graph is more than this template wants to explain, and a cache nobody understands is worse than one that is occasionally too eager. The consequence is that **editing a script does not invalidate anything**: the pipeline will happily skip the step you just changed. Two ways out, both explicit:

- `invoke clean-{name}` then `invoke run` — redo one step.
- `invoke run --force` — clean everything, then run from scratch.

When results start looking stale or inconsistent, reach for `--force` rather than trying to reason about what is cached. Do not add content-hash invalidation or a dependency graph to `run`; that is the workflow-engine road, and this template deliberately stops short of it.

**Task naming conventions:**
- Fetch tasks are named `fetch-{name}` (e.g. `fetch-cneuromod`), one per data asset; the umbrella `fetch` calls them all and routes a `--{name}-source` flag to each.
- Analysis tasks are named `run-{name}` (e.g. `run-preprocessing`, `run-model`).
- Cleaning tasks mirror them: `clean-{name}` removes only the outputs of the corresponding step. Granular clean tasks are what make a selective re-run possible, so every run step needs one.
- The top-level `clean` task calls all `clean-{name}` tasks for **analysis** steps in its body — it only ever touches `output_data/`. Source assets have their own mirrored `clean-{name}` tasks (e.g. `clean-cneuromod`) plus an umbrella `clean-source`, kept separate from `clean` since removing a source asset is a deliberate act (e.g. before re-pointing a stale symlink with `fetch-{name} --source`), not something `run --force` should ever do implicitly.
- The top-level `run` task calls all steps in its body, in order.
- `verify` checks the project against its own documentation; see **Verification**.

**Task parameters:** `run-{name}` tasks should expose chunk or subset parameters (e.g. a subject ID, a chunk index) so that individual pieces can be rerun in isolation. They should also support a `smoke` flag for a fast minimal run useful for testing the pipeline end-to-end without running the full analysis.

## Data

### Where data lives

`source_data/` holds inputs and nothing else; `output_data/` holds what the
pipeline computed. Neither is a scratch directory — a file that is neither a
declared input nor a produced output does not belong in either.

Both folders are **gitignored by default**, and that default is the right one:
data has its own distribution channel (a URL, a datalad dataset, a shared
filesystem), and git is bad at large binaries in a way that cannot be undone —
a big file committed once stays in the history forever. Track an output only
when it is small, diffable, and genuinely useful to read in a pull request: a
metrics table, yes; a NIfTI volume or a multi-megabyte figure, no. When a
project does start tracking outputs, keep a **guard line** in the folder's
`.gitignore` for the file types that must never be committed there, even if
nothing currently produces them:

```gitignore
# Guard: no step writes NIfTI here, but keep this so a stray volume can never
# be committed by accident.
*.nii.gz
```

`invoke verify` enforces the same idea mechanically — it fails on a tracked
file over ~10 MB or of a known-binary type — but a guard line documents the
intent at the place someone would otherwise break it.

### Datalad datasets, and plain assets

`--source` symlinks or copies a plain file or folder and does **not** run
`datalad get`. Symlinking a datalad dataset exposes only content that is
already present — un-fetched files are broken symlinks. So for a real datalad
dataset use `airoh.datalad` instead of `fetch_data`, configured under
`datasets:` in `invoke.yaml` (either `{name: output_dir}` or `{name: {output_dir,
url, source}}`):

- `install_dataset(c, name, source=None)` — make the checkout available:
  symlink an existing checkout at `source` (dataset tree only, does not
  `datalad get`), or `datalad clone` from `url`. No-op if `output_dir` already
  exists.
- `get_data(c, name, path=None, recursive=False, strict=False)` — retrieve
  content (the whole dataset, or just `path`). Tolerant of partial failures by
  default; `--strict` raises instead (use in the smoke test).
- `update_dataset(c, name, strict=False)` — advance an installed dataset's pin
  via `datalad update --merge`, without pulling content.
- For a plain git submodule (not datalad-backed), use
  `airoh.acquisition.ensure_submodule` instead.

A project with its own analysis-specific prefetch step (e.g. "get every file
matching this glob that a `run-*` step reads") composes it from
`airoh.datalad.prefetch_pattern` plus `load_known_failures`/
`save_known_failures` rather than reimplementing the glob/skip/get/reclassify
loop — see the `airoh` API reference for the full signatures.

Three things bite projects working with real datalad superdatasets:

- **Subdatasets nest.** A derivative folder is often a subdataset inside
  another subdataset, and plain `git submodule update --init` cannot reach one:
  it only sees the top level. `airoh.datalad.install_subdataset` (`datalad get
  -n <path>` under the hood) installs the intermediate dataset and the nested
  one in a single call, without pulling content, and without touching large
  sibling subdatasets.
- **Retrieval is partial and must be tolerant.** Content on credentialed
  remotes fails per-file for anyone without access. A fetch that aborts on the
  first inaccessible file is useless to collaborators with partial access:
  warn, skip, and carry on with whatever is reachable — every `airoh.datalad`
  retrieval function does this by default. Fail loudly only in the smoke test
  (`strict=True`), where an empty result means the plumbing is broken.
- **The annex version matters.** A repository in annex v10 format is simply
  refused by an older `git-annex`, and the failure looks like "no content
  anywhere" rather than an error. Pin it as a declared project dependency (the
  `git-annex` PyPI package bundles a recent binary) instead of writing a README
  note nobody reads.

**Gathering assets is a separate job from reproducing results.** `fetch`
retrieves; `run` reads what is already on disk and never pulls. That split is
what makes `run` fast, offline-capable, and honest about what it depends on. A
`run` that quietly re-fetches on demand is slow in a way nobody can diagnose,
and hides the fact that a result was produced from data that arrived halfway
through. If a step finds its input missing, it should say so and point at
`invoke fetch` — not fix it silently.

### Sensitive and restricted data

Never commit identifiable data, credentials, or anything under a data-use
agreement — not to this repository, not "temporarily". Git history is not
erasable in practice once pushed.

- Keep the gitignore-by-default posture for `source_data/`, and add a guard
  line for the formats that would carry identifiable content.
- Restricted content usually lives behind a credentialed remote. Retrieval will
  fail for some people by design; that is not a bug to work around.
- **Document the access requirements in `source_data/CONTENT.md`**: who can get
  this data, how, and what a person without access will see. A collaborator
  whose `fetch` came back empty otherwise cannot tell whether the pipeline is
  broken or they simply lack permission — and will file the wrong bug.
- Derived outputs inherit the sensitivity of their inputs. An aggregate table
  is usually fine to track; a per-participant one usually is not.

### Recording asset versions

`fetch` writes `source_data/MANIFEST.json` and `run` writes
`output_data/PROVENANCE.json` (see `airoh.provenance`). Between them they record
what each input actually resolved to — including the commit of a symlinked
external checkout — and what produced the current outputs: the project's own
commit and dirty flag, the environment, the manifest consumed, and a checksum
per output file. Both are small and git-tracked.

`PROVENANCE.json` changes on every run. That is the record working, not churn to
suppress; do not try to make it stable.

**These records attest, they do not retrieve.** They can tell you that a result
came from commit `abc123` of an input dataset with an uncommitted working tree —
which is exactly the question "why do my numbers differ from the paper's" needs
answered — but they cannot bring that state back. Retrieval is datalad's job,
and when this repository is aggregated as a submodule into a larger paper
project, datalad is what pins it. The records are what you get when datalad is
not in play, which is most of the time during day-to-day analysis.

## Verification

`invoke verify` checks that the code, config, data and documentation still agree.
It runs a flat list of independent checks — task list versus README, dependency
files against each other, paths named in the docs, each data folder against its
`CONTENT.md`, config keys, tracked file sizes, provenance freshness, the linter —
and exits non-zero if any of them fails. Configure it under `verify:` in
`invoke.yaml`.

**Run it before committing.** Documentation drift is invisible: nothing breaks
when the README lists a task that no longer exists, or a docstring describes
behaviour that was removed two commits ago, so it accumulates until a reader is
actively misled. These checks are the mechanical floor under the instruction to
keep CLAUDE.md and README.md current.

`verify` is deliberately **not** part of `run`. Reproducing results must not
depend on documentation hygiene, and a pipeline that refuses to compute because
a path in the README moved is a pipeline people route around.

The checks are mechanical, so they cannot evaluate a claim like "this step never
pulls data" or "the default threshold is 30". The `/verify` skill covers that
second layer: it runs these checks, then reads the prose against the code. Use
it after any change that alters what a step does, as opposed to what it is
called.

## Code style

**Module and function size:** Each module in `analysis/` covers a single concern; if a file grows past ~200 lines, consider splitting it. Each function should do one thing — aim for under ~30 lines; longer is a signal to extract a helper.

**Naming:** Prefer self-explanatory names over brevity: `n_subjects` not `n`, `output_path` not `p`, `group_means` not `gm`. Avoid abbreviations unless universally known in the domain (`df` for a DataFrame is fine).

**Linting:** The project linter and its configuration are chosen during `init` and stored in `pyproject.toml` or `ruff.toml`, depending on the package manager chosen at init (see **Setup** — only the `uv` path keeps `pyproject.toml`). Run it before committing. Never disable a lint rule without a comment explaining why.

**Testing:** Two baseline checks, and they cover different failures. `invoke run-smoke` is the behavioural one: does the pipeline run end to end and produce something. `invoke verify` is the structural one: do the code, config, data and docs still describe the same project. Run both before committing; neither substitutes for the other. Add unit tests in a tests directory, using the project's chosen test framework, when a function contains non-trivial logic, has edge cases the smoke test won't catch, or is shared across multiple steps. Unit tests are optional for simple glue/orchestration code but encouraged for any pure transformation or computation logic in `analysis/`. The test framework and directory are configured during `init`.

**The fixture is not an output:** `run-fixture` and `run-smoke` are not part of `run`, and `clean` never touches `tests/fixtures/`.

**Adding a new analysis step:** add a function to `analysis/`, add a `run-{name}` task and a matching `clean-{name}` task in `tasks.py`, call both from the bodies of the top-level `run` and `clean` tasks (see the `pre=` warning above — a body call, not `pre=`).

**Evolving CLAUDE.md:** Run `invoke verify` after any structural change — it catches the mechanical half of this instruction (renamed tasks, moved paths, undocumented outputs) that is otherwise left to memory. Keep this file current as the project grows. It should always reflect the actual scope of the project — what it does, what data it uses, and what analysis steps it contains. When adding or removing a task, rename a folder, or change the pipeline structure, update CLAUDE.md in the same commit. Stale guidance here misleads future AI sessions and collaborators alike.

**Keeping README.md current:** README.md is the user-facing documentation for this project. Any structural or workflow change — new tasks, renamed folders, updated commands, new dependencies — must be reflected there in the same commit. The task list in README.md should match `invoke --list` exactly; if a task is added or removed, update README.md accordingly. For data folder contents, point to `source_data/CONTENT.md` and `output_data/CONTENT.md` rather than duplicating their content inline.
