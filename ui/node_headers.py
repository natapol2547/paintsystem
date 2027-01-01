"""Draws the headers of the nodes in the color of their layer.

Blender has no setting for the color of a header. It gives all nodes from add-ons the same one, so this draws over it.
"""
import math
from typing import Any, NamedTuple

import bpy
import gpu
import numpy as np
from bpy.types import SpaceNodeEditor

from ..nodes.common import LayerNode, PaintSystemNode
from ..nodes.tree import is_paint_system_tree
from ..stack.read import is_linked, source_of
from .layers import type_icon
from .pen import Pen, rgb

# By the icon of the layer type, and dark enough for white text.
COLORS = {
    "type_image": 0x2C5E8F,
    "type_fill": 0x94502C,
    "type_gradient": 0x8F3D5C,
    "type_texture": 0x22714F,
    "type_node_group": 0x22714F,
    "type_adjustment": 0x5A449A,
    "type_filter": 0x1F6B85,
    "type_geometry": 0x256C74,
    "type_attribute": 0x256C74,
    "type_random_color": 0x256C74,
    "type_fake_light": 0x7A6A1E,
    "type_folder": 0x7F5E1A,
    "type_folder_open": 0x7F5E1A,
}
NEUTRAL = 0x4A4A4A  # for masks, and where the stack starts and ends
TEXT = 0xE6E6E6
SOCKET_OUTLINE = 0x808080

# Sizes in units of which a header is 20 high.
HEIGHT = 20
CORNER = 4
EDGE = 0.25  # drawn over the outline of the node, or some of Blender's color would show there
TEXT_LEFT = 26.5
TEXT_SIZE = 11
CHAIN = 15
MARGIN = 7
SOCKET = 5

_handler = None


class _Box(NamedTuple):
    """Part of the editor, in pixels."""
    left: float
    bottom: float
    right: float
    top: float

    def overlap(self, other):
        box = _Box(
            max(self.left, other.left), max(self.bottom, other.bottom),
            min(self.right, other.right), min(self.top, other.top))
        return box if box.left < box.right and box.bottom < box.top else None

    def without(self, other):
        """What is left of this box beside another one."""
        hole = self.overlap(other)
        if hole is None:
            return [self]
        pieces = (
            _Box(self.left, self.bottom, hole.left, self.top), _Box(hole.right, self.bottom, self.right, self.top),
            _Box(hole.left, self.bottom, hole.right, hole.bottom), _Box(hole.left, hole.top, hole.right, self.top))
        return [piece for piece in pieces if piece.left < piece.right and piece.bottom < piece.top]


class _Shape(NamedTuple):
    """Where a node is in the editor."""
    node: Any
    box: _Box
    header: _Box


class _View:
    """The part of the tree that the editor shows."""

    def __init__(self, context):
        system = context.preferences.system
        region = context.region
        self.editor = _Box(0, 0, region.width, region.height)
        self.ui_scale = system.ui_scale
        self.left, self.bottom = region.view2d.region_to_view(0, 0)
        right, _bottom = region.view2d.region_to_view(region.width - 1, 0)  # the right edge, not the last pixel
        self.zoom = region.width / (right - self.left)
        self.header_height = round(18 * system.ui_scale) + 2 * system.pixel_size
        self.scale = self.zoom * self.header_height / HEIGHT

    def shape(self, node):
        x, y = node.location
        frame = node.parent
        while frame is not None:
            x, y = x + frame.location.x, y + frame.location.y
            frame = frame.parent
        left, top = round(x * self.ui_scale), round(y * self.ui_scale)
        width, height = node.dimensions
        if node.hide:
            top += (height - self.header_height) / 2
        box = _Box(*self._pixel(left, top - height), *self._pixel(left + width, top))
        header = box if node.hide else box._replace(bottom=box.top - self.header_height * self.zoom)
        return _Shape(node, box, header)

    def _pixel(self, x, y):
        return (x - self.left) * self.zoom, (y - self.bottom) * self.zoom


def _draw():
    context = bpy.context
    tree = context.space_data.edit_tree
    if not is_paint_system_tree(tree):
        return
    view = _View(context)
    shapes = [view.shape(node) for node in tree.nodes if node.bl_idname not in {"NodeFrame", "NodeReroute"}]
    shapes = [shape for shape in shapes if shape.box.overlap(view.editor) is not None]
    theme = context.preferences.themes[0].node_editor
    visible = [  # all of them first, because they are found in the picture
        (shape, _visible_parts(shape, shapes, view, theme)) for shape in shapes
        if isinstance(shape.node, PaintSystemNode)]
    scissor = gpu.state.scissor_get()
    gpu.state.scissor_test_set(True)
    for shape, parts in visible:
        for part in parts:
            gpu.state.scissor_set(part.left, part.bottom, part.right - part.left, part.top - part.bottom)
            _draw_header(shape.node, shape.header, view.scale, theme.space.back)
    gpu.state.scissor_test_set(False)
    gpu.state.scissor_set(*scissor)
    gpu.state.blend_set('NONE')


def _visible_parts(shape, shapes, view, theme):
    """The parts of a header that no other node covers."""
    parts = [_around(shape.header, 1 + view.scale * SOCKET * shape.node.hide)]
    for other in shapes:
        if other is not shape and shape.header.overlap(other.box) and _is_behind(shape, other, view.editor, theme):
            parts = [piece for part in parts for piece in part.without(_around(other.box))]
    return parts


