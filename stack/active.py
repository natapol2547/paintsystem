"""Which channel and layer the artist is working on.

The active layer is the active node of the tree, so the panel and the node editor always agree.
"""
from bpy.props import IntProperty

from ..nodes import changes
from ..nodes.tree import PaintSystemTree
from .read import mask_of, rows


def active_channel(tree):
    """The channel shown in the panel, or None if the tree has none."""
    first = next(iter(tree.channels), None)
    return next((channel for channel in tree.channels if channel.identifier == tree.active_channel), first)


def active_layer(tree):
    """The active layer. While a mask is active, that is the layer the mask belongs to."""
    node = tree.nodes.active
    if node is None:
        return None
    layers = [row.layer for row in rows(active_channel(tree))]
    if node in layers:
        return node
    return next((layer for layer in layers if mask_of(layer) == node), None)


def select(tree, node):
    for other in tree.nodes:
        other.select = other == node
    tree.nodes.active = node
    changes.notify(tree)


def select_channel(tree, channel):
    """Show a channel in the panel, with its top layer active."""
    tree.active_channel = channel.identifier if channel is not None else ""
    top = next(iter(rows(channel)), None)
    select(tree, top.layer if top is not None else None)


def _get_index(tree):
    layer = active_layer(tree)
    return tree.nodes.find(layer.name) if layer is not None else -1


def _set_index(tree, index):
    if 0 <= index < len(tree.nodes) and tree.nodes[index] != tree.nodes.active:
        with changes.caused_by('PROPERTY'):
            select(tree, tree.nodes[index])


def register():
    # Blender's list widget needs the active row as a number: its position in tree.nodes.
    PaintSystemTree.active_layer_index = IntProperty(name="Active Layer", get=_get_index, set=_set_index)


def unregister():
    del PaintSystemTree.active_layer_index
