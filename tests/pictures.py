"""Pictures to test with, and a bake to compare them to."""
import bpy
import numpy as np

from paint_system.bake.render import render_channel, target
from paint_system.nodes import changes
from paint_system.stack import images

SIZE = 64
BLOCK = 4  # pixels of the same color, because a bake reads a little beside the middle of each pixel


def paint(name, seed, is_float=True, is_data=False, is_opaque=False, **settings):
    """An image of blocks with random colors and alphas. Some are black, white, gray, opaque or clear."""
    image = bpy.data.images.new(name, SIZE, SIZE, alpha=True, float_buffer=is_float, is_data=is_data)
    count = SIZE // BLOCK
    blocks = np.random.default_rng(seed).random((count, count, 4), dtype=np.float32)
    blocks[seed, :, :3], blocks[seed + 2, :, :3] = 0.0, 1.0
    blocks[seed + 4] = blocks[seed + 4, :, :1]
    blocks[:, seed, 3], blocks[:, seed + 4:seed + 8, 3] = 0.0, 1.0
    if is_opaque:
        blocks[:, :, 3] = 1.0
    if is_float:
        blocks[:, :, :3] *= blocks[:, :, 3:]
        image.alpha_mode = 'PREMUL'
    image.pixels.foreach_set(blocks.repeat(BLOCK, axis=0).repeat(BLOCK, axis=1).ravel())
    return {"image": image, "uv_map": "UVMap", **settings}


def bake(material, channel, size=(SIZE, SIZE)):
    """The pixels of a channel, as straight colors for the screen."""
    changes.flush()
    return images.read(render_channel(material, channel, size, target([material], "UVMap")))


def largest_difference(pixels, baked):
    """In steps of 255, over the middle of each block and where the bake shows something."""
    middle = np.arange(SIZE) % BLOCK % 3 > 0
    shown = (baked[..., 3] > 0.05) & middle & middle[:, None]
    assert shown.any()
    return (np.abs(np.clip(pixels, 0.0, 1.0) - baked)[shown] * 255.0).max()


def to_screen(color):
    color = np.clip(color, 0.0, None)
    return np.where(color < 0.0031308, color * 12.92, 1.055 * color ** (1 / 2.4) - 0.055)
