"""Adds, moves and removes layers by rewiring links. The compiler and the panel follow from there."""
import bpy

from ..nodes import changes
from ..nodes.base import PaintSystemBaseNode
from ..nodes.channel import new_channel
from ..nodes.common import BELOW, LAYER, MASK, RESULT
from ..nodes.folder import CONTENTS, PaintSystemFolderNode
from ..nodes.linked_layer import PaintSystemLinkedLayerNode
from ..nodes.sockets import PaintSystemLayerSocket
from ..nodes.tree import OUTPUT_IDNAME
from . import guides, images
from .active import active_channel, active_layer, select, select_channel
from .arrange import arrange
from .read import (
    group_output, is_base, is_folder, is_linked, layers, linked_node, mask_of, row_of, rows, source_of, top_slot,
    with_contents)


def add_channel(tree, name, **settings):
    """Add a channel with only a Base layer, and make it the active one. Only Color has an alpha to begin with."""
    with changes.grouped():
        _ensure_output(tree)
        channel = new_channel(tree, name, **settings)
        channel.use_alpha = channel.paints == "Color"
        base = tree.nodes.new(PaintSystemBaseNode.bl_idname)
        base.label = "Base"
        tree.links.new(base.outputs[RESULT], top_slot(channel))
        arrange(tree)
        select_channel(tree, channel)
    return channel


def remove_channel(tree, channel):
    """Remove a channel and all its layers."""
    with changes.grouped():
        _delete(tree, [row.layer for row in rows(channel)])
        tree.channels.remove(tree.channels.find(channel.name))
        tree.match_output()
        arrange(tree)
        select_channel(tree, next(iter(tree.channels), None))


def move_channel(tree, channel, step):
    """Move a channel up (-1) or down (1) in the list, if it can go further."""
    index = tree.channels.find(channel.name)
    if not 0 <= index + step < len(tree.channels):
        return
    with changes.grouped():
        tree.channels.move(index, index + step)
        tree.match_output()
        arrange(tree)
        changes.notify(tree)


def add_layer(tree, idname, name, **settings):
    """Add a layer above the active one, or at the top of the active folder if it is open."""
    with changes.grouped():
        slot = _slot_for_new(tree)
        layer = new_node(tree, idname, name, settings)
        insert(tree, layer, slot)
        arrange(tree)
        select(tree, layer)
    return layer


def replace_layers(tree, replaced, idname, name, **settings):
    """Put one new layer in the place of adjacent layers, given top first."""
    with changes.grouped():
        layer = new_node(tree, idname, name, settings)
        insert(tree, layer, row_of(active_channel(tree), replaced[0]).slot)
        for old in replaced:
            _take_out(tree, old)
            _delete(tree, with_contents(old))
        arrange(tree)
        select(tree, layer)
    return layer


def convert_layer(tree, layer, idname, **settings):
    """Give a layer another type. It keeps its name, place and mask."""
    with changes.grouped():
        converted = new_node(tree, idname, layer.label, settings)
        _move_mask(tree, layer, converted)
        _swap(tree, layer, converted)
        _delete(tree, with_contents(layer))
        arrange(tree)
        select(tree, converted)
    return converted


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
        copy = copy_layer(tree, layer)
        copy.label = f"{layer.label} Copy"
        insert(tree, copy, slot)
        arrange(tree)
        select(tree, copy)
    return copy


def paste_layers(tree, copied, linked=False):
    """Put copies of layers, given top first, where a new layer would go.

    Layers can come from another tree, except linked ones.
    """
    with changes.grouped():
        copies = [copy_layer(tree, layer, linked) for layer in copied]
        slot = _slot_for_new(tree, copied)
        for copy in reversed(copies):
            insert(tree, copy, slot)
        arrange(tree)
        select(tree, copies[0])
    return copies


def unlink_layer(tree, layer):
    """Give a layer its own copy of what it shares with others."""
    with changes.grouped():
        copy = copy_layer(tree, layer)
        _swap(tree, layer, copy)
        _delete(tree, [layer])
        arrange(tree)
        select(tree, copy)
    return copy


def group_layer(tree, layer, name="Folder"):
    """Put a layer in a new folder at the same place."""
    with changes.grouped():
        slot = row_of(active_channel(tree), layer).slot
        folder = tree.nodes.new(PaintSystemFolderNode.bl_idname)
        folder.label = name
        _take_out(tree, layer)
        insert(tree, folder, slot)
        insert(tree, layer, folder.inputs[CONTENTS])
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
            insert(tree, layer, slot)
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
    if move_target(tree, layer, direction) is None:
        return
    with changes.grouped():
        if is_linked(layer):
            name = layer.name
            _source_beside_stack(tree, layer)
            layer = tree.nodes[name]
        slot = move_target(tree, layer, direction)
        _take_out(tree, layer)
        insert(tree, layer, slot)
        arrange(tree)


def add_mask(tree, layer, idname, name, **settings):
    with changes.grouped():
        mask = new_node(tree, idname, name, settings)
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
        _ensure_output(tree)
        return top_slot(channel)
    if is_folder(active) and active.expanded and active not in copied:
        return active.inputs[CONTENTS]
    return row_of(channel, active).slot


