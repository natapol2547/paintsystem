"""Puts Paint System into a material, and takes it out again."""
import bpy

from ..nodes import changes
from ..nodes.tree import TREE_IDNAME
from ..stack import edit, images
from . import find

NODE_SPACE = 260.0


def ensure_tree(obj):
    """The tree that paints the active material of an object, set up if it is not there yet."""
    material = _ensure_material(obj)
    tree = find.paint_system_tree(material)
    if tree is not None:
        return tree
    shader = find.surface(material)
    if shader is None:
        raise ValueError(f'"{material.name}" has no Principled or Diffuse BSDF to paint on')
    tree = bpy.data.node_groups.new(material.name, TREE_IDNAME)
    edit.add_channel(tree, "Color")
    group = material.node_tree.nodes.new("ShaderNodeGroup")
    group.node_tree = tree.shader_group
    group.width = 200.0
    group.location = shader.location.x - NODE_SPACE, shader.location.y
    _connect(material, group, shader, "Color")
    return tree


def add_channel(material, name):
    edit.add_channel(find.paint_system_tree(material), name)
    _connect(material, find.group_node(material), find.surface(material), name)


def remove_channel(material, channel):
    """Remove a channel and its layers. The material gets back what it had before."""
    _disconnect(material, find.group_node(material), channel.channel_name)
    edit.remove_channel(channel.id_data, channel)


def remove(material):
    """Take Paint System out of a material and restore its original links."""
    group = find.group_node(material)
    tree = find.paint_system_tree(material)
    shader_group = group.node_tree
    for socket in list(group.inputs):
        if socket.type == 'RGBA':
            _disconnect(material, group, socket.name)
    material.node_tree.nodes.remove(group)
    if not find.materials_using(tree):
        bpy.data.node_groups.remove(tree)
        bpy.data.node_groups.remove(shader_group)


def make_single_user(material):
    """Give a material its own copy of layers that it shares with other materials, images included."""
    group = find.group_node(material)
    tree = find.paint_system_tree(material).copy()
    with changes.grouped():
        for node in tree.nodes:
            for name in ("image", "bake_image"):
                if getattr(node, name, None) is not None:
                    setattr(node, name, images.duplicate(getattr(node, name)))
        changes.notify(tree)

    links = material.node_tree.links
    sources = {link.to_socket.name: link.from_socket for socket in group.inputs for link in socket.links}
    values = {socket.name: _as_color(socket.default_value) for socket in group.inputs if socket.type == 'RGBA'}
    targets = [(link.from_socket.name, link.to_socket) for socket in group.outputs for link in socket.links]
    group.node_tree = tree.shader_group
    for name, value in values.items():
        group.inputs[name].default_value = value
    for name, source in sources.items():
        links.new(source, group.inputs[name])
    for name, target in targets:
        links.new(group.outputs[name], target)


def add_surface(obj):
    """Add a new Principled BSDF and make it the active output. The old output stays in the material."""
    material = _ensure_material(obj)
    nodes = material.node_tree.nodes
    right = max((node.location.x + node.width for node in nodes), default=0.0)
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.location = right + NODE_SPACE, 300.0
    output = nodes.new("ShaderNodeOutputMaterial")
    output.location = right + 2 * NODE_SPACE + 80.0, 300.0
    material.node_tree.links.new(shader.outputs[0], output.inputs["Surface"])
    output.is_active_output = True


def _ensure_material(obj):
    material = obj.active_material
    if material is None:
        material = bpy.data.materials.new(obj.name)
        obj.active_material = material
    if not material.use_nodes:
        material.use_nodes = True
    return material


def _connect(material, group, shader, name):
    """Put the group between a shader's input and whatever feeds it now."""
    links = material.node_tree.links
    target = shader.inputs[find.SURFACE_INPUTS[shader.bl_idname][name]]
    if target.is_linked:
        source = target.links[0].from_socket
        links.new(source, group.inputs[name])
        _make_room(source.node, group)
    else:
        group.inputs[name].default_value = _as_color(target.default_value)
    links.new(group.outputs[name], target)


def _disconnect(material, group, name):
    """Give every input the group feeds what the group itself was fed."""
    links = material.node_tree.links
    socket = group.inputs[name]
    source = socket.links[0].from_socket if socket.is_linked else None
    for target in [link.to_socket for link in group.outputs[name].links]:
        if source is not None:
            links.new(source, target)
            continue
        links.remove(target.links[0])
        if target.type == 'RGBA':
            target.default_value = socket.default_value
        elif target.type == 'VALUE':
            target.default_value = socket.default_value[0]


def _as_color(value):
    return (value, value, value, 1.0) if isinstance(value, float) else tuple(value)


def _make_room(source, group):
    """Move the nodes that feed the group to the left if the first one is in its place."""
    if source.location.x + source.width <= group.location.x:
        return
    moved = set()
    waiting = [source]
    while waiting:
        node = waiting.pop()
        if node.name in moved or node == group:
            continue
        moved.add(node.name)
        node.location.x -= NODE_SPACE
        waiting += [link.from_node for socket in node.inputs for link in socket.links]
