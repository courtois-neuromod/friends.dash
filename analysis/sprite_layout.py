"""Sprite layout identical to brainsprite's `_data_to_sprite` (sagittal slices, row by row).

Dependency-free copy kept for the validator and the fixture (no nilearn import); a test
cross-checks it against brainsprite's `save_label_sprite`. Slice x is the tile `data[x, :, ::-1].T`
(ny wide, nz high); tiles run left to right, top to bottom; the last row is padded with zeros.
"""

import numpy as np


def sprite_shape(nx):
    """(n_rows, n_cols) of the tile grid for nx sagittal slices."""
    n_rows = int(np.ceil(np.sqrt(nx)))
    n_cols = int(np.ceil(nx / float(n_rows)))
    return n_rows, n_cols


def volume_to_sprite(data):
    """3D (nx, ny, nz) or 4D (nx, ny, nz, C) integer array -> 2D (or 3D with C) sprite."""
    nx, ny, nz = data.shape[:3]
    n_rows, n_cols = sprite_shape(nx)
    sprite = np.zeros((n_rows * nz, n_cols * ny) + data.shape[3:], dtype=data.dtype)
    for x in range(nx):
        row, col = divmod(x, n_cols)
        sprite[row * nz:(row + 1) * nz, col * ny:(col + 1) * ny] = np.swapaxes(
            data[x, :, ::-1], 0, 1
        )
    return sprite
