"""Turns the materials of Paint System 2 into materials of this version, all of a file at once.

They go together because materials can share layers: copies of a material show the same ones, and a layer can be linked
to one in another material.
"""
from collections import Counter

import bpy

from ..bake import outdated
from ..material import find, preview, setup
from ..nodes import changes
from ..nodes.folder import CONTENTS
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.tree import TREE_IDNAME
from ..stack import edit, guides
from ..stack.active import select, select_channel
from ..stack.arrange import arrange
from ..stack.read import top_slot
from . import data, layers, vectors

_TYPES = {'COLOR': 'COLOR', 'VECTOR': 'VECTOR', 'FLOAT': 'VALUE'}
_COLOR_SPACES = {'COLOR': 'COLOR', 'NONCOLOR': 'NON_COLOR'}
_GUIDES = "Paint System Collection"  # where the empties are that Paint System 2 made


def materials():
    """The materials that can be converted."""
    return [material for material in bpy.data.materials if data.groups_of(material)]


def convert_all():
    """Convert all materials, and return notes on what the artist would not expect.

    Raises ValueError, before it changes anything, if a layer can't be read.
    """
    found = materials()
    conversion = _Conversion(found)
    for material in found:
        _stop_preview(material)
    shown = []
    with changes.grouped():
        for material in found:
            group = _active(data.groups_of(material), material.ps_mat_data.active_index)
            if group.node_tree is not None:
                shown.append((material, group, conversion.tree_for(material, group)))
    for material, group, tree in shown:
        _show(material, group, tree)
    with changes.grouped():
        for _material, group, tree in shown:
            _take_over_bakes(group, tree)
    _remove_old(found)
    return conversion.notes


class _Conversion:
    def __init__(self, found):
        self.notes = []
        self._trees = {}  # the new tree for the node tree of each old group, which copies of a material share
        self._layers = {}  # the old layers by material and id
        self._read = {}  # what each of them is now, by its node tree
        for material in found:
            groups = data.groups_of(material)
            if len(groups) > 1:
                kept = _active(groups, material.ps_mat_data.active_index).name
                self.notes.append(
                    f'"{material.name}" had {len(groups)} groups. Only "{kept}" has layers now, and the others are '
                    "node groups")
            for layer in (layer for group in groups for channel in group.channels for layer in channel.layers):
                if layer.node_tree is not None and not layers.is_readable(layer):
                    raise ValueError(
                        f'"{layer.name}" in "{material.name}" comes from an older version. Open the file in Paint '
                        "System 2.1.19 and save it there first")
                self._layers[material, layer.uid] = layer

    def tree_for(self, material, group):
        if group.node_tree not in self._trees:
            self._trees[group.node_tree] = self._new_tree(material, group)
        return self._trees[group.node_tree]

    def _new_tree(self, material, group):
        tree = bpy.data.node_groups.new(material.name, TREE_IDNAME)
        stacks = _Stacks(self, tree, material, group)
        actives = [stacks.add(channel) for channel in group.channels]
        if actives:
            active = min(max(group.active_index, 0), len(actives) - 1)
            select_channel(tree, tree.channels[active])
            if actives[active] is not None:
                select(tree, tree.nodes[actives[active]])
        arrange(tree)
        return tree

    def source(self, layer):
        """The layer itself or the one it is linked to, or None if that has no nodes."""
        if layer.linked_layer_uid and layer.linked_material is not None:
            layer = self._layers.get((layer.linked_material, layer.linked_layer_uid))
        return layer if layer is not None and layer.node_tree is not None else None

    def read(self, source, material):
        """What a layer is now. Layers that were linked get the same image or node group."""
        if source.node_tree not in self._read:
            users = [obj for obj in bpy.data.objects if material.name in obj.material_slots]
            found = layers.read(source, material, users[0] if len(users) == 1 else None)
            self._read[source.node_tree] = found
            self._note_changes(source, found)
        return self._read[source.node_tree]

    def _note_changes(self, source, found):
        guide = found.settings.get("object")
        if guide is not None and any(collection.name.startswith(_GUIDES) for collection in guide.users_collection):
            guide[guides.MARK] = True
        name = f'"{source.name}" in "{source.id_data.name}"'
        if source.type == 'IMAGE' and found.idname != PaintSystemImageLayerNode.bl_idname:
            self.notes.append(f"{name} is a Node Group layer now, and can't be painted on")
        if source.actions:
            self.notes.append(f"{name} no longer shows or hides itself on certain frames")
        animation = source.node_tree.animation_data
        if animation is not None and animation.action is not None:
            self.notes.append(f"{name} has lost the animation of its settings")


