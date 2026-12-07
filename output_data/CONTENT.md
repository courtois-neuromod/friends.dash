# Output Data

Computed outputs of the pipeline. They follow the **bundle format** of the pinned `cndash`
package (version `0.7.0`, see the last section).

## Contents of this folder

- `bundle/` — the full bundle built by `invoke run` for the fetched selection. Ignored by git.
  What the Friends pipeline puts in it (all within the format below):
  - `atlas/sub-XX/`: one atlas per subject, from that subject's cneuromod2026 `dseg` (1134
    parcels, 2 mm grid); `bg.png` is the 1 mm MNI152NLin2009cAsym T1 resampled to the dseg field of view at 1 mm
    (about 3.5 MB per subject). Column `i` of `brain.bin` is the `i`-th sorted atlas label.
    `surf_bg.png` / `surf_labels.png` are the dseg projected on fsaverage (full resolution, rendered at dpi 200; nearest, most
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
- `player/` — the built front end: cndash's player plus `brainsprite.js` and a generated
  `config.json` (cndash's defaults, then `player/config.json` of this repository, bundle URL,
  brainsprite version). Ignored by git. `invoke serve` rebuilds it every time; `run-player`
  skips when it exists, so after editing `player/config.json` use `clean-player` (or `serve`).
- `demo_player/` — the standalone demo player, written by `invoke run-demo-player`: the same
  build with the `demo.player` overrides of `invoke.yaml` on top, `bundle: "bundle/"`. About
  170 kB, tracked, and rebuilt byte for byte from the pinned cndash and `player/config.json` (a
  test checks it). It expects the bundle at `bundle/` next to its
  `index.html`, so it works only once `demo/` is placed there: cneuromod.dash copies
  `demo_player/` to `site/<id>/` and `demo/` to `site/<id>/bundle/`, then links to
  `site/<id>/index.html` from the dataset card. `run` and `clean` never touch it.
- `PROVENANCE.json` — what produced the outputs: project commit, environment, input manifest
  and output checksums. Written by `invoke run`; changes on every run, by design.

The synthetic fixture bundle ships with cndash (`invoke serve --fixture`); it is a test asset,
not an output.

## Bundle format

The bundle format (`0.7.0`) is specified in `FORMAT.md` of the pinned `cndash` package
(`src/cndash/FORMAT.md` in cneuromod.dash.code); `cndash/bundle/format.py` is the only code that
writes or reads bundle binaries. For Friends, `group_label` is `Season`, groups are `s01` to
`s06` (labelled `Season N`) and segment labels read `Episode M, part x` (`analysis/dataset.py`).
