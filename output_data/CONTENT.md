# Output Data

Computed outputs of the pipeline, and the specification of the **bundle format** they follow
(version `0.3.0`). `analysis/bundle_format.py` is the only code that writes or reads bundle
binaries; a format change bumps `FORMAT_VERSION`, this spec and the fixture in one commit.

## Contents of this folder

- `bundle/` — the full bundle built by `invoke run` for the fetched selection. Ignored by git.
  What the Friends pipeline puts in it (all within the format below):
  - `atlas/sub-XX/`: one atlas per subject, from that subject's cneuromod2026 `dseg` (1134
    parcels, 2 mm grid); `bg.png` is the ICBM152 T1 resampled to the dseg field of view at 1 mm
    (about 3.5 MB per subject). Column `i` of `brain.bin` is the `i`-th sorted atlas label.
    `surf_bg.png` / `surf_labels.png` are the dseg projected on fsaverage5 (nearest, most
    frequent label) and rendered as a 2 x 2 inflated montage (lateral and medial, both
    hemispheres; `bundle.surface` in `invoke.yaml`): about 1000 of the 1134 parcels are visible,
    the others (subcortex, cerebellum, small cortical parcels) have a null centre.
  - `stim/sNNeMMx/`: `video.mp4` re-encoded from the `.mkv` (640x480 square pixels, CRF 26, one
    keyframe per second, AAC 96k; frame 0 kept, no trimming; about 77 MB per segment);
    `events.json` with tracks `scenes` (manual segmentation, merged by scene, location in the
    label), `shots` (PySceneDetect cuts) and `speech` (Speech2Text sentences, label = the
    dialogue text); `gaze_model.*` from DeepGaze MR `maxpeak_coord.tsv` (one sample per frame).
  - `sub-XX/sNNeMMx/`: `brain.bin` (parcel timeseries z-scored per parcel within the run,
    `dt_s` = `RepetitionTime`, about 0.55 MB), `physio.bin` (PPG, ECG, RSP, EDA from physprep,
    1000 -> 50 Hz with `resample_poly`, events from the `_corrected` peaks when present; about
    0.29 MB plus the events in `meta.json`; absent for runs without physprep), `meta.json`.
- `alignment.tsv` — written by `run-alignment`, one row per run it has seen (rows are added,
  never recomputed; `clean-alignment` removes them). Ignored by git (per-run, derived from
  registered-access data). Columns: `subject session segment tr n_volumes`; durations
  `bold_s` (`n_volumes x tr`), `video_s` (ffprobe of the `.mkv`), `physio_s` (samples / 1000 Hz),
  `dur_bold_video_s`, `dur_physio_bold_s` (`physio_s - (n_volumes - 1) x tr`); the lag scan
  `best_lag_s`, `peak_r`; `status` (`ok`, `flagged`, `inconclusive`) and `flags`. Lag scan: word
  intervals of the transcript convolved with a double-gamma HRF, sampled at mid-TR, correlated
  with the mean of the 30 parcels that correlate best at any lag, over -8 to +8 s in 0.25 s
  steps. `best_lag_s > 0` means the brain responds later than `t_video = t_bold` predicts (the
  video started after the first volume). Flags: `bold_video_gap` (more than 2 TR),
  `physio_gap` (more than 1 s), `lag` (more than 1 TR); `peak_r < 0.3` is `inconclusive`, not a
  failure. Empty cells mean the input was absent. Flagged runs are still built.
- `demo/` — the public demo bundle written by `invoke run-demo`, cut from the full `bundle/`
  (never from the sources). Parameters come from the `demo:` block of `invoke.yaml`: the clips
  (one per season), `clip_s` real seconds each, `time_scale`, the video size and blur, and the
  event tracks kept. Each clip is a silent, blurred, time-compressed `video.mp4`; the brain,
  physio, gaze-model and event lanes are cut to the same window and relabelled to the same clock
  (see "Time-compressed bundles" below). Only the `demo.event_tracks` are kept (the `speech` track, the
  dialogue text of each 60 s clip, included), and the `source` of each `meta.json` holds dataset commits and the clip window only, no file path. It
  is public and meant to be tracked by git; `run-demo` checks it against the limits of the
  `demo:` block before finishing. `run` and `clean` never touch it.
- `player/` — the built front end: a copy of the top-level `player/` source plus `brainsprite.js`
  and a generated `config.json` (bundle URL, brainsprite version). Ignored by git. `invoke serve`
  rebuilds it every time; `run-player` skips when it exists, so after editing `player/` use
  `clean-player` (or `serve`).
