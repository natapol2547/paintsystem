"""Reads the layer stack from the links of a tree."""
from typing import Any, NamedTuple

from ..nodes.base import PaintSystemBaseNode
from ..nodes.common import BELOW, LAYER, MASK, RESULT, LayerNode
from ..nodes.coordinates import HasCoordinates
from ..nodes.filter_layer import PaintSystemFilterLayerNode
from ..nodes.folder import CONTENTS, PASS_THROUGH, PaintSystemFolderNode
from ..nodes.linked_layer import PaintSystemLinkedLayerNode
from ..nodes.tree import OUTPUT_IDNAME


class Row(NamedTuple):
    """One layer as the panel shows it."""
    layer: Any
    slot: Any  # the input this layer is plugged into
    folder: Any  # the folder it is in, or None
    depth: int


def linked_node(socket):
    """The node feeding an input, looking through reroutes, or None."""
    seen = set()
    while socket.is_linked:
        link = socket.links[0]
        if link.is_muted or not link.is_valid:
            return None
        node = link.from_node
        if node.bl_idname != "NodeReroute":
            return node
        if node.name in seen:
            return None
        seen.add(node.name)
        socket = node.inputs[0]
    return None


def is_paintable(node):
    """Whether a layer or mask has an image that the brush can paint on."""
    return hasattr(node, "image") and (not isinstance(node, HasCoordinates) or node.follows_uv_map())


def group_output(tree):
    """The node that all channels end in, or None if it was deleted."""
    return next((node for node in tree.nodes if node.bl_idname == OUTPUT_IDNAME), None)


def top_slot(channel):
    """The input of the Group Output that the layers of a channel are plugged into, or None if that was deleted."""
    output = group_output(channel.id_data)
    sockets = output.inputs if output is not None else ()
    return next((socket for socket in sockets if socket.identifier == channel.identifier), None)


def layers(slot):
    """The layers stacked on an input, top first."""
    return [layer for layer, _slot in _walk(slot)]


def _walk(slot):
    found = []
    while slot is not None:
        node = linked_node(slot)
        if node is None or node in found:
            return
        found.append(node)
        yield node, slot
        slot = node.inputs.get(BELOW)


def rows(channel):
    """Every layer of a channel, in the order the panel lists them: a folder, then its contents."""
    found = []
    seen = set()

    def add(slot, folder, depth):
        for layer, layer_slot in _walk(slot):
            if layer.name in seen:
                return
            seen.add(layer.name)
            found.append(Row(layer, layer_slot, folder, depth))
            if is_folder(layer):
                add(layer.inputs[CONTENTS], layer, depth + 1)

    if channel is not None:
        add(top_slot(channel), None, 0)
    return found


def visible_rows(channel):
    """The rows that are not inside a closed folder."""
    found = []
    closed = set()
    for row in rows(channel):
        if row.folder is not None and (not row.folder.expanded or row.folder.name in closed):
            closed.add(row.layer.name)
        else:
            found.append(row)
    return found


def row_of(channel, layer):
    return next((row for row in rows(channel) if row.layer == layer), None)


def is_data(channel):
    """True for channels that hold numbers instead of colors, such as Roughness."""
    return channel.name not in {"Color", "Emission"}


def mask_of(layer):
    """The mask node of a layer, or None."""
    socket = layer.inputs.get(MASK)
    return linked_node(socket) if socket is not None else None


def source_of(layer):
    """The layer that holds the paint or settings: the layer itself, or the one a linked layer shows, if any."""
    if layer.bl_idname != PaintSystemLinkedLayerNode.bl_idname:
        return layer
    source = linked_node(layer.inputs[LAYER])
    return source if source is not None and getattr(source, "can_be_linked", False) else None


def is_linked(layer):
    """Whether more than one layer in the stack shows the same paint or settings."""
    source = source_of(layer)
    output = source.outputs.get(LAYER) if source is not None else None
    return output is not None and len(output.links) + source.outputs[RESULT].is_linked > 1


def with_contents(layer):
    """A layer and, if it is a folder, everything in it."""
    found = [layer]
    if is_folder(layer):
        for inner in layers(layer.inputs[CONTENTS]):
            found += with_contents(inner)
    return found


def with_masks(layers):
    """Layers with everything in them, and their masks."""
    found = [node for layer in layers for inner in with_contents(layer) for node in (inner, mask_of(inner))]
    return [node for node in found if node is not None]


def image_nodes(layers):
    """The nodes that hold the images of layers and masks, in folders and behind linked layers too."""
    return [node for node in map(source_of, with_masks(layers)) if getattr(node, "image", None) is not None]


def blend_mode_as_one(layer):
    """The blend mode of a layer that is blended as one. A folder treated that way has no Pass Through."""
    return 'MIX' if layer.blend_mode == PASS_THROUGH else layer.blend_mode


def is_folder(node):
    return node.bl_idname == PaintSystemFolderNode.bl_idname


def is_adjustment(node):
    source = source_of(node)
    return isinstance(source, LayerNode) and source.is_adjustment()


def is_filter(node):
    return node.bl_idname == PaintSystemFilterLayerNode.bl_idname


def is_base(node):
    return node.bl_idname == PaintSystemBaseNode.bl_idname
