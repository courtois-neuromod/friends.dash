"""analysis/surface.py: tiling, decoding and centres on synthetic arrays; one real render."""

import json

import nibabel
import numpy as np
import pytest
from PIL import Image

from analysis.bundle_format import write_json
from analysis.bundle_validate import _check_atlas
from analysis.surface import (
    build_surface,
    decode,
    face_majority,
    montage_boxes,
    parcel_centers,
    picture_volume,
    stored_values,
    tile,
    write_surface,
)


def test_stored_values_map_atlas_labels_to_column_index_plus_one():
    data = np.array([[[0, 5], [17, 1003]], [[99, 5], [0, 0]]], dtype=np.int32)
    out = stored_values(nibabel.Nifti1Image(data, np.eye(4)), [5, 17, 1003])
    assert out.tolist() == [[[0, 1], [2, 3]], [[0, 1], [0, 0]]]  # 99 is not listed: 0


def test_face_majority():
    faces = np.array([[0, 1, 2], [0, 1, 3], [1, 2, 3]])
    assert face_majority([4, 7, 7, 4], faces).tolist() == [7, 4, 7]


def test_tile_crops_each_quadrant_into_a_tight_grid():
    image = np.zeros((20, 30), dtype=np.int64)
    image[2:5, 3:9] = 1      # top-left, 3 x 6
    image[12:14, 20:22] = 2  # bottom-right, 2 x 2
    image[1:3, 16:18] = 3    # top-right
    image[15:16, 1:2] = 4    # bottom-left
    boxes = montage_boxes(image)
    assert boxes[0] == (slice(2, 5), slice(3, 9))
    out = tile(image, boxes, top=5, margin=1)
    cell_h, cell_w = 3 + 2, 6 + 2
    assert out.shape == (5 + 2 * cell_h, 2 * cell_w)
    assert not out[:5].any()
    assert sorted(np.unique(out).tolist()) == [0, 1, 2, 3, 4]
    assert (out == 1).sum() == 18 and (out[5:5 + cell_h, :cell_w] == 1).sum() == 18
    assert (out[5 + cell_h:, cell_w:] == 2).sum() == 4


def test_tile_rejects_an_empty_quadrant():
    image = np.zeros((10, 10))
    image[1, 1] = 1
    with pytest.raises(ValueError, match="empty quadrant"):
        montage_boxes(image)


def test_decode_ignores_blue_pixels():
    encoded = np.zeros((1, 3, 4), dtype=np.uint8)
    encoded[0, 0] = [4, 1, 0, 255]    # 260
    encoded[0, 1] = [4, 1, 9, 255]    # blue: not a label
    encoded[0, 2] = [7, 0, 0, 255]
    assert decode(encoded).tolist() == [[260, 0, 7]]


def test_parcel_centers_use_the_largest_blob_and_flip_rows():
    picture = np.zeros((10, 12), dtype=np.int64)
    picture[1:4, 1:4] = 1       # parcel 0: a 3 x 3 blob centred on (2, 2)
    picture[8, 10] = 1          # and a single stray pixel
    picture[5:7, 6:12] = 3      # parcel 2
    centers = parcel_centers(picture, 4)
    assert centers[0] == [2, 10 - 1 - 2]
    assert centers[1] is None and centers[3] is None
    y, z = centers[2]
    assert picture[10 - 1 - z, y] == 3


def test_picture_volume_is_the_picture_as_a_sprite():
    from analysis.sprite_layout import volume_to_sprite

    picture = np.arange(12).reshape(3, 4)
    vol = np.asarray(picture_volume(picture, np.int32).dataobj)
    assert vol.shape == (1, 4, 3)
    assert np.array_equal(volume_to_sprite(vol), picture)


