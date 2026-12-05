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
| `run`               | Stub (Part 3): full pipeline; `--force` cleans first                                |
| `run-fixture`       | Regenerates `tests/fixtures/bundle/`; `--video` re-encodes the mp4                  |
| `validate-bundle`   | Validates a bundle (`--bundle PATH`); exits non-zero on problems                    |
| `run-smoke`         | Rebuilds and validates the fixture; if the local h5 for the smoke run exists, also fetches it and checks `runs.tsv`, h5 and physio |
| `verify`            | Checks that code, config, data and docs still agree                                 |
| `clean`             | Stub: removes computed outputs, never `tests/fixtures/`                             |
| `clean-cneuromod`   | Removes the `source_data/cneuromod.all` symlink (never its target)                  |
| `clean-annotations` | Removes the `source_data/friends_annotations` clone                                 |
| `clean-source`      | Removes both source datasets and the derived `runs.tsv` / `availability.tsv`        |

Use `invoke --list` for descriptions. `uv run pytest` runs the tests, `uv run ruff check .` lints.

| Folder / File  | Description |
| -------------- | ----------- |
| `analysis/`    | Bundle format, validator, sprite layout, fixture builder, run selection and fetch helpers |
| `tests/`       | pytest suite and the committed fixture bundle |
| `source_data/` | Inputs — see [`source_data/CONTENT.md`](source_data/CONTENT.md) |
| `output_data/` | Outputs and the format spec — see [`output_data/CONTENT.md`](output_data/CONTENT.md) |
| `tasks.py`     | Invoke tasks |
| `invoke.yaml`  | Config: paths, source datasets, Friends settings, provenance records |
