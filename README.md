# friends.dash

Builds the data bundle behind a dashboard that plays CNeuroMod *Friends* viewing sessions: the
video, parcellated BOLD, physiology, gaze and annotations on one clock. Built with
[`airoh`](https://pypi.org/project/airoh/) on the [`invoke`](https://www.pyinvoke.org/) task runner.
All inputs are registered-access CNeuroMod data.

**Status (Parts 0-2 done):** bundle format, validator, a synthetic fixture, and `fetch`
(`cneuromod.all` symlink, run list, parcel timeseries, physio, video, annotations). The bundle-building
`run-*` steps (Part 3) come next.

## Setup

```bash
uv sync
```

## Bundle format

Specified in [`output_data/CONTENT.md`](output_data/CONTENT.md). `analysis/bundle_format.py` is the
only code that writes or reads bundle binaries; a format change bumps `FORMAT_VERSION`, the spec
and the fixture in one commit. The committed synthetic bundle in `tests/fixtures/bundle/` has known
ground truth in every lane.

## Tasks

| Task                | Description                                                                         |
| ------------------- | ----------------------------------------------------------------------------------- |
| `fetch`             | Retrieves the sources for a selection (`--subject --season --episode`), writes `runs.tsv`, `availability.tsv` and `MANIFEST.json` |
| `fetch-cneuromod`   | Symlinks the local cneuromod.all superdataset (`--source PATH`), no content         |
| `fetch-runs`        | Installs `friends/bids` (no content) and writes `source_data/runs.tsv`              |
| `fetch-timeseries`  | Installs `friends/timeseries`, gets h5 / dseg / mask of the selected subjects, fills `h5_trs` in `runs.tsv` |
| `fetch-physprep`    | Installs `friends/physprep`, gets the physio files of the selected runs only        |
| `fetch-stimuli`     | Installs the nested `friends.stimuli`, gets the selected segments' `.mkv`; refuses with no `--season` / `--episode` unless `--all` |
| `fetch-annotations` | Clones the public `friends_annotations` repository (`--source PATH` to symlink)     |
| `fetch-template`    | Downloads the ICBM152 2009 T1 (nilearn) into `source_data/nilearn/`                 |
| `fetch-parcel-labels` | Writes `source_data/cneuromod2026_parcels.tsv` (names and networks of the 1134 parcels) |
| `run`               | Builds the bundle for a selection (`--subject --season --episode`, or `--smoke`): every `run-*` step below in order; `--force` cleans the selection first |
| `run-atlas`         | `atlas/<subject>/`: label sprite, background sprite, `parcels.json`                 |
| `run-brain`         | `<subject>/<run>/brain.bin`: z-scored parcel timeseries                             |
| `run-physio`        | `<subject>/<run>/physio.bin`: PPG, ECG, RSP, EDA at 50 Hz, QC and peak events       |
| `run-video`         | `stim/<segment>/video.mp4` (640x480 H.264) for segments whose `.mkv` is on disk     |
| `run-events`        | `stim/<segment>/events.json` (scenes, shots, speech with word timings) and the DeepGaze MR `gaze_model` |
| `run-alignment`     | Adds the selected runs to `output_data/alignment.tsv` (durations, speech-BOLD lag); `--strict` exits 1 on a flag |
| `run-index`         | Rewrites `index.json` from the bundle on disk and validates the bundle              |
| `run-player`        | Builds the static player into `output_data/player/` (skipped if already built)      |
| `serve`             | Rebuilds the player and serves it with the bundle at `/bundle/` (`--fixture`, `--demo`, `--port`) |
| `run-demo`          | Builds the public demo bundle (`output_data/demo/`) from the full bundle: blurred, silent, time-compressed clips; `--strict` exits 1 if a clip was skipped. Not part of `run` |
| `clean-demo`        | Removes the demo bundle. Not part of `clean`                                        |
| `run-demo-player`   | Builds the standalone demo player (`output_data/demo_player/`, tracked) for cneuromod.dash. Not part of `run` |
| `clean-demo-player` | Removes the demo player.      Not part of `clean`                               |
| `run-fixture`       | Regenerates `tests/fixtures/bundle/`; `--video` re-encodes the mp4                  |
| `validate-bundle`   | Validates a bundle (`--bundle PATH`); exits non-zero on problems                    |
| `run-smoke`         | Rebuilds and validates the fixture; if the local h5 for the smoke run exists, also fetches it, checks `runs.tsv`, h5 and physio, then builds it into a temporary bundle and validates that |
| `verify`            | Checks that code, config, data and docs still agree                                 |
| `clean`             | Removes computed outputs (the selection's, or all without flags), never `tests/fixtures/` |
| `clean-player`      | Removes the built player                                                            |
| `clean-atlas`, `clean-brain`, `clean-physio`, `clean-video`, `clean-events`, `clean-alignment`, `clean-index` | Remove one step's outputs, with the same selection flags |
| `clean-cneuromod`   | Removes the `source_data/cneuromod.all` symlink (never its target)                  |
| `clean-annotations` | Removes the `source_data/friends_annotations` clone                                 |
| `clean-source`      | Removes both source datasets, the nilearn assets and the derived `runs.tsv` / `availability.tsv` |

Use `invoke --list` for descriptions. `uv run pytest` runs the tests, `uv run ruff check .` lints.

| Folder / File  | Description |
| -------------- | ----------- |
| `analysis/`    | Bundle format, validator, fixture builder, run selection, fetch helpers, and one module per bundle-building step (`pipeline*.py` loop over the selection) |
| `tests/`       | pytest suite and the committed fixture bundle |
| `source_data/` | Inputs — see [`source_data/CONTENT.md`](source_data/CONTENT.md) |
| `output_data/` | Outputs and the format spec — see [`output_data/CONTENT.md`](output_data/CONTENT.md) |
| `tasks.py`     | Invoke tasks |
| `invoke.yaml`  | Config: paths, source datasets, Friends settings, provenance records |
