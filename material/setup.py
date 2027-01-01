"""Puts Paint System into a material, and takes it out again."""
import bpy

from ..nodes import changes
from ..nodes.channel import STANDARD, alpha_socket
from ..nodes.tree import TREE_IDNAME
from ..stack import edit, guides, images
from . import find, preview

NODE_SPACE = 260.0
BUMP = {"Height": 0.5, "Distance": 0.05, "Filter Width": 1.0}  # so that paint can go up and down, and edges show
MADE = "paint_system_made"  # marks a node that is only there for a channel
EMISSION = "paint_system_emission"  # on the group node: the emission color of a shader that had it turned off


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
    channel = _new_standard_channel(tree, "Color")
    group = material.node_tree.nodes.new("ShaderNodeGroup")
    group.node_tree = tree.shader_group
    group.width = 200.0
    group.location = shader.location.x - NODE_SPACE, shader.location.y
    _connect_channel(material, channel)
    return tree


def add_channel(tree, paints):
    """Add a standard channel, and link it in every material that shows the layers."""
    channel = _new_standard_channel(tree, paints)
    for material in find.materials_using(tree):
        _connect_channel(material, channel)
    preview.follow(tree)


def add_custom_channel(tree, name, type, color_space):
    """Add a channel that the artist links to what it is for. Under its layers, it is white or 0."""
    channel = edit.add_channel(tree, name, type=type, color_space=color_space)
    for material in find.materials_using(tree):
        set_value(find.group_node(material).inputs[channel.name], 1.0 if type == 'COLOR' else 0.0)
    preview.follow(tree)


def remove_channel(channel):
    """Remove a channel and its layers. The materials get back what they had before."""
    tree = channel.id_data
    for material in find.materials_using(tree):
        _disconnect_channel(material, channel)
    edit.remove_channel(tree, channel)
    preview.follow(tree)


def set_alpha(channel, use_alpha):
    """Add or take away the alpha output of a channel. That of the Color channel drives the shader's Alpha."""
    materials = find.materials_using(channel.id_data)
    if not use_alpha:
        for material in materials:
            _disconnect(material, find.group_node(material), alpha_socket(channel.name))
    with changes.grouped():
        channel.use_alpha = use_alpha
    if use_alpha:
        for material in materials:
            _connect_alpha(material, channel)


def remove(material):
    """Take Paint System out of a material and restore its original links."""
    preview.hide(material)
    group = find.group_node(material)
    tree = find.paint_system_tree(material)
    shader_group = group.node_tree
    for channel in tree.channels:
        _disconnect_channel(material, channel)
    material.node_tree.nodes.remove(group)
    if not find.materials_using(tree):
        used = {getattr(node, "object", None) for node in tree.nodes}
        bpy.data.node_groups.remove(tree)
        bpy.data.node_groups.remove(shader_group)
        for guide in used:
            guides.remove_unused(guide)


def make_single_user(material):
    """Give a material its own copy of layers that it shares with other materials, images included."""
    group = find.group_node(material)
    tree = find.paint_system_tree(material).copy()
    with changes.grouped():
        for node in tree.nodes:
            for owner in (node, getattr(node, "result", None)):
                if getattr(owner, "image", None) is not None:
                    owner.image = images.duplicate(owner.image)
            if getattr(node, "node_group", None) is not None:
                node.node_group = node.node_group.copy()
            if getattr(node, "object", None) is not None:
                node.object = guides.duplicate(node.object)
        for channel in tree.channels:
            if channel.bake.image is not None:
                channel.bake.image = images.duplicate(channel.bake.image)
        changes.notify(tree)

    show(group, tree)


def show(group, tree):
    """Let a group node show other layers. Sockets with the same name keep their links and values."""
    links = group.id_data.links
    sources = {link.to_socket.name: link.from_socket for socket in group.inputs for link in socket.links}
    values = {socket.name: value_of(socket) for socket in group.inputs}
    targets = [(link.from_socket.name, link.to_socket) for socket in group.outputs for link in socket.links]
    group.node_tree = tree.shader_group
    for name in values.keys() & group.inputs.keys():
        set_value(group.inputs[name], values[name])
    for name in sources.keys() & group.inputs.keys():
        links.new(sources[name], group.inputs[name])
    for name, target in targets:
        if name in group.outputs:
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


def _new_standard_channel(tree, paints):
    type, color_space = STANDARD[paints]
    return edit.add_channel(tree, paints, paints=paints, type=type, color_space=color_space)


def _connect_channel(material, channel):
    group = find.group_node(material)
    shader = find.surface(material)
    if shader is None or channel.paints not in find.SURFACE_INPUTS[shader.bl_idname]:
        return
    if channel.paints in find.NORMAL_NODES:
        target = _normal_input(material, shader, channel.paints)
    else:
        target = shader.inputs[find.SURFACE_INPUTS[shader.bl_idname][channel.paints]]
    _connect(material, group, channel.name, target)
    if channel.paints == "Color":
        _connect_alpha(material, channel)
    elif channel.paints == "Emission":
        _turn_on_emission(group.inputs[channel.name], shader)


