import numpy as np

from analysis.sprite_layout import sprite_shape, volume_to_sprite


def test_sprite_shape():
    assert sprite_shape(24) == (5, 5)
    assert sprite_shape(97) == (10, 10)
    assert sprite_shape(10) == (4, 3)


def test_three_voxels_land_where_brainsprite_predicts():
    nx, ny, nz = 24, 28, 24
    data = np.zeros((nx, ny, nz), dtype=np.int32)
    voxels = {(0, 0, 0): 1, (7, 3, 5): 2, (23, 27, 23): 3}
    for xyz, value in voxels.items():
        data[xyz] = value
    sprite = volume_to_sprite(data)
    assert sprite.shape == (5 * nz, 5 * ny)
    for (x, y, z), value in voxels.items():
        row, col = divmod(x, 5)
        # tile is data[x, :, ::-1].T: row index is nz - 1 - z, column index is y
        assert sprite[row * nz + (nz - 1 - z), col * ny + y] == value
    assert np.count_nonzero(sprite) == 3


def test_rgba_sprite_keeps_channels():
    data = np.zeros((4, 3, 2, 4), dtype=np.uint8)
    data[3, 2, 1] = [1, 2, 3, 4]
    sprite = volume_to_sprite(data)
    assert sprite.shape == (2 * 2, 2 * 3, 4)
    assert sprite[2 * 1 + 0, 1 * 3 + 2].tolist() == [1, 2, 3, 4]