- `demo_player/` — the standalone demo player, written by `invoke run-demo-player`: the top-level
  `player/` plus the pinned `brainsprite.js` and a `config.json` made of the `demo.player`
  overrides of `invoke.yaml`, `bundle: "bundle/"` and `brainsprite_version`. About 170 kB, tracked, and rebuilt
  byte for byte from `player/` (a test checks it). It expects the bundle at `bundle/` next to its
  `index.html`, so it works only once `demo/` is placed there: cneuromod.dash copies
  `demo_player/` to `site/<id>/` and `demo/` to `site/<id>/bundle/`, then links to
  `site/<id>/index.html` from the dataset card. `run` and `clean` never touch it.
- `PROVENANCE.json` — what produced the outputs: project commit, environment, input manifest
  and output checksums. Written by `invoke run`; changes on every run, by design.

The committed synthetic bundle (`tests/fixtures/bundle/`) follows the same format and is a test
asset, not an output.

## Bundle format

### Global conventions

- All binaries are headerless and little-endian; shape, dtype and scaling live in JSON.
- **One clock.** Every time is in *bundle seconds*, equal to `video.currentTime`. `t = 0` is the
  first frame of `video.mp4`. Each lane has its own `start_s` (may be negative) and may run past
  the end of the video. The player never rescales time.
- **Time-compressed bundles** (`time_scale = k`, meaning fixed since `0.3.0`). Every stored time
  is still bundle seconds (`video.currentTime`). A lane is compressed by relabelling, never by
  resampling: `brain.dt_s = TR / k`, the physio `rate_hz` is multiplied by `k`, and event onsets
  and durations are divided by `k`. Real stimulus time is `source_start_s + t * time_scale`
  (`source_start_s` is per segment, in `index.json`). A full bundle has `1` and `0`. Player
  options that are durations (`hemodynamic_shift_s`, `window_s`) are real seconds; the
  player divides them by `time_scale`.
- BOLD is stored on acquisition time, with no hemodynamic shift. A display shift is a player
  option, never baked into data.
- Missing-value sentinels: `-128` (int8) and `-32768` (int16).
- JSON is written with sorted keys, floats rounded to 9 significant digits, a trailing newline.
- No `http(s)://` URL appears in any JSON file: bundles are self-contained.

### Layout

```
index.json
atlas/<atlas_id>/  bg.png  labels.png  parcels.json  [surf_bg.png  surf_labels.png]
stim/<segment>/    video.mp4  events.json  [gaze_model.bin  gaze_model.json]  [audio_envelope.bin  audio_envelope.json]
<subject>/<run>/   brain.bin  meta.json  [physio.bin]  [gaze.bin]
```

`<segment>` is e.g. `s01e01a`; `<run>` is the segment, or `<segment>_run-2` for a repeated viewing.

### `index.json`

`format_version`, `kind` (`full` | `demo` | `fixture`), `time_scale`, `seasons`
(`id`, `label`, `segments`: segment ids), `segments` (`id`, `season`, `label`, `video`, `events`,
`duration_s`, `width`, `height`, `fps`, `has_audio`, `source_start_s`, and optionally `gaze_model` and
`audio_envelope`: the path of the segment's `gaze_model.json` / `audio_envelope.json`), `subjects` (`id`,
`atlas`: path of the atlas directory), `runs` (`subject`, `segment`, `run`, `session`, `path`,
`lanes: {brain, physio, gaze}` booleans that must match the files on disk). A subject may point
to a shared atlas or to its own.

A `demo` bundle (since `0.3.0`) has `has_audio: false` on every segment, and the `source` of
its `meta.json` holds dataset commits and the clip window only, no file paths.

### `atlas/<id>/parcels.json`

- `sprite`: the label sprite — `nb_slice {X, Y, Z}`, `n_cols`, `n_rows`, `affine` (4x4),
  `layout: "brainsprite"`. Layout is brainsprite's `_data_to_sprite`: `n_rows = ceil(sqrt(X))`,
  `n_cols = ceil(X / n_rows)`; the tile of slice `x` is `data[x, :, ::-1].T` (Y wide, Z high),
  placed row by row. PNG size is `n_cols * Y` by `n_rows * Z`.
- `bg_sprite`: same fields for `bg.png`, which may be finer than the labels.
- `parcels`: array ordered by **column index** of `brain.bin`, each
  `{index, atlas_label, name, network, centroid_mni}`. `atlas_label` is the id in the source
  atlas and need not be contiguous.

`labels.png` is RGBA with value `v = index + 1` (0 = background): `R = v & 255`, `G = v >> 8`,
`B = 0`, `A = 255`. Nearest-neighbour only, never smoothed. Its values are exactly `0..n_parcels`.
`bg.png` is a greyscale anatomical sprite.

**Surface view (optional, since `0.5.0`).** `parcels.json` may hold a `surface` block, with two
more files in the atlas directory:

- `sprite`: the sprite descriptor (same fields as above) of both pictures. A rendered surface
  montage of `H` rows and `W` columns is a volume with one sagittal slice:
  `nb_slice {X: 1, Y: W, Z: H}`, `n_cols = n_rows = 1`, identity `affine`. Voxel `(0, y, z)` is
  the pixel in column `y` and row `H - 1 - z`, so each PNG is simply the picture.
