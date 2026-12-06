import filecmp
import json
import re
from pathlib import Path

import pytest
from invoke import Config

from analysis.player_build import brainsprite_js_path, brainsprite_version, build_player

ROOT = Path(__file__).resolve().parent.parent
REAL_PLAYER = ROOT / "player"
DEMO_PLAYER = ROOT / "output_data" / "demo_player"
PINNED_BRAINSPRITE = "ab16f74"  # pyproject.toml pin


@pytest.fixture
def src(tmp_path):
    src = tmp_path / "src"
    (src / "js").mkdir(parents=True)
    (src / "index.html").write_text("<html></html>")
    (src / "js" / "main.js").write_text("export const x = 1;")
    (src / "config.json").write_text(json.dumps({"title": "T", "bundle": "old/"}))
    return src


def test_build(src, tmp_path):
    out = tmp_path / "out" / "player"
    out.parent.mkdir()
    build_player(src, out)
    assert (out / "index.html").read_text() == "<html></html>"
    assert (out / "js" / "main.js").is_file()
    assert (out / "brainsprite.js").read_bytes() == brainsprite_js_path().read_bytes()
    config = json.loads((out / "config.json").read_text())
    assert config["bundle"] == "bundle/" and config["title"] == "T"
    assert re.fullmatch(r"[0-9a-f]{7}|.+", config["brainsprite_version"])
    assert not (out.parent / "player.tmp").exists()


def test_overrides_and_rebuild(src, tmp_path):
    out = tmp_path / "player"
    build_player(src, out, bundle_url="b/")
    (out / "stale.txt").write_text("x")
    build_player(src, out, bundle_url="b/", config_overrides={"extra": 1})
    config = json.loads((out / "config.json").read_text())
    assert config["bundle"] == "b/" and config["extra"] == 1
    assert not (out / "stale.txt").exists()
    assert not (tmp_path / "player.tmp").exists()


def test_no_config_in_src(src, tmp_path):
    (src / "config.json").unlink()
    out = tmp_path / "player"
    build_player(src, out)
    assert json.loads((out / "config.json").read_text())["bundle"] == "bundle/"


def test_failed_build_leaves_no_tmp(src, tmp_path):
    out = tmp_path / "player"
    with pytest.raises(FileNotFoundError):
        build_player(src, out, brainsprite_js=tmp_path / "missing.js")
    assert not out.exists() and not (tmp_path / "player.tmp").exists()


def test_missing_src(tmp_path):
    with pytest.raises(FileNotFoundError):
        build_player(tmp_path / "nope", tmp_path / "out")


# --- rules on the real player/ sources ----------------------------------------------------------
def _real_files(*suffixes, root=REAL_PLAYER):
    if not (root / "index.html").is_file():
        pytest.skip(f"{root.name}/index.html does not exist yet")
    return [p for p in root.rglob("*") if p.is_file() and p.suffix in suffixes]


_URL = r"https?://"
_EXTERNAL = [
    re.compile(rf"""\b(?:src|href)\s*=\s*["']\s*{_URL}""", re.I),
    re.compile(rf"""\bfetch\(\s*["'`]\s*{_URL}"""),
    re.compile(rf"""\bimport\b[^;]*?\bfrom\s*["']\s*{_URL}"""),
    re.compile(rf"""\bimport\s*\(\s*["'`]\s*{_URL}"""),
    re.compile(rf"""\bimport\s*["']\s*{_URL}"""),
    re.compile(rf"""url\(\s*["']?\s*{_URL}"""),
]


@pytest.mark.parametrize("root", [REAL_PLAYER, DEMO_PLAYER], ids=["player", "demo_player"])
def test_player_has_no_external_urls(root):
    """cneuromod.dash embeds the player: nothing may be loaded from another origin."""
    offenders = []
    for path in _real_files(".html", ".js", ".mjs", ".css", root=root):
        text = path.read_text()
        offenders += [f"{path.relative_to(root)}: {m.group(0)}"
                      for rx in _EXTERNAL for m in rx.finditer(text)]
    assert not offenders, offenders


_IMPORT = re.compile(r"""(?:\bimport\b[^;'"]*?\bfrom\s*|\bimport\s*|\bexport\b[^;'"]*?\bfrom\s*)"""
                     r"""["'](\.{1,2}/[^"']+)["']""")


def test_relative_imports_resolve():
    for path in _real_files(".js", ".mjs"):
        if "js" not in path.relative_to(REAL_PLAYER).parts[:1]:
            continue
        for target in _IMPORT.findall(path.read_text()):
            assert (path.parent / target).resolve().is_file(), f"{path}: {target}"


# --- the tracked embedded demo player -----------------------------------------------------------
def _same_tree(left, right):
    """Relative paths that differ (missing on one side or different bytes)."""
    names = lambda root: {p.relative_to(root) for p in root.rglob("*") if p.is_file()}  # noqa: E731
    both = names(left) & names(right)
    diff = sorted(names(left) ^ names(right))
    return diff + sorted(p for p in both if not filecmp.cmp(left / p, right / p, shallow=False))


def test_demo_player_is_up_to_date(tmp_path):
    """output_data/demo_player/ is a tracked build of player/: it must not drift from its source."""
    if not (DEMO_PLAYER / "index.html").is_file():
        pytest.skip("output_data/demo_player is not built")
    if not brainsprite_version().startswith(PINNED_BRAINSPRITE):
        pytest.skip(f"installed brainsprite is not the pinned {PINNED_BRAINSPRITE}")
    config = Config(project_location=str(ROOT))
    config.load_project()
    cfg = config
    out = build_player(ROOT / cfg["player"]["src"], tmp_path / "demo_player", bundle_url="bundle/",
                       config_overrides={**dict(cfg["demo"]["player"]), "embedded": True})
    assert not _same_tree(out, DEMO_PLAYER), (
        "output_data/demo_player is stale: run `invoke clean-demo-player && invoke run-demo-player`"
    )