def _around(box, margin=1):
    """Whole pixels around a box and the outline of its node."""
    return _Box(
        math.floor(box.left - margin), math.floor(box.bottom), math.ceil(box.right + margin), math.ceil(box.top + 1))


def _is_behind(shape, other, editor, theme):
    """Whether Blender drew another node over this one.

    Add-ons can't read the order of the nodes, so this looks at the picture, where only headers have their color.
    """
    def visible_overlap(box, other_box):
        shared = box.overlap(other_box)
        return shared and shared.overlap(editor)

    for upper, lower in ((shape, other), (other, shape)):
        shared = visible_overlap(upper.header, lower.box)
        for part in shared.without(lower.header) if shared else ():
            if min(part.right - part.left, part.top - part.bottom) > 4:
                is_covered = np.median(_header_color(part, theme)) < 0.05
                return is_covered == (upper is shape)
    shared = visible_overlap(shape.header, other.header)
    if shared is None or shape.box.left == other.box.left:
        return other.node.select and not shape.node.select
    # Side by side. The right one shows its outline if it is in front.
    edge = _header_color(shared._replace(left=shared.left - 2, right=shared.left + 1), theme)
    full = np.median(_header_color(shared, theme))
    has_outline = (full - np.percentile(edge, 75, axis=0)).sum() > 0.15 * full  # it can be thin and pale
    return has_outline == (other.box.left > shape.box.left)


def _header_color(box, theme):
    """How much of Blender's header color is in the pixels of a box, 0 for gray ones."""
    left, bottom = max(0, math.floor(box.left)), max(0, math.floor(box.bottom))
    width, height = max(1, math.ceil(box.right) - left), max(1, math.ceil(box.top) - bottom)
    framebuffer = gpu.state.active_framebuffer_get()
    pixels = np.array(framebuffer.read_color(left, bottom, width, height, 4, 0, 'FLOAT').to_list())[..., :3]
    color = np.array(theme.input_node[:3])
    color -= color.mean()
    return (pixels - pixels.mean(axis=-1, keepdims=True)) @ color / max(color @ color, 1e-6)


def _draw_header(node, header, scale, back):
    pen = Pen(header.left, header.top, scale)
    width, height = (header.right - header.left) / scale, (header.top - header.bottom) / scale
    middle = height / 2
    color, text_color = rgb(_color(node)), rgb(TEXT)
    if node.mute:
        color, text_color = _mix(color, back, 0.6), _mix(text_color, back, 0.5)
    if node.hide:
        corner = CORNER if bpy.app.version >= (5, 0) else middle
        pen.box((-EDGE, -EDGE, width + EDGE, height + EDGE), color, radius=corner, is_exact=True)
        for x, y, socket_color in _sockets(node, width, height):
            pen.box((x - SOCKET, y - SOCKET, x + SOCKET, y + SOCKET), socket_color, radius=SOCKET,
                    outline=SOCKET_OUTLINE, is_exact=True)
        pen.line(((15.8, middle - 4.2), (20, middle), (15.8, middle + 4.2)), text_color)
    else:
        # Higher than the header, because only the upper corners are round.
        pen.box((-EDGE, -EDGE, width + EDGE, height + 2 * CORNER), color, radius=CORNER, is_exact=True)
        pen.line(((11.8, middle - 2.1), (16, middle + 2.1), (20.2, middle - 2.1)), text_color)
    right = width - MARGIN
    if isinstance(node, LayerNode) and is_linked(node):
        _draw_chain(pen, right, middle, text_color)
        right -= CHAIN + 4
    pen.text(_name(node), TEXT_LEFT, middle, text_color, TEXT_SIZE, width=right - TEXT_LEFT, has_shadow=True)


def _draw_chain(pen, right, middle, color):
    for left in (right - CHAIN, right - CHAIN * 0.6):
        pen.box((left, middle - 3, left + CHAIN * 0.6, middle + 3), color, radius=3, alpha=0.0, outline=color,
                is_exact=True)


def _sockets(node, width, height):
    """The place and color of the sockets on a collapsed node."""
    for sockets, side in ((node.inputs, 0), (node.outputs, 1)):
        sockets = [socket for socket in sockets if socket.enabled and not socket.hide]
        for i, socket in enumerate(sockets):
            if bpy.app.version >= (5, 0):
                x, y = 0, height / 2 + (i - (len(sockets) - 1) / 2) * HEIGHT / 2
            else:
                angle = math.pi * (i + 1) / (len(sockets) + 1)
                x, y = (1 - math.sin(angle)) * height / 2, (1 - math.cos(angle)) * height / 2
            yield (width - x if side else x), y, socket.draw_color_simple()[:3]


def _name(node):
    return node.label or (node.draw_label() if hasattr(node, "draw_label") else node.bl_label)


def _color(node):
    layer = source_of(node) if isinstance(node, LayerNode) else None
    return COLORS.get(type_icon(layer), NEUTRAL) if layer is not None else NEUTRAL


def _mix(color, other, amount):
    return tuple(a + (b - a) * amount for a, b in zip(color, other))


def register():
    global _handler
    _handler = SpaceNodeEditor.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL')


def unregister():
    SpaceNodeEditor.draw_handler_remove(_handler, 'WINDOW')
