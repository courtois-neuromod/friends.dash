# friends.dash

Builds the data bundle behind a dashboard that plays CNeuroMod *Friends* viewing sessions: the
video, parcellated BOLD, physiology, gaze and annotations on one clock. Built with
[`airoh`](https://pypi.org/project/airoh/) on the [`invoke`](https://www.pyinvoke.org/) task runner.
All inputs are registered-access CNeuroMod data.

**Status (Part 0):** bundle format, validator and a synthetic fixture. No real data is read yet.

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

| Task              | Description                                                                   |
| ----------------- | ----------------------------------------------------------------------------- |
| `fetch`           | Stub (Part 2): retrieves the sources and records `source_data/MANIFEST.json`   |
| `run`             | Stub (Part 3): full pipeline; `--force` cleans first                           |
| `run-fixture`     | Regenerates `tests/fixtures/bundle/`; `--video` re-encodes the mp4             |
| `validate-bundle` | Validates a bundle (`--bundle PATH`); exits non-zero on problems               |
| `run-smoke`       | Rebuilds the fixture, validates it, compares it with the committed one         |
| `verify`          | Checks that code, config, data and docs still agree                            |
| `clean`           | Stub: removes computed outputs, never `tests/fixtures/`                        |
| `clean-source`    | Stub: removes downloaded source data                                           |

Use `invoke --list` for descriptions. `uv run pytest` runs the tests, `uv run ruff check .` lints.

| Folder / File  | Description |
| -------------- | ----------- |
| `analysis/`    | Bundle format, validator, sprite layout, fixture builder |
| `tests/`       | pytest suite and the committed fixture bundle |
| `source_data/` | Inputs — see [`source_data/CONTENT.md`](source_data/CONTENT.md) |
| `output_data/` | Outputs and the format spec — see [`output_data/CONTENT.md`](output_data/CONTENT.md) |
| `tasks.py`     | Invoke tasks |
| `invoke.yaml`  | Config: paths and provenance records |
