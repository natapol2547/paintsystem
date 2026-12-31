"""Keeps undo reliable while painting, in Blender before 5.3.

Undo has two kinds of steps there: a stroke, and a change to the file. Going back over a change throws
away the strokes made just before it, unless they were saved. Before 5.1, Texture Paint does not even
record changes, so moving a layer or its opacity could not be undone in that mode. Operators still get
a step there, but properties changed in the interface get none.
"""
from typing import NamedTuple

import bpy
import numpy as np
from bpy.app.handlers import persistent

from ..material import find
from ..nodes import LAYER_NODES, changes
from ..nodes.base import PaintSystemBaseNode
from ..nodes.tree import is_paint_system_tree

LOSES_STROKES = bpy.app.version < (5, 3, 0)
SKIPS_CHANGES = bpy.app.version < (5, 1, 0)
SETTLED = 0.2  # seconds without another change, so that dragging a slider makes one step


class _ImageState(NamedTuple):
    is_dirty: bool
    packed_size: int


_mode = None
_canvas = None  # session_uid of the image the brush is on
_pixels = {}  # what each painted image looks like now, by session_uid
_images = {}  # the state of those images before the undo
_file = None  # and the state of the file
_node_properties = object()  # owns the subscriptions to the eye and the name of a layer
_names_and_eyes = {}  # of the layers of each tree, as last recorded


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
        record_next_step()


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
    if _stop_waiting():
        _record_property()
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
    for tree in filter(is_paint_system_tree, bpy.data.node_groups):
        _names_and_eyes[tree.session_uid] = _get_names_and_eyes(tree)


def _file_state():
    """Everything that is likely to change while painting, to tell a step over a change from one over a stroke."""
    trees = [
        (tree.session_uid, tree.change_count, _get_names_and_eyes(tree))
        for tree in filter(is_paint_system_tree, bpy.data.node_groups)]
    images = sum(image.type in {'IMAGE', 'UV_TEST'} and image.library is None for image in bpy.data.images)
    return bpy.context.mode, trees, images, _shader_values()


def _get_names_and_eyes(tree):
    return [(node.label, node.mute) for node in tree.nodes]


def _shader_values():
    """The active material, and what is typed into its nodes."""
    obj = bpy.context.view_layer.objects.active
    material = obj.active_material if obj is not None else None
    if material is None or material.node_tree is None:
        return []
    values = [getattr(socket, "default_value", None) for node in material.node_tree.nodes for socket in node.inputs]
    values = [tuple(value) if isinstance(value, bpy.types.bpy_prop_array) else value for value in values]
    return [material.name, *values]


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
    if changes.cause == 'LATE':
        return
    tree.change_count += 1
    _names_and_eyes[tree.session_uid] = _get_names_and_eyes(tree)
    record_next_step()
    _stop_waiting()
    if changes.cause == 'PROPERTY' and _skips_changes():
        bpy.app.timers.register(_record_property, first_interval=SETTLED)


def _on_node_property():
    """The eye and the name of a layer are Blender's own properties, so they do not come with an update.

    Blender also calls this after an operator has set them, which is not a new change.
    """
    obj = bpy.context.view_layer.objects.active
    tree = find.paint_system_tree(obj.active_material) if obj is not None else None
    if tree is not None and _names_and_eyes.get(tree.session_uid) != _get_names_and_eyes(tree):
        with changes.caused_by('PROPERTY'):
            _on_tree_change(tree)


def _skips_changes():
    return SKIPS_CHANGES and bpy.context.mode == 'PAINT_TEXTURE'


def record_next_step():
    """Make Texture Paint record more than strokes in the next step, as it does after a data-block was added.

    This happens by itself for changes to layers. Operators that change something else call it.
    """
    if _skips_changes():
        bpy.data.meshes.remove(bpy.data.meshes.new("Paint System Undo"))


def _record_property():
    """Add the undo step for a property. If a stroke has begun, its own step records the property too."""
    windows = bpy.context.window_manager.windows
    if any(operator.bl_idname == 'PAINT_OT_image_paint' for window in windows for operator in window.modal_operators):
        return
    with bpy.context.temp_override(window=windows[0]):
        bpy.ops.ed.undo_push(message="Change Layer")


def _stop_waiting():
    """Forget the step that a property is waiting for. Returns whether there was one."""
    is_waiting = bpy.app.timers.is_registered(_record_property)
    if is_waiting:
        bpy.app.timers.unregister(_record_property)
    return is_waiting


@persistent
def _forget(*_args):
    global _mode, _canvas
    _mode = _canvas = None
    _pixels.clear()
    _names_and_eyes.clear()
    _stop_waiting()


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
    if SKIPS_CHANGES:
        for cls in (*LAYER_NODES, PaintSystemBaseNode):  # only this exact type, so bpy.types.Node does nothing
            for name in ("mute", "label"):
                bpy.msgbus.subscribe_rna(
                    key=(cls, name), owner=_node_properties, args=(), notify=_on_node_property,
                    options={'PERSISTENT'})
    for handlers, function in _handlers:
        handlers.append(function)


def unregister():
    if not LOSES_STROKES:
        return
    for handlers, function in _handlers:
        handlers.remove(function)
    bpy.msgbus.clear_by_owner(_node_properties)
    changes.unsubscribe(_on_tree_change)
    _forget()
