"""The bundle-building steps behind the `run-*` tasks: selection in, files out, counts back.

Every step only reads what `invoke fetch` left on disk (it never fetches), skips an input that
is absent with one `skipped: no <input>` line, and is idempotent by existence: an output that is
already there is left alone. Format details live in the per-lane modules; this one loops.
"""

from dataclasses import dataclass, field
from pathlib import Path

from analysis.bundle_paths import atlas_dir, run_dir, stim_dir
from analysis.fetch_friends import physio_present, video_present
from analysis.sources import dseg_path, h5_path, physio_paths, video_path


@dataclass
class Settings:
    """Everything the steps read from invoke.yaml, resolved to paths."""

    bundle: Path
    friends_root: Path
    annotations_root: Path
    parcellation: str
    labels_tsv: Path
    template_dir: Path
    alignment_file: Path
    clip_z: float = 4.0
    physio: dict = field(default_factory=dict)
    video: dict = field(default_factory=dict)
    alignment: dict = field(default_factory=dict)
    event_tracks: tuple = ("scenes", "shots", "speech")
    gaze_track: str = "DeepgazeMr"
    audio_rate_hz: float = 50.0
    surface: dict = field(default_factory=dict)
    smoke: bool = False


@dataclass
class Counts:
    built: int = 0
    present: int = 0
    skipped: int = 0

    def line(self, step):
        return f"{step}: {self.built} built, {self.present} already there, {self.skipped} skipped"


def skip_input(counts, what, reason):
    """Count a skipped item and print one `skipped: no <input>` line."""
    counts.skipped += 1
    print(f"   {what}: skipped: no {reason}")


def identity(run, run_id):
    return {"subject": run.subject, "segment": run.segment, "run": run_id,
            "session": run.session}


def template_t1(template_dir):
    """The ICBM152 T1 left by `fetch-template`, or None (never downloads)."""
    found = sorted(Path(template_dir).rglob("mni_icbm152_t1_tal_nlin_sym_09a.nii*"))
    return found[0] if found else None


def h5_columns(h5_file):
    """Column count of the subject h5 (any run key; all share the parcellation)."""
    import h5py

    with h5py.File(h5_file, "r") as handle:
        session = next(iter(handle.values()))
        return int(next(iter(session.values())).shape[1])


def atlas_step(settings, subjects):
    from analysis.atlas import build_atlas

    counts, t1 = Counts(), template_t1(settings.template_dir)
    for subject in subjects:
        out_dir = atlas_dir(settings.bundle, subject)
        dseg = dseg_path(settings.friends_root, subject, settings.parcellation)
        h5_file = h5_path(settings.friends_root, subject, settings.parcellation)
        if (out_dir / "parcels.json").is_file():
            counts.present += 1
        elif not settings.labels_tsv.is_file():
            skip_input(counts, subject, f"{settings.labels_tsv} (run `invoke fetch-parcel-labels`)")
        elif t1 is None:
            skip_input(counts, subject, f"template under {settings.template_dir} "
                                   "(run `invoke fetch-template`)")
        elif dseg is None:
            skip_input(counts, subject, "dseg")
        else:
            n_columns = h5_columns(h5_file) if h5_file else None
            build_atlas(dseg, t1, settings.labels_tsv, out_dir, n_columns=n_columns,
                        surface=settings.surface)
            counts.built += 1
    return counts


def brain_step(settings, runs, ids):
    from analysis.brain import BRAIN_FILE, build_brain
    from analysis.run_meta import lane_built

    counts = Counts()
    for run in runs:
        out_dir = run_dir(settings.bundle, run.subject, ids[run])
        h5_file = h5_path(settings.friends_root, run.subject, settings.parcellation)
        if lane_built(out_dir, "brain", BRAIN_FILE):
            counts.present += 1
        elif h5_file is None:
            skip_input(counts, f"{run.subject} {run.segment}", "timeseries h5")
        else:
            build_brain(h5_file, run, out_dir, identity(run, ids[run]), clip_z=settings.clip_z)
            counts.built += 1
    return counts


def physio_step(settings, runs, ids):
    from analysis.physio import PHYSIO_FILE, build_physio
    from analysis.run_meta import lane_built

    counts = Counts()
    for run in runs:
        out_dir = run_dir(settings.bundle, run.subject, ids[run])
        if lane_built(out_dir, "physio", PHYSIO_FILE):
            counts.present += 1
        elif not physio_present(settings.friends_root, run):
            skip_input(counts, f"{run.subject} {run.segment}", "physio")
        else:
            build_physio(physio_paths(settings.friends_root, run), out_dir,
                         identity(run, ids[run]),
                         rate_hz=settings.physio.get("rate_hz", 50),
                         channels=tuple(settings.physio.get("channels", ("PPG", "ECG", "RSP",
                                                                          "EDA"))))
            counts.built += 1
    return counts


def video_step(settings, segments):
    from analysis.video import encode_video

    counts = Counts()
    options = {k: v for k, v in settings.video.items() if k != "smoke_seconds"}
    smoke_seconds = settings.video.get("smoke_seconds", 60) if settings.smoke else None
    for segment in segments:
        target = stim_dir(settings.bundle, segment) / "video.mp4"
        if target.is_file():
            counts.present += 1
        elif not video_present(settings.friends_root, segment):
            skip_input(counts, segment, "video (run `invoke fetch-stimuli --episode ...`)")
        else:
            print(f"   {segment}: encoding video ...")
            encode_video(video_path(settings.friends_root, segment), target, options,
                         smoke_seconds=smoke_seconds)
            counts.built += 1
    return counts
