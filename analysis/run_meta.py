"""Read-modify-write of a run's meta.json, shared by the brain and physio steps."""

import json
import subprocess
from pathlib import Path

from analysis.bundle_format import write_json

IDENTITY_KEYS = ("subject", "segment", "run", "session")


def _read(run_dir: Path) -> dict:
    path = Path(run_dir) / "meta.json"
    return json.loads(path.read_text()) if path.exists() else {}


def update_meta(run_dir, identity: dict, lane: str, descriptor: dict, source: dict) -> dict:
    """Set `meta[lane]` and `meta["source"][lane]`, creating meta.json if absent."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = _read(run_dir)
    meta.update({key: identity[key] for key in IDENTITY_KEYS})
    meta[lane] = descriptor
    meta.setdefault("source", {})[lane] = source
    write_json(run_dir / "meta.json", meta)
    return meta


def lane_built(run_dir, lane: str, filename: str) -> bool:
    """True when the lane's .bin exists and its descriptor is in meta.json."""
    return (Path(run_dir) / filename).exists() and lane in _read(Path(run_dir))


def remove_lane(run_dir, lane: str, filename: str) -> None:
    """Delete a lane's .bin and meta entries; drop meta.json and the run dir when empty."""
    run_dir = Path(run_dir)
    (run_dir / filename).unlink(missing_ok=True)
    meta = _read(run_dir)
    meta.pop(lane, None)
    meta.get("source", {}).pop(lane, None)
    if any(key in meta for key in ("brain", "physio", "gaze")):
        write_json(run_dir / "meta.json", meta)
        return
    (run_dir / "meta.json").unlink(missing_ok=True)
    if run_dir.is_dir() and not any(run_dir.iterdir()):
        run_dir.rmdir()


def dataset_commit(path) -> str | None:
    """Git HEAD commit of the repository containing `path`, or None on failure."""
    path = Path(path)
    folder = path if path.is_dir() else path.parent
    try:
        out = subprocess.run(
            ["git", "-C", str(folder), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip() or None