- `mesh`: the surface the parcels were projected on (e.g. `fsaverage5`); `views`: the panels of
  the montage, in reading order (e.g. `lateral_left`, `lateral_right`, `medial_left`,
  `medial_right`).
- `centers`: one entry per parcel, by column index: `[y, z]`, a voxel inside the parcel (the
  pixel of its largest blob nearest that blob's centre of mass), or `null` when the parcel is not
  visible on the surface.

`surf_labels.png` follows the `labels.png` encoding; its values lie within `0..n_parcels` (not
every parcel needs to appear). `surf_bg.png` is the greyscale shaded montage, pixel-aligned with
the labels. An atlas without `surface` is valid: the player then shows the volume only.

### `brain.bin`

int8, shape `(n_frames, n_parcels)`, frame-major so one frame is one contiguous slice.
`z = q * scale` with `scale = clip_z / 127` (default `clip_z = 4`); `-128` is missing.
Described in `meta.json` under `brain`:
`{file, dtype, n_frames, n_parcels, start_s, dt_s, scale, missing}`.
Frame `i` covers `[start_s + i * dt_s, start_s + (i + 1) * dt_s)`.

`dt_s` is required in every run's `meta.json` and is the only source of the frame period: the
pipeline copies it from `RepetitionTime` of that run's `*_bold.json` and fails on a run whose
sidecar lacks it. The player reads `dt_s` per run and may not assume runs share it. The
validator rejects a missing or non-positive `dt_s`. No TR constant exists anywhere.

### Signal block (`physio.bin` and `gaze.bin`)

int16, planar: channel `c` holds samples `[c*n, (c+1)*n)`. Descriptor in `meta.json`:
`{file, dtype, n_samples, start_s, rate_hz, missing, channels: [{name, unit, scale, offset}]}`;
value `= q * scale + offset`; `-32768` is missing.

- `physio`: channels from `PPG ECG RSP EDA` (any subset), unit `a.u.`, each with
  `qc: {percent_valid, pass}`; plus `events`, a map of name to sorted onset lists in bundle
  seconds (`r_peak`, `systolic_peak`, `scr_onset`, `scr_peak`, `inhale_max`, `exhale_max`).
- `gaze`: channels `x`, `y` (required) and `pupil`, `confidence` (optional). `x`, `y` are fractions
  of the **video frame**, origin top-left, x to the right, y down; off-frame values are allowed
  (`scale = 1e-4`). Run-level `gaze` is always **measured** eye tracking.

### `stim/<segment>/gaze_model.json` and `gaze_model.bin` (since `0.2.0`)

Gaze **predicted by a saliency model** from the video alone (DeepGaze MR for Friends). It is a
property of the stimulus, not of a subject, so it lives next to the video and is never mixed with
the run-level `gaze` lane. `gaze_model.json` is a signal block descriptor (as above) with
channels `x`, `y` (required, same convention and scale as `gaze`) and optionally `n_peaks` (the
number of competing saliency maxima in the frame), plus three keys: `kind: "model"`, `model`
(e.g. `"DeepGaze MR"`) and `label` (e.g. `"DeepGaze MR (model prediction)"`). One sample per video
frame: `rate_hz` is the video fps and `start_s` is `0`. The player draws it with its own marker
and a visible "model prediction" legend.

### `stim/<segment>/audio_envelope.json` and `audio_envelope.bin` (since `0.4.0`)

Loudness of the soundtrack, optional. A signal block descriptor (as above) with one channel
`rms` (unit `a.u.`): the soundtrack mixed to mono, RMS over consecutive windows of
`1 / rate_hz` seconds (default `rate_hz` 50), `start_s` is `0` on the bundle clock. A 50 Hz
broadband envelope does not carry intelligible speech, so a demo bundle (`has_audio: false`) may
include it. The player draws it as an "Audio" row of the parcel lane.

### `meta.json`

`subject`, `segment`, `run`, `session`, `source` (free-form: paths and datalad commits of the
inputs), `brain`, and optionally `physio` and `gaze` descriptors as above.

### `events.json`

`{duration_s, tracks: [{id, label, kind: "interval" | "point", events: [{onset_s, duration_s,
label}]}]}`. Generic on purpose: the annotation source must not change the format.

An interval event may hold `words` (optional, since `0.6.0`): `[{onset_s, duration_s, text}]`,
the timing of each word said, in the same seconds as the event, sorted by onset and inside
`[0, duration_s]` of the file. The `speech` track carries them (Speech2Text word timings); the
player fills its subtitle word by word with them, or shares the sentence time out by word length
when they are absent. A word said outside a demo clip is kept, clamped to the clip's start
(duration 0, already said) or end (never said), so the sentence text stays whole.

### `video.mp4`

H.264, yuv420p, `+faststart`, constant frame rate, audio optional (`has_audio`).