def _disconnect_channel(material, channel):
    """Give the shader back what it had before the channel."""
    group = find.group_node(material)
    normal_node = find.normal_node(material, channel)
    targets = [link.to_node for link in group.outputs[channel.name].links]
    _disconnect(material, group, channel.name)
    if channel.paints == "Color" and channel.use_alpha:
        _disconnect(material, group, alpha_socket(channel.name))
    elif channel.paints == "Emission" and EMISSION in group:
        for shader in targets:
            if "Emission Strength" in shader.inputs:
                shader.inputs["Emission Strength"].default_value = 0.0
                shader.inputs["Emission Color"].default_value = group[EMISSION]
        del group[EMISSION]
    if normal_node is not None and MADE in normal_node:
        _take_out(material, normal_node)


def _turn_on_emission(base, shader):
    """Paint can only glow with a strength above 0. Without paint, a shader that had 0 should stay dark."""
    strength = shader.inputs["Emission Strength"]
    if strength.is_linked or strength.default_value > 0.0 or base.is_linked:
        return
    strength.default_value = 1.0
    base.node[EMISSION] = value_of(base)
    set_value(base, 0.0)


def _normal_input(material, shader, paints):
    """The input that the Height or Normal channel paints. Adds the node that it belongs to if there is none."""
    idname, input_name = find.NORMAL_NODES[paints]
    in_use, first = find.normal_nodes(shader)
    node = next((node for node in in_use if node.bl_idname == idname), None)
    if node is None:
        target = shader.inputs["Normal"] if paints == "Height" else first
        node = material.node_tree.nodes.new(idname)
        node[MADE] = True
        node.location = shader.location.x - NODE_SPACE, shader.location.y - 400.0 - 200.0 * len(in_use)
        if paints == "Height":
            for socket in node.inputs:
                if socket.name in BUMP:
                    socket.default_value = BUMP[socket.name]
        _put_before(material, node, target)
    return node.inputs[input_name]


def _put_before(material, node, target):
    links = material.node_tree.links
    if target.is_linked:
        links.new(target.links[0].from_socket, node.inputs["Normal"])
    links.new(node.outputs["Normal"], target)


def _take_out(material, node):
    """Remove a node that changes a normal, and link what came before it to what came after."""
    links = material.node_tree.links
    before = node.inputs.get("Normal")
    if before is not None and before.is_linked:
        for link in list(node.outputs["Normal"].links):
            links.new(before.links[0].from_socket, link.to_socket)
    material.node_tree.nodes.remove(node)


def _connect_alpha(material, channel):
    """Let the alpha of the Color channel drive the shader's Alpha. What is under the layers covers all of the others."""
    group = find.group_node(material)
    shader = find.surface(material)
    alpha = alpha_socket(channel.name)
    if channel.paints == "Color" and shader is not None and "Alpha" in shader.inputs:
        _connect(material, group, alpha, shader.inputs["Alpha"])
    else:
        group.inputs[alpha].default_value = 1.0


def _connect(material, group, name, target):
    """Put the group between a shader's input and whatever feeds it now."""
    links = material.node_tree.links
    if target.is_linked:
        source = target.links[0].from_socket
        links.new(source, group.inputs[name])
        _make_room(source.node, group)
    else:
        set_value(group.inputs[name], value_of(target))
    links.new(group.outputs[name], target)


def _disconnect(material, group, name):
    """Give every input the group feeds what the group itself was fed, and reset the group's own input."""
    links = material.node_tree.links
    socket = group.inputs[name]
    source = socket.links[0].from_socket if socket.is_linked else None
    for target in [link.to_socket for link in group.outputs[name].links]:
        if source is not None:
            links.new(source, target)
            continue
        links.remove(target.links[0])
        set_value(target, value_of(socket))
    if source is not None:
        links.remove(socket.links[0])
    set_value(socket, 1.0)


def value_of(socket):
    """The value of a socket when nothing is linked to it: a number, or a tuple for colors and vectors."""
    return tuple(socket.default_value) if socket.type in {'RGBA', 'VECTOR'} else socket.default_value


def set_value(socket, value):
    """Set a color, a vector or a number from any of these, if the socket holds one."""
    numbers = value if isinstance(value, tuple) else (value, value, value)
    if socket.type == 'RGBA':
        socket.default_value = numbers if len(numbers) == 4 else (*numbers, 1.0)
    elif socket.type == 'VECTOR':
        socket.default_value = numbers[:3]
    elif socket.type == 'VALUE':
        socket.default_value = numbers[0]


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
