"""Surface view of an atlas: a rendered fsaverage montage stored as a one-slice sprite.

Ported from brainsprite's `examples/plot_surf_parcels.py`. nilearn renders the montage (lateral
and medial views of both hemispheres, inflated) twice with the same camera: once shaded, once with
each face coloured by its parcel value (R = v & 255, G = v >> 8, no shading, no antialiasing).
The four views are cropped, tiled 2 x 2 under an empty band (where the viewer draws its colorbar)
and saved as `surf_bg.png` (greyscale) and `surf_labels.png` (labels). A picture of H rows and W
columns is a volume with one sagittal slice, nb_slice {X: 1, Y: W, Z: H}: voxel (0, y, z) is the
pixel in column y and row H - 1 - z, so the PNG is the picture itself.

The dseg is in MNI space, so it is projected on fsaverage as is (the same approximation the
example makes). Parcels away from the cortex have no face: their `centers` entry is null.
"""

import numpy as np
from nibabel import Nifti1Image
from PIL import Image
from scipy import ndimage

from analysis.bundle_format import unpack_labels
from analysis.bundle_paths import atomic_output

VIEWS = ("lateral", "medial")
HEMIS = ("left", "right")
MARGIN_PX = 8
FIG_INCHES = (8, 6)


def stored_values(dseg_img, labels):
    """dseg -> int32 volume of stored values (column index + 1; 0 outside the listed labels)."""
    data = np.rint(np.asarray(dseg_img.dataobj)).astype(np.int64)
    lut = np.zeros(max(int(data.max()), max(labels)) + 1, dtype=np.int32)
    lut[np.asarray(labels, dtype=np.int64)] = np.arange(1, len(labels) + 1, dtype=np.int32)
    return lut[np.clip(data, 0, None)]


def face_majority(vertex_values, faces):
    """Per-face majority value of its three vertices (the first one if all differ)."""
    tri = np.asarray(vertex_values)[np.asarray(faces)]
    return np.where(tri[:, 1] == tri[:, 2], tri[:, 1], tri[:, 0])


def project_labels(dseg_img, labels, mesh="fsaverage5"):
    """{hemi: per-face stored value} of the dseg projected on the pial `mesh`."""
    from nilearn.datasets import load_fsaverage
    from nilearn.surface import SurfaceImage

    volume = Nifti1Image(stored_values(dseg_img, labels), dseg_img.affine)
    fsaverage = load_fsaverage(mesh)
    surf = SurfaceImage.from_volume(fsaverage["pial"], volume,
                                    interpolation="nearest_most_frequent")
    out = {}
    for hemi in HEMIS:
        vertex = np.rint(np.asarray(surf.data.parts[hemi])).astype(np.int64).ravel()
        out[hemi] = face_majority(vertex, fsaverage["pial"].parts[hemi].faces)
    return out


def _grab(fig):
    fig.canvas.draw()
    return np.asarray(fig.canvas.buffer_rgba()).copy()


