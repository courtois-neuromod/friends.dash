"""Build one atlas directory (labels.png, bg.png, parcels.json, surface pictures) from a dseg;
its demo copy."""

import json
import shutil
from pathlib import Path

import nibabel
import numpy as np
from brainsprite import save_label_sprite
from nilearn.image import resample_img
from PIL import Image
from scipy import ndimage

from analysis.bundle_format import unpack_labels, write_json
from analysis.bundle_paths import atomic_output
from analysis.parcel_labels import read_parcel_labels
from analysis.sprite_layout import sprite_shape, volume_to_sprite

BG_VOXEL_MM = 1.0
BG_CLIP_PERCENTILE = 99.5


def sprite_descriptor(shape, affine):
    """The parcels.json sprite descriptor of a volume of `shape` on `affine`."""
    n_rows, n_cols = sprite_shape(shape[0])
    return {
        "nb_slice": {"X": int(shape[0]), "Y": int(shape[1]), "Z": int(shape[2])},
        "n_cols": n_cols, "n_rows": n_rows,
        "affine": np.asarray(affine, dtype=float).tolist(), "layout": "brainsprite",
    }


def write_label_sprite(dseg_img, tmp_png, n_columns, table):
    """Write labels.png; return the sorted atlas labels (= brain.bin column order)."""
    _, info = save_label_sprite(dseg_img, output_sprite=str(tmp_png), relabel=True)
    labels = [int(v) for v in info["labels"]]
    if n_columns is not None and len(labels) != n_columns:
        raise ValueError(f"dseg has {len(labels)} labels, the timeseries has {n_columns} columns")
    if set(labels) != set(int(v) for v in table["atlas_label"]):
        extra = sorted(set(labels) - set(table["atlas_label"]))
        missing = sorted(set(table["atlas_label"]) - set(labels))
        raise ValueError(
            f"dseg and label table disagree: only in dseg {extra}, only in table {missing}"
        )
    decoded = unpack_labels(np.asarray(Image.open(tmp_png).convert("RGBA")))
    if set(np.unique(decoded) + 1) != set(range(len(labels) + 1)):
        raise ValueError("labels.png does not decode to exactly 0..n_parcels")
    return labels


def background_grid(dseg_img, bg_voxel_mm=BG_VOXEL_MM):
    """(affine, shape) of the `bg_voxel_mm` grid covering the dseg's field of view."""
    affine = dseg_img.affine
    scale = np.sqrt((affine[:3, :3] ** 2).sum(axis=0)) / bg_voxel_mm  # new voxels per old voxel
    shape = tuple(int(round(n * s)) for n, s in zip(dseg_img.shape[:3], scale))
    new = affine.copy()
    new[:3, :3] = affine[:3, :3] / scale
    new[:3, 3] = affine[:3, 3] + affine[:3, :3] @ (0.5 / scale - 0.5)  # keep the outer edges
    return new, shape


def background_uint8(t1_img, dseg_img, bg_voxel_mm=BG_VOXEL_MM):
    """T1 resampled onto the background grid, robustly scaled to uint8; with its affine."""
    affine, shape = background_grid(dseg_img, bg_voxel_mm)
    resampled = resample_img(t1_img, target_affine=affine, target_shape=shape,
                             interpolation="continuous", force_resample=True)
    values = np.clip(np.nan_to_num(np.asarray(resampled.dataobj, dtype=np.float64)), 0, None)
    nonzero = values[values > 0]
    top = np.percentile(nonzero, BG_CLIP_PERCENTILE) if nonzero.size else 1.0
    return np.rint(np.clip(values / top, 0, 1) * 255).astype(np.uint8), affine


def centroids_mni(dseg_img, labels):
    """Centre of mass of each label in MNI mm, rounded to 0.1 mm."""
    data = np.rint(np.asarray(dseg_img.dataobj)).astype(np.int64)
    voxels = ndimage.center_of_mass(np.ones_like(data), data, labels)
    affine = dseg_img.affine
    return [[round(float(v), 1) for v in affine[:3, :3] @ np.array(vox) + affine[:3, 3]]
            for vox in voxels]


def parcel_entries(dseg_img, labels, table):
    """parcels.json `parcels`, ordered by column index."""
    by_label = table.set_index("atlas_label")
    centroids = centroids_mni(dseg_img, labels)
    return [{"index": i, "atlas_label": label, "name": str(by_label.loc[label, "name"]),
             "network": str(by_label.loc[label, "network"]), "centroid_mni": centroids[i]}
            for i, label in enumerate(labels)]


SURFACE_FILES = ("surf_bg.png", "surf_labels.png")


def build_atlas(dseg_path, t1_path, labels_tsv, atlas_dir, n_columns=None, surface=None):
    """Write atlas_dir/{labels.png, bg.png, parcels.json} and, unless `surface` is False, the
    surface pictures (analysis/surface.py; `surface` is the bundle.surface settings dict).
    Return a summary dict."""
    atlas_dir = Path(atlas_dir)
    atlas_dir.mkdir(parents=True, exist_ok=True)
    dseg_img = nibabel.load(str(dseg_path))
    table = read_parcel_labels(labels_tsv)
    with atomic_output(atlas_dir / "labels.png") as tmp:
        labels = write_label_sprite(dseg_img, tmp, n_columns, table)
    bg, bg_affine = background_uint8(nibabel.load(str(t1_path)), dseg_img)
    with atomic_output(atlas_dir / "bg.png") as tmp:
        Image.fromarray(volume_to_sprite(bg), "L").save(tmp, format="PNG")
    sprite = sprite_descriptor(dseg_img.shape, dseg_img.affine)
    bg_sprite = sprite_descriptor(bg.shape, bg_affine)
    content = {"sprite": sprite, "bg_sprite": bg_sprite,
               "parcels": parcel_entries(dseg_img, labels, table)}
    if surface is not False:
        from analysis.surface import build_surface

        content["surface"] = build_surface(dseg_img, labels, atlas_dir, surface)
    write_json(atlas_dir / "parcels.json", content)
    return {"n_parcels": len(labels), "sprite_shape": tuple(dseg_img.shape[:3]),
            "bg_shape": tuple(bg.shape)}


def build_demo_atlas(full_atlas_dir, demo_atlas_dir, dseg, t1, bg_voxel_mm):
    """Copy `labels.png` (and the surface pictures, if any), rebuild `bg.png` at `bg_voxel_mm`,
    update `bg_sprite` in parcels.json (its `surface` block rides along).

    Without `dseg` or `t1` the whole atlas directory is copied as is.
    """
    full, demo = Path(full_atlas_dir), Path(demo_atlas_dir)
    if dseg is None or t1 is None:
        shutil.copytree(full, demo, dirs_exist_ok=True)
        return
    demo.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(full / "labels.png", demo / "labels.png")
    for name in SURFACE_FILES:
        if (full / name).is_file():
            shutil.copyfile(full / name, demo / name)
    bg, affine = background_uint8(nibabel.load(str(t1)), nibabel.load(str(dseg)), bg_voxel_mm)
    with atomic_output(demo / "bg.png") as tmp:
        Image.fromarray(volume_to_sprite(bg), "L").save(tmp, format="PNG")
    parcels = json.loads((full / "parcels.json").read_text())
    parcels["bg_sprite"] = sprite_descriptor(bg.shape, affine)
    write_json(demo / "parcels.json", parcels)