def _ensure_output(tree):
    if group_output(tree) is None:
        tree.nodes.new(OUTPUT_IDNAME)


def new_node(tree, idname, name, settings):
    node = tree.nodes.new(idname)
    node.label = name
    for key, value in settings.items():
        setattr(node, key, value)
    return node


def insert(tree, layer, slot):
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


def _swap(tree, old, new):
    """Give a layer's place in the stack to another one."""
    for link in list(old.outputs[RESULT].links):
        tree.links.new(new.outputs[RESULT], link.to_socket)
    for link in list(old.inputs[BELOW].links):
        tree.links.new(link.from_socket, new.inputs[BELOW])
        tree.links.remove(link)


def _move_mask(tree, old, new):
    for link in list(old.inputs[MASK].links):
        tree.links.new(link.from_socket, new.inputs[MASK])
        tree.links.remove(link)


def _source_beside_stack(tree, layer):
    """The node that holds what a layer shows. If that is a layer in the stack, a linked layer takes its place.

    A linked layer below its source would make a loop, and Blender ignores links in a loop.
    """
    source = source_of(layer)
    if source is None or not source.outputs[RESULT].is_linked:
        return source
    linked = _new_link(tree, source)
    _copy_settings(source, linked)
    _move_mask(tree, source, linked)
    _swap(tree, source, linked)
    name = source.name
    source.name = f"{name} Source"
    linked.name = name
    if tree.nodes.active == source:
        select(tree, linked)
    return source


def _new_link(tree, source):
    linked = tree.nodes.new(PaintSystemLinkedLayerNode.bl_idname)
    # Layers saved before there were linked ones do not have the output for them.
    output = source.outputs.get(LAYER) or source.outputs.new(PaintSystemLayerSocket.bl_idname, LAYER)
    tree.links.new(output, linked.inputs[LAYER])
    return linked


def _delete(tree, removed):
    """Delete layer nodes, with the masks, gradient guides and linked layers' sources that nothing else uses.

    A layer that others are linked to stays beside the stack, because it holds what they show.
    """
    names = {layer.name for layer in removed}
    sources = {source.name for source in map(source_of, removed) if source is not None} - names
    for layer in removed:
        mask = mask_of(layer)
        for link in [link for socket in layer.inputs for link in socket.links]:
            tree.links.remove(link)
        if mask is not None and not mask.outputs[MASK].is_linked:
            tree.nodes.remove(mask)
        if not _is_shown_by_others(layer, names):
            guide = getattr(layer, "object", None)
            tree.nodes.remove(layer)
            guides.remove_unused(guide)
    for name in sources:
        source = tree.nodes[name]
        if not source.outputs[RESULT].is_linked and not source.outputs[LAYER].is_linked:
            _delete(tree, [source])


def _is_shown_by_others(layer, names):
    output = layer.outputs.get(LAYER)
    return output is not None and any(link.to_node.name not in names for link in output.links)


def _bottom_slot(folder):
    """The input under the lowest layer in a folder."""
    contents = layers(folder.inputs[CONTENTS])
    return contents[-1].inputs[BELOW] if contents else folder.inputs[CONTENTS]


def _copy_settings(node, copy):
    copy.label = node.label
    copy.mute = node.mute
    _copy_properties(node, copy)


def _copy_properties(node, copy):
    # Both check is_runtime, because Blender has a color of its own on every node.
    settings = {prop.identifier for prop in copy.bl_rna.properties if prop.is_runtime}
    for prop in node.bl_rna.properties:
        if not prop.is_runtime or prop.identifier not in settings:
            continue
        value = getattr(node, prop.identifier)
        if isinstance(value, bpy.types.PropertyGroup):
            _copy_properties(value, getattr(copy, prop.identifier))
            continue
        if prop.is_readonly:
            continue
        if prop.identifier == "image" and value is not None:
            value = images.duplicate(value)
        elif prop.identifier == "node_group" and value is not None:
            value = value.copy()
        elif prop.identifier == "object":
            value = guides.duplicate(value)
        setattr(copy, prop.identifier, value)


def copy_layer(tree, node, linked=False):
    """Copy a layer or mask, and the contents of a folder.

    A normal copy has its own images and masks, also when the original is a linked layer. A linked copy shares them.
    """
    mask = mask_of(node)
    source = source_of(node) or node
    if linked and source.can_be_linked:
        copy = _new_link(tree, _source_beside_stack(tree, source))
        _copy_settings(node, copy)
    else:
        copy = tree.nodes.new(source.bl_idname)
        _copy_settings(source, copy)
        if node != source:
            _copy_settings(node, copy)
    if mask is not None:
        shown = mask if linked else copy_layer(tree, mask)
        tree.links.new(shown.outputs[MASK], copy.inputs[MASK])
    if is_folder(node):
        for inner in reversed(layers(node.inputs[CONTENTS])):
            insert(tree, copy_layer(tree, inner, linked), copy.inputs[CONTENTS])
    return copy