def render_montage(face_values, mesh="fsaverage5", dpi=100):
    """(shaded RGBA, label-encoded RGBA) of the 2 x 2 montage, pixel-aligned."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from nilearn.plotting import plot_img_on_surf

    fig, axes = plot_img_on_surf(
        Nifti1Image(np.zeros((4, 4, 4), dtype=np.float32), np.eye(4)),
        surf_mesh=mesh, views=list(VIEWS), hemispheres=list(HEMIS), inflate=True,
        colorbar=False, threshold=1)
    try:
        fig.set_size_inches(*FIG_INCHES)
        fig.set_dpi(dpi)
        fig.patch.set_facecolor("black")
        for ax in axes:
            ax.set_facecolor("black")
        shaded = _grab(fig)
        # panels in the order lateral-left, lateral-right, medial-left, medial-right; each
        # collection holds the hemisphere's faces in mesh order
        for ax, hemi in zip(axes, [h for _ in VIEWS for h in HEMIS], strict=True):
            coll = ax.collections[0]
            values = np.asarray(face_values[hemi], dtype=np.int64)
            if len(coll.get_facecolors()) != len(values):
                raise ValueError(f"{hemi}: {len(values)} face values for "
                                 f"{len(coll.get_facecolors())} faces")
            rgb = np.stack([values & 255, values >> 8, np.zeros_like(values),
                            np.full_like(values, 255)], axis=1) / 255.0
            coll.set_facecolors(rgb)
            coll.set_edgecolors(rgb)
            coll.set_antialiased(False)
            if hasattr(coll, "set_shade"):
                coll.set_shade(False)
        encoded = _grab(fig)
    finally:
        plt.close(fig)
    return shaded, encoded


def montage_boxes(gray):
    """Bounding box (row slice, col slice) of the non-black pixels of each quadrant."""
    half_r, half_c = gray.shape[0] // 2, gray.shape[1] // 2
    boxes = []
    for r in (0, half_r):
        for c in (0, half_c):
            rows, cols = np.nonzero(gray[r:r + half_r, c:c + half_c] > 0)
            if not rows.size:
                raise ValueError("an empty quadrant in the surface montage")
            boxes.append((slice(r + rows.min(), r + rows.max() + 1),
                          slice(c + cols.min(), c + cols.max() + 1)))
    return boxes


def tile(image, boxes, top, margin=MARGIN_PX):
    """The cropped views of `image` in a tight 2 x 2 grid under an empty band of `top` rows."""
    cell_h = max(b[0].stop - b[0].start for b in boxes) + 2 * margin
    cell_w = max(b[1].stop - b[1].start for b in boxes) + 2 * margin
    out = np.zeros((top + 2 * cell_h, 2 * cell_w) + image.shape[2:], dtype=image.dtype)
    for k, (rows, cols) in enumerate(boxes):
        piece = image[rows, cols]
        r0 = top + (k // 2) * cell_h + (cell_h - piece.shape[0]) // 2
        c0 = (k % 2) * cell_w + (cell_w - piece.shape[1]) // 2
        out[r0:r0 + piece.shape[0], c0:c0 + piece.shape[1]] = piece
    return out


def decode(encoded):
    """Label-encoded RGBA -> stored values (0 = background); B != 0 means not a label pixel."""
    values = encoded[..., 0].astype(np.int64) + (encoded[..., 1].astype(np.int64) << 8)
    values[encoded[..., 2] != 0] = 0
    return values


def parcel_centers(decoded, n_parcels):
    """[y, z] voxel of each parcel on the picture (None when absent).

    The pixel of the parcel's largest blob nearest that blob's centre of mass; y is the column,
    z = H - 1 - row.
    """
    height = decoded.shape[0]
    centers = [None] * n_parcels
    for value, box in enumerate(ndimage.find_objects(decoded, max_label=n_parcels), start=1):
        if box is None:
            continue
        blobs, _ = ndimage.label(decoded[box] == value)
        sizes = np.bincount(blobs.ravel())[1:]
        rows, cols = np.nonzero(blobs == 1 + int(np.argmax(sizes)))
        r0, c0 = rows.mean(), cols.mean()
        k = int(np.argmin((rows - r0) ** 2 + (cols - c0) ** 2))
        row, col = rows[k] + box[0].start, cols[k] + box[1].start
        centers[value - 1] = [int(col), int(height - 1 - row)]
    return centers


def picture_volume(picture, dtype):
    """A (H, W) picture as a one-slice volume (1, W, H): voxel (0, y, z) = picture[H-1-z, y]."""
    vol = np.zeros((1, picture.shape[1], picture.shape[0]), dtype=dtype)
    vol[0] = picture[::-1].T
    return Nifti1Image(vol, np.eye(4))


def surface_sprite(height, width):
    """The parcels.json sprite descriptor of a one-slice picture."""
    return {"nb_slice": {"X": 1, "Y": int(width), "Z": int(height)}, "n_cols": 1, "n_rows": 1,
            "affine": np.eye(4).tolist(), "layout": "brainsprite"}


def montage(dseg_img, labels, mesh="fsaverage5", dpi=100, top_band_px=40):
    """(greyscale uint8 picture, stored-value picture) of the tiled montage."""
    shaded, encoded = render_montage(project_labels(dseg_img, labels, mesh), mesh, dpi)
    gray = shaded[..., :3].astype(np.float64).mean(axis=2)
    boxes = montage_boxes(gray)
    gray = np.rint(tile(gray, boxes, top_band_px)).astype(np.uint8)
    decoded = tile(decode(encoded), boxes, top_band_px)
    return gray, decoded


def write_surface(gray, decoded, n_parcels, atlas_dir, mesh="fsaverage5"):
    """Write surf_bg.png and surf_labels.png; return the parcels.json `surface` block."""
    from brainsprite import save_label_sprite

    if decoded.min() < 0 or decoded.max() > n_parcels:
        raise ValueError(f"surface labels hold values outside 0..{n_parcels} "
                         f"({decoded.min()}..{decoded.max()})")
    height, width = decoded.shape
    with atomic_output(atlas_dir / "surf_bg.png") as tmp:
        Image.fromarray(gray, "L").save(tmp, format="PNG")
    with atomic_output(atlas_dir / "surf_labels.png") as tmp:
        save_label_sprite(picture_volume(decoded, np.int32), output_sprite=str(tmp),
                          relabel=False)
    stored = unpack_labels(np.asarray(Image.open(atlas_dir / "surf_labels.png").convert("RGBA")))
    if not np.array_equal(stored + 1, decoded):
        raise ValueError("surf_labels.png does not reproduce the decoded montage")
    return {"sprite": surface_sprite(height, width), "mesh": mesh,
            "views": [f"{view}_{hemi}" for view in VIEWS for hemi in HEMIS],
            "centers": parcel_centers(decoded, n_parcels)}


def build_surface(dseg_img, labels, atlas_dir, cfg=None):
    """Render and write the surface pictures of an atlas; return its `surface` block."""
    cfg = dict(cfg or {})
    mesh = cfg.get("mesh", "fsaverage5")
    gray, decoded = montage(dseg_img, labels, mesh, int(cfg.get("dpi", 100)),
                            int(cfg.get("top_band_px", 40)))
    return write_surface(gray, decoded, len(labels), atlas_dir, mesh)
