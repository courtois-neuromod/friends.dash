"""atlas.build_atlas on a synthetic dseg with non-contiguous labels."""

import json

import nibabel
import numpy as np
import pandas as pd
import pytest
from PIL import Image

from analysis.atlas import background_grid, build_atlas, build_demo_atlas
from analysis.bundle_format import unpack_labels
from analysis.bundle_validate import _check_atlas
from analysis.sprite_layout import sprite_shape

LABELS = [5, 17, 1003, 1060]
AFFINE = np.array([[-2.0, 0, 0, 10], [0, 2.0, 0, -20], [0, 0, 2.0, -30], [0, 0, 0, 1]])
SHAPE = (6, 5, 4)


def make_inputs(tmp_path, tsv_labels=LABELS):
    dseg = np.zeros(SHAPE, dtype=np.int32)
    for i, label in enumerate(LABELS):
        dseg[i + 1, 1:3, 1:3] = label
    nibabel.save(nibabel.Nifti1Image(dseg, AFFINE), str(tmp_path / "dseg.nii.gz"))
    t1 = np.random.default_rng(0).uniform(1, 100, (20, 20, 20)).astype(np.float32)
    t1_affine = np.diag([3.0, 3.0, 3.0, 1.0])
    t1_affine[:3, 3] = [-30, -40, -30]
    nibabel.save(nibabel.Nifti1Image(t1, t1_affine), str(tmp_path / "t1.nii.gz"))
    table = pd.DataFrame({"atlas_label": tsv_labels, "name": [f"p{v}" for v in tsv_labels],
                          "network": ["Vis", "Vis", "subcortex", "cerebellum"]})
    table.to_csv(tmp_path / "labels.tsv", sep="\t", index=False)
    return dseg


def build(tmp_path, surface=False, **kwargs):
    return build_atlas(tmp_path / "dseg.nii.gz", tmp_path / "t1.nii.gz",
                       tmp_path / "labels.tsv", tmp_path / "atlas", surface=surface, **kwargs)


def test_column_order_png_and_validation(tmp_path):
    make_inputs(tmp_path)
    summary = build(tmp_path, n_columns=4)
    assert summary["n_parcels"] == 4
    parcels = json.loads((tmp_path / "atlas" / "parcels.json").read_text())
    assert [p["atlas_label"] for p in parcels["parcels"]] == sorted(LABELS)
    assert [p["index"] for p in parcels["parcels"]] == [0, 1, 2, 3]
    png = Image.open(tmp_path / "atlas" / "labels.png").convert("RGBA")
    decoded = unpack_labels(np.asarray(png))
    assert set(np.unique(decoded)) == {-1, 0, 1, 2, 3}
    assert not list((tmp_path / "atlas").glob("*.tmp"))
    problems = []
    n = _check_atlas(tmp_path, "atlas", problems)
    assert n == 4 and problems == []


def test_centroids(tmp_path):
    make_inputs(tmp_path)
    build(tmp_path)
    parcels = json.loads((tmp_path / "atlas" / "parcels.json").read_text())["parcels"]
    # label 5 sits at x=1, y,z in 1..2 -> voxel (1, 1.5, 1.5)
    assert parcels[0]["centroid_mni"] == [8.0, -17.0, -27.0]
    assert parcels[0]["name"] == "p5" and parcels[3]["network"] == "cerebellum"


def test_background_grid_is_one_mm_same_extent(tmp_path):
    make_inputs(tmp_path)
    img = nibabel.load(str(tmp_path / "dseg.nii.gz"))
    affine, shape = background_grid(img)
    assert shape == (12, 10, 8)
    np.testing.assert_allclose(np.abs(np.diag(affine)[:3]), 1.0)
    # outer edge of the first voxel is unchanged
    old_edge = AFFINE[:3, :3] @ np.full(3, -0.5) + AFFINE[:3, 3]
    new_edge = affine[:3, :3] @ np.full(3, -0.5) + affine[:3, 3]
    np.testing.assert_allclose(old_edge, new_edge)


