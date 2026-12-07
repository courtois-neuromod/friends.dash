"""The tracked demo player: up to date with cndash's player plus the Friends overlay, no
third-party request (the player's own rules are tested in cneuromod.dash.code)."""

import filecmp
import re
from pathlib import Path

import pytest
from cndash.player.build import brainsprite_version, build_player
from invoke import Config

ROOT = Path(__file__).resolve().parent.parent
DEMO_PLAYER = ROOT / "output_data" / "demo_player"
PINNED_BRAINSPRITE = "7ea4e77"  # cndash's pyproject.toml pin
_EXTERNAL = re.compile(r"""(?:\b(?:src|href)\s*=\s*["']|\bfetch\(\s*["'`]|\bfrom\s*["']"""
                       r"""|url\(\s*["']?)\s*https?://""", re.I)


def _same_tree(left, right):
    """Relative paths that differ (missing on one side or different bytes)."""
    names = lambda root: {p.relative_to(root) for p in root.rglob("*") if p.is_file()}  # noqa: E731
    both = names(left) & names(right)
    diff = sorted(names(left) ^ names(right))
    return diff + sorted(p for p in both if not filecmp.cmp(left / p, right / p, shallow=False))


def test_demo_player_is_up_to_date(tmp_path):
    """output_data/demo_player/ is a tracked build: it must not drift from its sources."""
    if not (DEMO_PLAYER / "index.html").is_file():
        pytest.skip("output_data/demo_player is not built")
    if not brainsprite_version().startswith(PINNED_BRAINSPRITE):
        pytest.skip(f"installed brainsprite is not the pinned {PINNED_BRAINSPRITE}")
    config = Config(project_location=str(ROOT))
    config.load_project()
    out = build_player(out=tmp_path / "demo_player", bundle_url="bundle/",
                       overlay=ROOT / config["player"]["overlay"],
                       config_overrides=dict(config["demo"]["player"]))
    assert not _same_tree(out, DEMO_PLAYER), (
        "output_data/demo_player is stale: run `invoke clean-demo-player && invoke run-demo-player`"
    )


def test_demo_player_has_no_external_urls():
    if not (DEMO_PLAYER / "index.html").is_file():
        pytest.skip("output_data/demo_player is not built")
    offenders = [f"{path.name}: {match.group(0)}"
                 for path in DEMO_PLAYER.rglob("*") if path.suffix in (".html", ".js", ".css")
                 for match in _EXTERNAL.finditer(path.read_text())]
    assert not offenders, offenders
