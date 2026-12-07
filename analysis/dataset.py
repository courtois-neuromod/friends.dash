"""The Friends adapter of cndash (contract: `cndash/dataset.py` in cneuromod.dash.code).

A segment is a BIDS task `sNNeMMx` (season, episode, half); its group is the season `sNN`.
Annotation tracks, the DeepGaze MR model gaze and the Speech2Text transcripts come from the
public `friends_annotations` repository (`datasets.friends_annotations` in invoke.yaml), under
`annotation_results/<track>/s<N>/`.
"""

import json
import re
from pathlib import Path

import pandas as pd
from cndash.sources.presence import first_present, is_present, remove_link_or_tree

TASK = re.compile(r"^s(?P<season>\d{2})e(?P<episode>\d{2})(?P<half>[a-z])$")
GROUP_FLAG = re.compile(r"^s?(\d{1,2})$")
SEGMENT_FLAG = re.compile(r"^s(\d{1,2})(?:e(\d{1,2})([a-z])?)?$")

GROUP_LABEL = "Season"
STIMULUS_MB = 580  # one friends_sNNeMMx.mkv
GAZE_MODEL = "DeepGaze MR"
ANNOTATIONS = "friends_annotations"  # the `datasets:` entry of invoke.yaml

# Annotation track folder under annotation_results/ -> file name pattern of one segment.
ANNOTATION_PATTERNS = {
    "manual_segmentation": "friends_{segment}_manualseg.tsv",
    "TSVpyscene": "friends_{segment}_pyscene.tsv",
    "Speech2Text": "friends_{segment}_*transcript.json",
    "DeepgazeMr": "friends_{segment}_maxpeak_coord.tsv",
}
TRACKS = {  # bundle track id -> (label, kind, source folder)
    "scenes": ("Scenes", "interval", "manual_segmentation"),
    "shots": ("Shot cuts", "point", "TSVpyscene"),
    "speech": ("Speech", "interval", "Speech2Text"),
}
LOCATIONS = {
    "loc_apt1_Mon_Rach": "apartment (Monica & Rachel)",
    "loc_apt2_Chan_Joey": "apartment (Chandler & Joey)",
    "loc_apt3_Ross": "apartment (Ross)",
    "loc_apt4_Phoeb_Rach": "apartment (Phoebe & Rachel)",
    "loc_coffeeshop": "coffee shop",
    "loc_outside": "outside",
    "loc_other": "other",
}


# --------------------------------------------------------------------------- #
# Names
# --------------------------------------------------------------------------- #
def parse_task(task):
    """`s01e02a` -> (`s01`, "Episode 2, part a"); None for any other task."""
    match = TASK.match(task)
    if match is None:
        return None
    return f"s{match['season']}", f"Episode {int(match['episode'])}, part {match['half']}"


def group_label(group: str) -> str:
    return f"Season {int(group[1:])}"


def normalise_group(value: str) -> str:
    """`--group` accepts 1, 01, s1 or s01."""
    match = GROUP_FLAG.match(value)
    if match is None:
        raise ValueError(f"Malformed season {value!r}; use e.g. 1, 01 or s01")
    return f"s{int(match[1]):02d}"


def normalise_segment(value: str) -> str:
    """`--segment` accepts s1e2a, s01e02 (both halves) or s01 (a whole season)."""
    match = SEGMENT_FLAG.match(value)
    if match is None:
        raise ValueError(f"Malformed segment {value!r}; use e.g. s01e02 or s01e02a")
    episode = f"e{int(match[2]):02d}{match[3] or ''}" if match[2] else ""
    return f"s{int(match[1]):02d}{episode}"


def season_folder(segment: str) -> str:
    """`s01e02a` -> `s1` (the stimuli and annotation folders carry no leading zero)."""
    return f"s{int(segment[1:3])}"


def stimulus_path(root, segment) -> Path:
    """The segment's source .mkv under the friends dataset root (may be absent)."""
    return Path(root) / "bids" / "stimuli" / season_folder(segment) / f"friends_{segment}.mkv"


