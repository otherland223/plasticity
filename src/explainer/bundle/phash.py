"""Perceptual hash: nearly the same number for nearly the same picture."""

import numpy as np
from PIL import Image
from scipy.fft import dctn


def phash(path):
    """64 bits, from the low frequencies of a small grey copy of the picture."""
    with Image.open(path) as im:
        grey = np.asarray(im.convert("L").resize((32, 32), Image.Resampling.LANCZOS), dtype=float)
    low = dctn(grey, norm="ortho")[:8, :8].flatten()
    return low > np.median(low[1:])


def distance(a, b):
    """Number of different bits of two pictures, 0 to 64."""
    return int(np.count_nonzero(phash(a) != phash(b)))
