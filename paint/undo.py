"""Keeps undo reliable while painting, in Blender before 5.3.

Undo has two kinds of steps there: a stroke, and a change to the file. Going back over a change throws
away the strokes made just before it, unless they were saved. Before 5.1, Texture Paint does not even
record changes, so moving a layer or its opacity could not be undone in that mode.
"""
from typing import NamedTuple

import bpy
import numpy as np
from bpy.app.handlers import persistent

from ..nodes import changes
from ..nodes.tree import is_paint_system_tree

LOSES_STROKES = bpy.app.version < (5, 3, 0)
SKIPS_CHANGES = bpy.app.version < (5, 1, 0)


class _ImageState(NamedTuple):
    is_dirty: bool
    packed_size: int


_mode = None
_canvas = None  # session_uid of the image the brush is on
_pixels = {}  # what each painted image looks like now, by session_uid
_images = {}  # the state of those images before the undo
_file = None  # and the state of the file


def follow(mode, image):
    """Tell which image the brush is on, or None. It keeps a copy of the one the brush leaves."""
    global _mode, _canvas
    if not LOSES_STROKES:
        return
    uid = image.session_uid if image is not None else None
    if uid != _canvas:
        _copy_canvas()
        _canvas = uid
    if mode != _mode:
        _mode = mode
        _record_whole_file()


def _copy_canvas():
    image = next((image for image in bpy.data.images if image.session_uid == _canvas), None)
    if image is None or not image.has_data:
        return
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    if not image.is_float:
        pixels *= 255.0
        pixels += 0.5
        pixels = pixels.astype(np.uint8)
    _pixels[_canvas] = pixels


@persistent
def _before(*_args):
    global _file
    _copy_canvas()
    _file = _file_state()
    _images.clear()
    for image in bpy.data.images:
        if image.session_uid in _pixels:
            _images[image.session_uid] = _image_state(image)


@persistent
def _after(*_args):
    """Give images their strokes back after going over a change, which never has strokes of its own."""
    # From 5.1 on, images look the same after undoing their first stroke as after losing it.
    if SKIPS_CHANGES or _file != _file_state():
        for image in bpy.data.images:
            before = _images.get(image.session_uid)
            if before is not None and _has_lost_strokes(before, _image_state(image)):
                _restore(image, _pixels[image.session_uid])
    _images.clear()


def _file_state():
    steps = {tree.session_uid: tree.change_count for tree in bpy.data.node_groups if is_paint_system_tree(tree)}
    return steps, bpy.context.mode


def _has_lost_strokes(before, after):
    return before.is_dirty and not after.is_dirty or before.packed_size != after.packed_size


def _image_state(image):
    return _ImageState(image.is_dirty, image.packed_file.size if image.packed_file is not None else 0)


def _restore(image, pixels):
    if len(image.pixels) != len(pixels):
        return
    if pixels.dtype == np.uint8:
        pixels = pixels.astype(np.float32) / 255.0
    image.pixels.foreach_set(pixels)
    image.update()


def _on_tree_change(tree):
    if not changes.is_late:
        tree.change_count += 1
        _record_whole_file()


def _record_whole_file():
    """Make Texture Paint record more than strokes in the next step, as it does after a data-block was added."""
    if SKIPS_CHANGES and bpy.context.mode == 'PAINT_TEXTURE':
        bpy.data.meshes.remove(bpy.data.meshes.new("Paint System Undo"))


@persistent
def _forget(*_args):
    global _mode, _canvas
    _mode = _canvas = None
    _pixels.clear()


_handlers = (
    (bpy.app.handlers.undo_pre, _before),
    (bpy.app.handlers.redo_pre, _before),
    (bpy.app.handlers.undo_post, _after),
    (bpy.app.handlers.redo_post, _after),
    (bpy.app.handlers.load_post, _forget),
)


def register():
    if not LOSES_STROKES:
        return
    changes.subscribe(_on_tree_change)
    for handlers, function in _handlers:
        handlers.append(function)


def unregister():
    if not LOSES_STROKES:
        return
    for handlers, function in _handlers:
        handlers.remove(function)
    changes.unsubscribe(_on_tree_change)
    _forget()
