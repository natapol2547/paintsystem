"""Finds what Paint System needs in a material. Nothing here changes data, so panels can call it while drawing."""
from typing import NamedTuple

import bpy

from ..compiler import tree_of

# Which input of each surface shader a channel paints.
SURFACE_INPUTS = {
    "ShaderNodeBsdfPrincipled": {
        "Color": "Base Color", "Metallic": "Metallic", "Roughness": "Roughness",
        "Emission": "Emission Color", "Normal": "Normal", "Height": "Normal"},
    "ShaderNodeBsdfDiffuse": {"Color": "Color", "Roughness": "Roughness", "Normal": "Normal", "Height": "Normal"},
}

# These channels paint an input of a node that turns it into a normal for the shader.
NORMAL_NODES = {"Height": ("ShaderNodeBump", "Height"), "Normal": ("ShaderNodeNormalMap", "Color")}


class Source(NamedTuple):
    """Where the color under the layers comes from: a node, or a value on `socket` if `node` is None."""
    node: bpy.types.Node
    socket: bpy.types.NodeSocket


def group_node(material):
    """The node that brings a Paint System tree into a material, or None."""
    if material is None or material.node_tree is None:
        return None
    for node in material.node_tree.nodes:
        if node.bl_idname == "ShaderNodeGroup" and tree_of(node.node_tree) is not None:
            return node
    return None


def paint_system_tree(material):
    node = group_node(material)
    return tree_of(node.node_tree) if node is not None else None


def materials_using(tree):
    return [material for material in bpy.data.materials if paint_system_tree(material) == tree]


def surface(material):
    """The Principled or Diffuse BSDF that feeds the active Material Output, or None.

    With several behind Mix Shaders, it is the one Paint System already feeds, or the one that is active
    in the Shader Editor.
    """
    if material is None or material.node_tree is None:
        return None
    found = _surfaces(material.node_tree)
    group = group_node(material)
    for node in found:
        if group is not None and any(link.from_node == group for socket in node.inputs for link in socket.links):
            return node
    active = material.node_tree.nodes.active
    return active if active in found else next(iter(found), None)


def active_output(node_tree):
    """The Material Output that shows, or None."""
    return next(filter(None, map(node_tree.get_output_node, ('ALL', 'EEVEE', 'CYCLES'))), None)


def _surfaces(node_tree):
    output = active_output(node_tree)
    found = []
    waiting = [output] if output is not None else []
    seen = set()
    while waiting:
        node = waiting.pop(0)
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.bl_idname in SURFACE_INPUTS:
            found.append(node)
            continue
        for socket in node.inputs:
            if socket.type == 'SHADER' or node.bl_idname == "NodeReroute":
                waiting += [link.from_node for link in socket.links]
    return found


def color_channel(material):
    """The channel for the color of the shader, or None."""
    tree = paint_system_tree(material)
    channels = tree.channels if tree is not None else ()
    return next((channel for channel in channels if channel.paints == "Color"), None)


def base(material, channel=None):
    """What the material shows under the layers of a channel, or None if there is nothing to paint on.

    Without layers, that is the color of the shader.
    """
    node = group_node(material)
    if node is not None:
        socket = node.inputs.get(channel.name) if channel is not None else None
    else:
        shader = surface(material)
        socket = shader.inputs[SURFACE_INPUTS[shader.bl_idname]["Color"]] if shader is not None else None
    if socket is None:
        return None
    return Source(socket.links[0].from_node if socket.is_linked else None, socket)


def normal_nodes(shader):
    """The Bump nodes and the Normal Map in front of a shader's Normal, nearest first, and the input the last is on.

    Without a Normal Map, that input holds something else or nothing.
    """
    found = []
    socket = shader.inputs["Normal"]
    while socket.is_linked:
        node = socket.links[0].from_node
        if node in found or node.bl_idname not in {idname for idname, _input in NORMAL_NODES.values()}:
            break
        found.append(node)
        if "Normal" not in node.inputs:
            break
        socket = node.inputs["Normal"]
    return found, socket


def normal_node(material, channel):
    """The Bump or Normal Map node that a channel paints, or None."""
    group = group_node(material)
    if channel.paints not in NORMAL_NODES or group is None or channel.name not in group.outputs:
        return None
    idname, _input = NORMAL_NODES[channel.paints]
    links = group.outputs[channel.name].links
    return next((link.to_node for link in links if link.to_node.bl_idname == idname), None)


def strength_inputs(material, channel):
    """The inputs in the material that set how strong a channel shows."""
    node = normal_node(material, channel)
    if node is not None:
        return [node.inputs[name] for name in ("Strength", "Distance") if name in node.inputs]
    shader = surface(material)
    if channel.paints == "Emission" and shader is not None and "Emission Strength" in shader.inputs:
        return [shader.inputs["Emission Strength"]]
    return []


def available_channels(material):
    """The standard channels that can still be added."""
    shader = surface(material)
    tree = paint_system_tree(material)
    if shader is None or tree is None:
        return []
    taken = {channel.paints for channel in tree.channels}
    normals, first = normal_nodes(shader)
    if first.is_linked and not any(node.bl_idname == "ShaderNodeNormalMap" for node in normals):
        taken.add("Normal")  # something else makes the normal, and that has no color to paint on
    return [name for name in SURFACE_INPUTS[shader.bl_idname] if name not in taken]