class _Stacks:
    """Adds the channels of an old group to a new tree."""

    def __init__(self, conversion, tree, material, group):
        self.conversion = conversion
        self.tree = tree
        self.material = material
        self.nodes = _group_nodes(material, group)
        old = [layer for channel in group.channels for layer in channel.layers]
        found = [(layer, conversion.source(layer)) for layer in old]
        self.uses = Counter(source.node_tree for _layer, source in found if source is not None)
        for layer, source in found:
            if source is None and layer.linked_layer_uid:
                conversion.notes.append(f'"{layer.name}" in "{material.name}" was linked to a layer that is gone')
            elif source is not None and source.node_tree not in {layer.node_tree for layer in old}:
                conversion.notes.append(
                    f'"{source.name}" in "{material.name}" is no longer linked to the one in '
                    f'"{layer.linked_material.name}". They share their image or node group, not their settings')
        self.linked = {}  # the layers that linked ones show, by their old node tree

    def add(self, old):
        """Add a channel. Returns the name of its active layer, or None."""
        paints = _paints(self.nodes, old)
        channel = edit.add_channel(
            self.tree, old.name, paints=paints, type='COLOR' if paints == "Normal" else _TYPES[old.type],
            color_space=_COLOR_SPACES[old.color_space])
        channel.use_alpha = old.use_alpha
        names = {}
        self._fill(top_slot(channel), old, -1, names)
        return names.get(old.active_index)

    def _fill(self, slot, channel, parent, names):
        """Add the layers in a folder, or those that aren't in any if `parent` is -1."""
        inside = [(index, layer) for index, layer in enumerate(channel.layers) if layer.parent_id == parent]
        inside.sort(key=lambda item: item[1].order)
        stack = [(index, layer, self.conversion.source(layer)) for index, layer in inside]
        stack = [item for item in stack if item[2] is not None]
        clips_above = [False] + [source.is_clip for _index, _layer, source in stack]
        has_base = False
        for (index, layer, source), is_clipped_to in reversed(list(zip(stack, clips_above))):
            node = self._new_node(source)
            names[index] = node.name
            if not source.is_clip:
                has_base = True
                if is_clipped_to:
                    node.blend_mode = 'MIX'  # which is how it was blended, whatever it said
            elif not has_base:
                node.mute = True  # there was nothing that it could be clipped to
            edit.insert(self.tree, node, slot)
            if source.type == 'FOLDER':
                self._fill(node.inputs[CONTENTS], channel, layer.id, names)

    def _new_node(self, source):
        found = self.conversion.read(source, self.material)
        if self.uses[source.node_tree] == 1 or source.type == 'FOLDER':
            return edit.new_node(self.tree, found.idname, source.name, found.settings)
        if source.node_tree not in self.linked:
            self.linked[source.node_tree] = edit.new_node(self.tree, found.idname, source.name, found.settings)
        return edit.copy_layer(self.tree, self.linked[source.node_tree], linked=True)


def _active(items, index):
    return items[min(max(index, 0), len(items) - 1)]


def _group_nodes(material, group):
    """The nodes that bring an old group into a material."""
    nodes = material.node_tree.nodes if material.node_tree is not None else ()
    return [node for node in nodes if getattr(node, "node_tree", None) == group.node_tree]


def _paints(nodes, channel):
    """Which standard channel it is, by what it is linked to. Empty for a custom one."""
    for link in [link for node in nodes if channel.name in node.outputs for link in node.outputs[channel.name].links]:
        for name, (idname, socket) in find.NORMAL_NODES.items():
            if (link.to_node.bl_idname, link.to_socket.name) == (idname, socket):
                return name
        for name, socket in find.SURFACE_INPUTS.get(link.to_node.bl_idname, {}).items():
            if link.to_socket.name != socket:
                continue
            if name not in find.NORMAL_NODES:
                return name
            return "Normal" if vectors.paints_normal_map(channel) else ""
    return "Color" if channel.name == "Color" and channel.type == 'COLOR' else ""


def _stop_preview(material):
    """Link the shader again if only one channel is shown."""
    old = material.ps_mat_data
    if not old.preview_channel:
        return
    shader = material.node_tree.nodes.get(old.original_node_name)
    output = find.active_output(material.node_tree)
    if shader is not None and output is not None and old.original_socket_name in shader.outputs:
        material.node_tree.links.new(shader.outputs[old.original_socket_name], output.inputs["Surface"])
    preview.set_view_transform(bpy.context.scene.view_settings, old.original_view_transform)
    group = _active(old.groups, old.active_index)
    _active(group.channels, group.active_index).disable_output_transform = False  # the preview had set it


def _show(material, group, tree):
    """Let a material show the new layers where it showed the old ones."""
    if material.node_tree is None:
        material.use_nodes = True
    nodes = _group_nodes(material, group) or [material.node_tree.nodes.new("ShaderNodeGroup")]
    for node in nodes:
        setup.show(node, tree)
        for channel, old in zip(tree.channels, group.channels):
            vectors.add_nodes(node, channel.name, old)


def _take_over_bakes(group, tree):
    for channel, old in zip(tree.channels, group.channels):
        if old.bake_image is None or vectors.is_turned(old) and old.bake_vector_space != old.vector_space:
            continue
        channel.bake.image = old.bake_image
        channel.bake.uv_map = old.bake_uv_map
        channel.bake.fingerprint = outdated.fingerprint(find.materials_using(tree)[0], channel)
        channel.use_bake = old.use_bake_image


def _remove_old(found):
    """Remove the data of Paint System 2, and the node trees that were only there for it."""
    groups = [group for material in found for group in data.groups_of(material)]
    channels = [channel for group in groups for channel in group.channels]
    old = [*groups, *channels, *(layer for channel in channels for layer in channel.layers)]
    trees = list(dict.fromkeys(item.node_tree for item in old if item.node_tree is not None))
    for material in found:
        data.forget(material)
    for tree in trees:
        if not tree.users:
            bpy.data.node_groups.remove(tree)
