# friends.dash

Builds the data bundle behind a dashboard that plays CNeuroMod *Friends* viewing sessions: the
video, parcellated BOLD, physiology, gaze and annotations on one clock. Built with
[`airoh`](https://pypi.org/project/airoh/) on the [`invoke`](https://www.pyinvoke.org/) task runner.
All inputs are registered-access CNeuroMod data.

The pipeline, the bundle format, the demo cutter and the player are the pinned
[`cndash`](../cneuromod.dash.code) package (repository `cneuromod.dash.code`), shared with the
other CNeuroMod dataset dashboards. This repository holds what is specific to *Friends*: the
adapter `analysis/dataset.py` (episode names, the `friends_annotations` tracks, DeepGaze MR,
Speech2Text), `invoke.yaml`, the player overrides in `player/config.json`, and the tracked demo
(`output_data/demo/`, `output_data/demo_player/`).

## Setup

```bash
uv sync
```

## Bundle format

Specified in cndash's `FORMAT.md` (format `0.7.0`); what the Friends pipeline puts in a bundle is
in [`output_data/CONTENT.md`](output_data/CONTENT.md). The synthetic fixture bundle ships with
cndash (`invoke serve --fixture`).

## Tasks

| Task                | Description                                                                         |
| ------------------- | ----------------------------------------------------------------------------------- |
| `fetch`             | Retrieves the sources for a selection (`--subject --group --segment`), writes `runs.tsv`, `availability.tsv` and `MANIFEST.json` |
| `fetch-cneuromod`   | Symlinks the local cneuromod.all superdataset (`--source PATH`), no content         |
| `fetch-runs`        | Installs `friends/bids` (no content) and writes `source_data/runs.tsv`              |
| `fetch-timeseries`  | Installs `friends/timeseries`, gets h5 / dseg / mask of the selected subjects, fills `h5_trs` in `runs.tsv` |
| `fetch-physprep`    | Installs `friends/physprep`, gets the physio files of the selected runs only        |
| `fetch-stimuli`     | Installs the nested `friends.stimuli`, gets the selected segments' `.mkv`; refuses with no `--group` / `--segment` unless `--all` |
| `fetch-annotations` | Clones the public `friends_annotations` repository (`--source PATH` to symlink)     |
| `fetch-template`    | Downloads the 1 mm MNI152NLin2009cAsym T1 (TemplateFlow) into `source_data/nilearn/` |
| `fetch-parcel-labels` | Writes `source_data/cneuromod2026_parcels.tsv` (names and networks of the 1134 parcels) |
| `run`               | Builds the bundle for a selection (`--subject --group --segment`, or `--smoke`): every `run-*` step below in order; `--force` cleans the selection first |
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
| `run-fixture`       | Regenerates the synthetic fixture bundle (cndash's); `--video` re-encodes the mp4  |
| `validate-bundle`   | Validates a bundle (`--bundle PATH`); exits non-zero on problems                    |
| `run-smoke`         | Rebuilds and validates the fixture, cuts a tiny demo from it, builds the player; if the local h5 for the smoke run exists, also fetches it, checks `runs.tsv`, h5 and physio, then builds it into a temporary bundle and validates that |
| `verify`            | Checks that code, config, data and docs still agree                                 |
| `clean`             | Removes computed outputs (the selection's, or all without flags), never the fixture or the demo |
| `clean-player`      | Removes the built player                                                            |
| `clean-atlas`, `clean-brain`, `clean-physio`, `clean-video`, `clean-events`, `clean-alignment`, `clean-index` | Remove one step's outputs, with the same selection flags |
| `clean-cneuromod`   | Removes the `source_data/cneuromod.all` symlink (never its target)                  |
| `clean-annotations` | Removes the `source_data/friends_annotations` clone                                 |
| `clean-source`      | Removes both source datasets, the nilearn assets and the derived `runs.tsv` / `availability.tsv` |

Use `invoke --list` for descriptions. `uv run pytest` runs the tests, `uv run ruff check .` lints.

| Folder / File  | Description |
| -------------- | ----------- |
| `analysis/`    | `dataset.py`: the Friends adapter of cndash |
| `player/`      | `config.json`: the Friends overrides of cndash's player (title, copyright notice, default parcel) |
| `tests/`       | pytest suite of the adapter, and the check that the tracked demo player is up to date |
| `source_data/` | Inputs — see [`source_data/CONTENT.md`](source_data/CONTENT.md) |
| `output_data/` | Outputs and the format spec — see [`output_data/CONTENT.md`](output_data/CONTENT.md) |
| `tasks.py`     | Invoke tasks: cndash's, plus `fetch-annotations`, `clean-annotations`, `verify` |
| `invoke.yaml`  | Config: paths, source datasets, the `dataset:` block (adapter, seasons, smoke run), bundle, demo, player, provenance records |
