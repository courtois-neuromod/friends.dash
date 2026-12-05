"""Where each input of the bundle-building steps lives (read-only paths, no I/O beyond globs).

`friends_root` is `source_data/cneuromod.all/friends`; `annotations_root` is
`source_data/friends_annotations`. Presence is tested with `fetch_friends.is_present`: a
git-annex symlink whose content is missing counts as absent.
"""

from pathlib import Path

from analysis.fetch_friends import is_present, season_folder
from analysis.selection import Run

# Annotation track folder under annotation_results/ -> file name pattern of one segment.
ANNOTATION_PATTERNS = {
    "manual_segmentation": "friends_{segment}_manualseg.tsv",
    "TSVpyscene": "friends_{segment}_pyscene.tsv",
    "Speech2Text": "friends_{segment}_*transcript.json",
    "DeepgazeMr": "friends_{segment}_maxpeak_coord.tsv",
}


def _first_present(folder: Path, pattern: str) -> Path | None:
    return next((p for p in sorted(Path(folder).glob(pattern)) if is_present(p)), None)


def timeseries_dir(friends_root: Path, subject: str, parcellation: str) -> Path:
    return Path(friends_root) / "timeseries" / "timeseries" / parcellation / subject


def h5_path(friends_root: Path, subject: str, parcellation: str) -> Path | None:
    """The subject's parcel timeseries h5, or None when absent."""
    return _first_present(timeseries_dir(friends_root, subject, parcellation), "*_timeseries.h5")


def dseg_path(friends_root: Path, subject: str, parcellation: str) -> Path | None:
    """The subject's parcellation dseg, or None when absent."""
    return _first_present(timeseries_dir(friends_root, subject, parcellation), "*_dseg.nii.gz")


def physio_paths(friends_root: Path, run: Run) -> dict:
    """{physio, events, quality} paths of a run's physprep files (they may be absent)."""
    func_dir = Path(friends_root) / "physprep" / run.subject / run.session / "func"
    stem = f"{run.subject}_{run.session}_task-{run.segment}"
    return {
        "physio": func_dir / f"{stem}_desc-preproc_physio.tsv.gz",
        "events": func_dir / f"{stem}_desc-physio_events.tsv",
        "quality": func_dir / f"{stem}_desc-quality.json",
    }


def video_path(friends_root: Path, segment: str) -> Path:
    """The segment's source .mkv (may be absent)."""
    return (Path(friends_root) / "bids" / "stimuli" / season_folder(segment)
            / f"friends_{segment}.mkv")


def annotation_path(annotations_root: Path, track: str, segment: str) -> Path | None:
    """The file of one annotation track for one segment, or None when absent."""
    folder = Path(annotations_root) / "annotation_results" / track / season_folder(segment)
    return _first_present(folder, ANNOTATION_PATTERNS[track].format(segment=segment))