def _write_atlas_json(atlas_dir, n_parcels, surface):
    write_json(atlas_dir / "parcels.json", {
        "sprite": {"nb_slice": {"X": 1, "Y": 1, "Z": 1}, "n_cols": 1, "n_rows": 1,
                   "affine": np.eye(4).tolist(), "layout": "brainsprite"},
        "bg_sprite": {"nb_slice": {"X": 1, "Y": 1, "Z": 1}, "n_cols": 1, "n_rows": 1,
                      "affine": np.eye(4).tolist(), "layout": "brainsprite"},
        "parcels": [{"index": i, "atlas_label": i + 1, "name": f"p{i}", "network": "n",
                     "centroid_mni": [0, 0, 0]} for i in range(n_parcels)],
        "surface": surface})
    from analysis.bundle_format import pack_labels

    # a 1 x 1 volume atlas that holds every parcel would not fit: the volume check is not the
    # point here, so only surface problems are looked at
    Image.fromarray(pack_labels(np.zeros((1, 1), dtype=np.int64)), "RGBA").save(
        atlas_dir / "labels.png")
    Image.fromarray(np.zeros((1, 1), dtype=np.uint8), "L").save(atlas_dir / "bg.png")


def test_write_surface_round_trips_and_validates(tmp_path):
    decoded = np.zeros((12, 16), dtype=np.int64)
    decoded[4:8, 2:6] = 1
    decoded[4:8, 9:14] = 2
    gray = np.where(decoded > 0, 120, 0).astype(np.uint8)
    block = write_surface(gray, decoded, 3, tmp_path)
    assert block["sprite"]["nb_slice"] == {"X": 1, "Y": 16, "Z": 12}
    assert block["centers"][2] is None
    stored = np.asarray(Image.open(tmp_path / "surf_labels.png").convert("RGBA"))
    assert np.array_equal(stored[..., 0], decoded)
    assert Image.open(tmp_path / "surf_bg.png").size == (16, 12)
    _write_atlas_json(tmp_path, 3, block)
    problems = []
    _check_atlas(tmp_path.parent, tmp_path.name, problems)
    assert not [p for p in problems if p.startswith(f"{tmp_path.name} surface")]


def test_write_surface_rejects_out_of_range_values(tmp_path):
    decoded = np.zeros((4, 4), dtype=np.int64)
    decoded[1, 1] = 9
    with pytest.raises(ValueError, match="outside 0..3"):
        write_surface(np.zeros((4, 4), dtype=np.uint8), decoded, 3, tmp_path)


def test_real_fsaverage5_render(tmp_path):
    """Slabs of an MNI-space dseg on fsaverage5 (ships with nilearn): aligned pictures."""
    affine = np.diag([4.0, 4.0, 4.0, 1.0])
    affine[:3, 3] = [-80, -120, -80]
    grid = np.indices((41, 51, 41))
    x = grid[0] * 4 - 80
    y = grid[1] * 4 - 120
    dseg = np.where(x < 0, 10, 20) + np.where(y < -20, 0, 1)  # 10, 11, 20, 21
    dseg[:, :, :5] = 99  # below the cortex: in the dseg, never on the surface
    labels = [10, 11, 20, 21, 99]
    atlas_dir = tmp_path / "atlas"
    atlas_dir.mkdir()
    block = build_surface(nibabel.Nifti1Image(dseg.astype(np.int32), affine), labels, atlas_dir,
                          {"top_band_px": 30})
    gray = np.asarray(Image.open(atlas_dir / "surf_bg.png"))
    rgba = np.asarray(Image.open(atlas_dir / "surf_labels.png").convert("RGBA"))
    values = rgba[..., 0].astype(np.int64) + (rgba[..., 1].astype(np.int64) << 8)
    assert gray.shape == values.shape
    assert not gray[:30].any() and not values[:30].any()
    assert values.max() <= len(labels)
    assert set(np.unique(values)) >= {0, 1, 2, 3, 4}
    labelled, brain = values > 0, gray > 0
    assert (labelled & ~brain).sum() < 0.01 * labelled.sum()   # labels sit on the brain
    assert (brain & ~labelled).sum() < 0.05 * brain.sum()      # and cover it
    assert block["centers"][4] is None and all(block["centers"][:4])
    _write_atlas_json(atlas_dir, len(labels), block)
    problems = []
    _check_atlas(tmp_path, "atlas", problems)
    assert not [p for p in problems if p.startswith("atlas surface")]
    assert json.loads((atlas_dir / "parcels.json").read_text())["surface"]["mesh"] == "fsaverage5"