def test_background_grid_at_two_mm_halves_the_shape_and_keeps_the_edges(tmp_path):
    make_inputs(tmp_path)
    img = nibabel.load(str(tmp_path / "dseg.nii.gz"))
    affine, shape = background_grid(img, bg_voxel_mm=2.0)
    assert shape == (6, 5, 4)  # the dseg is already 2 mm; the default 1 mm grid is (12, 10, 8)
    np.testing.assert_allclose(np.abs(np.diag(affine)[:3]), 2.0)
    far = np.array(shape) - 0.5
    old_far = AFFINE[:3, :3] @ (np.array(SHAPE) - 0.5) + AFFINE[:3, 3]
    np.testing.assert_allclose(affine[:3, :3] @ far + affine[:3, 3], old_far)
    _, shape_4mm = background_grid(img, bg_voxel_mm=4.0)
    assert shape_4mm == (3, 2, 2)


def test_build_demo_atlas_rebuilds_the_background_and_copies_the_labels(tmp_path):
    make_inputs(tmp_path)
    build(tmp_path)
    demo = tmp_path / "demo_atlas"
    build_demo_atlas(tmp_path / "atlas", demo, tmp_path / "dseg.nii.gz", tmp_path / "t1.nii.gz",
                     2.0)
    assert (demo / "labels.png").read_bytes() == (tmp_path / "atlas" / "labels.png").read_bytes()
    parcels = json.loads((demo / "parcels.json").read_text())
    full = json.loads((tmp_path / "atlas" / "parcels.json").read_text())
    assert full["bg_sprite"]["nb_slice"] == {"X": 12, "Y": 10, "Z": 8}
    assert parcels["bg_sprite"]["nb_slice"] == {"X": 6, "Y": 5, "Z": 4}
    assert parcels["sprite"] == full["sprite"] and parcels["parcels"] == full["parcels"]
    assert Image.open(demo / "bg.png").size == (
        parcels["bg_sprite"]["n_cols"] * 5, parcels["bg_sprite"]["n_rows"] * 4)


def test_build_demo_atlas_without_sources_copies_the_directory(tmp_path):
    make_inputs(tmp_path)
    build(tmp_path)
    build_demo_atlas(tmp_path / "atlas", tmp_path / "copy", None, None, 2.0)
    for name in ("labels.png", "bg.png", "parcels.json"):
        assert (tmp_path / "copy" / name).read_bytes() == (tmp_path / "atlas" / name).read_bytes()


def test_sprite_sizes_follow_layout(tmp_path):
    make_inputs(tmp_path)
    build(tmp_path)
    parcels = json.loads((tmp_path / "atlas" / "parcels.json").read_text())
    for key, png in (("sprite", "labels.png"), ("bg_sprite", "bg.png")):
        sprite = parcels[key]
        nb = sprite["nb_slice"]
        assert (sprite["n_rows"], sprite["n_cols"]) == sprite_shape(nb["X"])
        size = Image.open(tmp_path / "atlas" / png).size
        assert size == (sprite["n_cols"] * nb["Y"], sprite["n_rows"] * nb["Z"])
    assert Image.open(tmp_path / "atlas" / "bg.png").mode == "L"


def test_label_set_mismatch_raises(tmp_path):
    make_inputs(tmp_path, tsv_labels=[5, 17, 1003, 1061])
    with pytest.raises(ValueError, match="disagree"):
        build(tmp_path)


def test_column_count_mismatch_raises(tmp_path):
    make_inputs(tmp_path)
    with pytest.raises(ValueError, match="columns"):
        build(tmp_path, n_columns=5)


def test_build_demo_atlas_copies_the_surface_pictures(tmp_path):
    make_inputs(tmp_path)
    build(tmp_path)
    for name in ("surf_bg.png", "surf_labels.png"):
        (tmp_path / "atlas" / name).write_bytes(name.encode())
    build_demo_atlas(tmp_path / "atlas", tmp_path / "demo", tmp_path / "dseg.nii.gz",
                     tmp_path / "t1.nii.gz", 2.0)
    for name in ("surf_bg.png", "surf_labels.png"):
        assert (tmp_path / "demo" / name).read_bytes() == name.encode()
