"""Adds, moves and removes layers by rewiring links. The compiler and the panel follow from there."""
from ..nodes import changes
from ..nodes.base import PaintSystemBaseNode
from ..nodes.channel_output import PaintSystemChannelOutputNode
from ..nodes.common import BELOW, MASK, RESULT
from ..nodes.folder import CONTENTS, PaintSystemFolderNode
from . import guides, images
from .active import active_channel, active_layer, select, select_channel
from .arrange import arrange
from .read import channel_outputs, is_base, is_folder, layers, linked_node, mask_of, row_of, rows, with_contents


def add_channel(tree, name):
    """Add a channel with only a Base layer, and make it the active one."""
    with changes.grouped():
        channel = tree.nodes.new(PaintSystemChannelOutputNode.bl_idname)
        channel.channel_name = name
        base = tree.nodes.new(PaintSystemBaseNode.bl_idname)
        base.label = "Base"
        tree.links.new(base.outputs[RESULT], channel.inputs[RESULT])
        arrange(tree)
        select_channel(tree, channel)
    return channel


def remove_channel(tree, channel):
    """Remove a channel and all its layers."""
    with changes.grouped():
        _delete(tree, [row.layer for row in rows(channel)])
        tree.nodes.remove(channel)
        arrange(tree)
        select_channel(tree, next(iter(channel_outputs(tree)), None))


def add_layer(tree, idname, name, **settings):
    """Add a layer above the active one, or at the top of the active folder if it is open."""
    with changes.grouped():
        slot = _slot_for_new(tree)
        layer = _new_node(tree, idname, name, settings)
        _insert(tree, layer, slot)
        arrange(tree)
        select(tree, layer)
    return layer


def replace_layers(tree, replaced, idname, name, **settings):
    """Put one new layer in the place of adjacent layers, given top first."""
    with changes.grouped():
        layer = _new_node(tree, idname, name, settings)
        _insert(tree, layer, row_of(active_channel(tree), replaced[0]).slot)
        for old in replaced:
            _take_out(tree, old)
            _delete(tree, with_contents(old))
        arrange(tree)
        select(tree, layer)
    return layer


def remove_layer(tree, layer):
    """Remove a layer, with everything inside it if it is a folder, and masks nothing else uses."""
    channel = active_channel(tree)
    order = [row.layer for row in rows(channel) if row.depth <= row_of(channel, layer).depth]
    position = order.index(layer)
    neighbor = order[position + 1] if position + 1 < len(order) else order[position - 1] if position else None
    with changes.grouped():
        _take_out(tree, layer)
        _delete(tree, with_contents(layer))
        arrange(tree)
        select(tree, neighbor)


def duplicate_layer(tree, layer):
    """Put a copy of a layer above it. Its image or node group is copied too, so the two can differ."""
    with changes.grouped():
        slot = row_of(active_channel(tree), layer).slot
        copy = _copy(tree, layer)
        copy.label = f"{layer.label} Copy"
        _insert(tree, copy, slot)
        arrange(tree)
        select(tree, copy)
    return copy


def paste_layers(tree, copied):
    """Put copies of layers, given top first, where a new layer would go. They can come from another tree."""
    with changes.grouped():
        slot = _slot_for_new(tree, copied)
        copies = [_copy(tree, layer) for layer in copied]
        for copy in reversed(copies):
            _insert(tree, copy, slot)
        arrange(tree)
        select(tree, copies[0])
    return copies


def group_layer(tree, layer, name="Folder"):
    """Put a layer in a new folder at the same place."""
    with changes.grouped():
        slot = row_of(active_channel(tree), layer).slot
        folder = tree.nodes.new(PaintSystemFolderNode.bl_idname)
        folder.label = name
        _take_out(tree, layer)
        _insert(tree, folder, slot)
        _insert(tree, layer, folder.inputs[CONTENTS])
        arrange(tree)
        select(tree, folder)
    return folder


def ungroup(tree, folder):
    """Replace a folder with the layers in it."""
    with changes.grouped():
        slot = row_of(active_channel(tree), folder).slot
        contents = layers(folder.inputs[CONTENTS])
        _take_out(tree, folder)
        for layer in reversed(contents):
            _take_out(tree, layer)
            _insert(tree, layer, slot)
        tree.nodes.remove(folder)
        arrange(tree)
        select(tree, contents[0] if contents else None)


