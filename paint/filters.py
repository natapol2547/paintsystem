"""Changes to every pixel of an image. Pixels are rows of RGBA, with colors that are not multiplied by alpha."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np

ROWS = 64  # worked on at a time, so they stay in the processor's cache


def fill(pixels, color):
    return np.broadcast_to(np.asarray(color, dtype=np.float32), pixels.shape).copy()


def invert(pixels, channels):
    """Invert the channels that are True, given in the order red, green, blue, alpha."""
    changed = pixels.copy()
    for index, chosen in enumerate(channels):
        if chosen:
            changed[..., index] = 1.0 - pixels[..., index]
    return changed


def blur(pixels, radius):
    """Gaussian blur. Transparent pixels do not darken the paint next to them."""
    blurred = pixels.copy()
    blurred[..., :3] *= pixels[..., 3:]
    weights = _weights(radius)
    with ThreadPoolExecutor() as pool:
        for axis in (0, 1):
            blurred = _blur_axis(blurred, weights, axis, pool)
    alpha = blurred[..., 3:]
    np.divide(blurred[..., :3], alpha, out=blurred[..., :3], where=alpha > 1e-6)
    return blurred


def sharpen(pixels, amount, radius=1.0):
    """Push colors away from their blurred version. The alpha stays the same."""
    sharpened = pixels.copy()
    sharpened[..., :3] += (pixels - blur(pixels, radius))[..., :3] * amount
    return np.maximum(sharpened, 0.0, out=sharpened)


def _weights(radius):
    """The middle of the blur and one side of it, fading to nothing at three times the radius."""
    distance = np.arange(int(radius * 3.0) + 1, dtype=np.float32)
    weights = np.exp(-0.5 * (distance / radius) ** 2)
    return weights / (weights[0] + 2.0 * weights[1:].sum())


def _blur_axis(pixels, weights, axis, pool):
    height, width = pixels.shape[:2]
    margin = len(weights) - 1
    padding = [(0, 0), (0, 0), (0, 0)]
    padding[axis] = (margin, margin)
    padded = np.pad(pixels, padding, mode='edge')
    blurred = np.empty_like(pixels)

    def shifted(start, stop, offset):
        if axis == 0:
            return padded[start + margin + offset:stop + margin + offset]
        return padded[start:stop, margin + offset:margin + offset + width]

    def blur_rows(start):
        stop = min(start + ROWS, height)
        rows = shifted(start, stop, 0) * weights[0]
        for offset in range(1, margin + 1):
            rows += (shifted(start, stop, -offset) + shifted(start, stop, offset)) * weights[offset]
        blurred[start:stop] = rows

    list(pool.map(blur_rows, range(0, height, ROWS)))
    return blurred
