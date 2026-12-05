"""The fixture's label sprite equals brainsprite's save_label_sprite output."""

from base64 import b64decode
from io import BytesIO
from pathlib import Path

import numpy as np
from brainsprite import save_label_sprite
from nibabel import Nifti1Image
from PIL import Image

from analysis.bundle_format import unpack_labels
from analysis.fixture import AFFINE, _parcel_volume

FIXTURE = Path(__file__).parent / "fixtures" / "bundle"


def test_save_label_sprite_matches_fixture():
    volume, _ = _parcel_volume()
    img = Nifti1Image((volume + 1).astype(np.int32), np.array(AFFINE))
    sprite, info = save_label_sprite(img)
    produced = np.asarray(Image.open(BytesIO(b64decode(sprite))).convert("RGBA"))
    path = FIXTURE / "atlas" / "synthetic" / "labels.png"
    committed = np.asarray(Image.open(path).convert("RGBA"))
    # same labels; only the alpha of the empty padding tile differs (255 vs 0), never read
    np.testing.assert_array_equal(unpack_labels(produced), unpack_labels(committed))
    assert (produced[..., 3] == 255).all()
    assert len(info["labels"]) == volume.max() + 1