def move_target(tree, layer, direction):
    """The input a layer would move to, or None if it cannot go further.

    A layer moves one visible row at a time, so it enters open folders and leaves them at the edge.
    """
    row = row_of(active_channel(tree), layer)
    if row is None or is_base(layer):
        return None
    if direction == 'UP':
        above = row.slot.node
        if row.slot.name == CONTENTS:
            return row_of(active_channel(tree), above).slot
        if row.slot.name != BELOW:
            return None
        if is_folder(above) and above.expanded:
            return _bottom_slot(above)
        return row_of(active_channel(tree), above).slot
    below = linked_node(layer.inputs[BELOW])
    if below is None or is_base(below):
        return row.folder.inputs[BELOW] if row.folder is not None else None
    if is_folder(below) and below.expanded:
        return below.inputs[CONTENTS]
    return below.inputs[BELOW]


def move_layer(tree, layer, direction):
    slot = move_target(tree, layer, direction)
    if slot is None:
        return
    with changes.grouped():
        _take_out(tree, layer)
        _insert(tree, layer, slot)
        arrange(tree)


def add_mask(tree, layer, idname, name, **settings):
    with changes.grouped():
        mask = _new_node(tree, idname, name, settings)
        tree.links.new(mask.outputs[MASK], layer.inputs[MASK])
        arrange(tree)
        select(tree, mask)
    return mask


def remove_mask(tree, layer):
    mask = mask_of(layer)
    with changes.grouped():
        for link in list(layer.inputs[MASK].links):
            tree.links.remove(link)
        if mask is not None and not mask.outputs[MASK].is_linked:
            tree.nodes.remove(mask)
        select(tree, layer)


def _slot_for_new(tree, copied=()):
    """The input for a new layer. A folder is not pasted into itself."""
    channel = active_channel(tree)
    active = active_layer(tree)
    if active is None:
        return channel.inputs[RESULT]
    if is_folder(active) and active.expanded and active not in copied:
        return active.inputs[CONTENTS]
    return row_of(channel, active).slot


def _new_node(tree, idname, name, settings):
    node = tree.nodes.new(idname)
    node.label = name
    for key, value in settings.items():
        setattr(node, key, value)
    return node


def _insert(tree, layer, slot):
    """Plug a layer into an input, on top of whatever was there."""
    if slot.is_linked:
        tree.links.new(slot.links[0].from_socket, layer.inputs[BELOW])
    tree.links.new(layer.outputs[RESULT], slot)


def _take_out(tree, layer):
    """Unplug a layer and close the gap it leaves."""
    below = layer.inputs[BELOW]
    source = below.links[0].from_socket if below.is_linked else None
    for link in list(layer.outputs[RESULT].links):
        slot = link.to_socket
        tree.links.remove(link)
        if source is not None:
            tree.links.new(source, slot)
    for link in list(below.links):
        tree.links.remove(link)


def _delete(tree, layers_to_delete):
    """Delete layer nodes, with the masks and gradient guides that nothing else uses."""
    for layer in layers_to_delete:
        mask = mask_of(layer)
        guide = getattr(layer, "object", None)
        tree.nodes.remove(layer)
        guides.remove_unused(guide)
        if mask is not None and not mask.outputs[MASK].is_linked:
            tree.nodes.remove(mask)


def _bottom_slot(folder):
    """The input under the lowest layer in a folder."""
    contents = layers(folder.inputs[CONTENTS])
    return contents[-1].inputs[BELOW] if contents else folder.inputs[CONTENTS]


def _copy(tree, node):
    copy = tree.nodes.new(node.bl_idname)
    copy.label = node.label
    copy.mute = node.mute
    for prop in node.bl_rna.properties:
        if not prop.is_runtime or prop.is_readonly:
            continue
        value = getattr(node, prop.identifier)
        if prop.identifier == "image" and value is not None:
            value = images.duplicate(value)
        elif prop.identifier == "node_group" and value is not None:
            value = value.copy()
        setattr(copy, prop.identifier, value)
    mask = mask_of(node)
    if mask is not None:
        tree.links.new(_copy(tree, mask).outputs[MASK], copy.inputs[MASK])
    if is_folder(node):
        for inner in reversed(layers(node.inputs[CONTENTS])):
            _insert(tree, _copy(tree, inner), copy.inputs[CONTENTS])
    return copy