# --------------------------------------------------------------------------- #
# Annotations
# --------------------------------------------------------------------------- #
def annotation_path(annotations_root, track: str, segment: str) -> Path | None:
    """The file of one annotation track for one segment, or None when absent."""
    folder = Path(annotations_root) / "annotation_results" / track / season_folder(segment)
    return first_present(folder, ANNOTATION_PATTERNS[track].format(segment=segment))


def _scene_events(path) -> list:
    """One interval per `scene` (min onset, max offset), labelled with its location."""
    table = pd.read_csv(path, sep="\t")
    events = []
    for scene, rows in table.groupby("scene", sort=True):
        label = f"Scene {scene}"
        place = next((name for col, name in LOCATIONS.items()
                      if col in rows and rows[col].astype(bool).any()), None)
        onset, offset = float(rows["onset"].min()), float(rows["offset"].max())
        events.append({"onset_s": onset, "duration_s": offset - onset,
                       "label": f"{label} · {place}" if place else label})
    return events


def _shot_events(path) -> list:
    """One point per cut; the first shot, at 0, is not a cut."""
    onsets = pd.read_csv(path, sep="\t")["onset"].astype(float)
    return [{"onset_s": onset, "duration_s": 0.0, "label": "cut"} for onset in onsets if onset > 0]


def _speech_events(path) -> list:
    """One interval per sentence, with its words' timings (`words`, format `0.6.0`)."""
    sentences = json.loads(Path(path).read_text())["sentences"]
    return [{"onset_s": float(s["start"]), "duration_s": float(s["end"]) - float(s["start"]),
             "label": s["text"].strip(),
             "words": [{"onset_s": float(w["start"]),
                        "duration_s": float(w["end"]) - float(w["start"]),
                        "text": w["word"].strip()} for w in s.get("words", [])]}
            for s in sentences]


_READERS = {"scenes": _scene_events, "shots": _shot_events, "speech": _speech_events}


def event_tracks(roots, segment, tracks) -> dict:
    """`{track: {label, kind, events}}` for the requested tracks whose file exists."""
    found = {}
    for track in tracks:
        label, kind, folder = TRACKS[track]
        path = annotation_path(roots[ANNOTATIONS], folder, segment)
        if path is not None:
            found[track] = {"label": label, "kind": kind, "events": _READERS[track](path)}
    return found


def gaze_model_path(roots, segment) -> Path | None:
    """DeepGaze MR `maxpeak_coord.tsv` (h, w, p per frame, source pixels) of the segment."""
    return annotation_path(roots[ANNOTATIONS], "DeepgazeMr", segment)


def transcript_path(roots, segment) -> Path | None:
    """The Speech2Text transcript of the segment (speech-to-BOLD alignment report)."""
    return annotation_path(roots[ANNOTATIONS], "Speech2Text", segment)


def annotations_status(roots, segment) -> str:
    """`yes` / `partial` / `no`: how many of the annotation tracks have a file for the segment."""
    folder = Path(roots[ANNOTATIONS]) / "annotation_results"
    found = [any(is_present(p) for p in (folder / track / season_folder(segment))
                 .glob(f"*{segment}*")) for track in ANNOTATION_PATTERNS]
    return "no" if not any(found) else "yes" if all(found) else "partial"


# --------------------------------------------------------------------------- #
# Fetch hooks (called by cndash's `fetch` and `clean-source`)
# --------------------------------------------------------------------------- #
def extra_fetch(c, source=None):
    """Make the public friends_annotations repository available (fetch-annotations)."""
    from airoh.datalad import install_dataset

    install_dataset(c, ANNOTATIONS, source=source)
    root = Path(c.config.get("datasets", {})[ANNOTATIONS]["output_dir"])
    for track in ANNOTATION_PATTERNS:
        found = (root / "annotation_results" / track).is_dir()
        print(f"   {track}: {'found' if found else 'MISSING'}")


def extra_clean_source(c):
    """Remove the friends_annotations clone (or symlink) under source_data/."""
    path = Path(c.config.get("datasets", {})[ANNOTATIONS]["output_dir"])
    print(f"{path}: {remove_link_or_tree(path, is_clone=True)}")
