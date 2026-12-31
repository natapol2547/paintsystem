"""Finds what Paint System needs in a material. Nothing here changes data, so panels can call it while drawing."""
from typing import NamedTuple

import bpy

from ..compiler import tree_of

# Which input of each surface shader a channel paints.
SURFACE_INPUTS = {
    "ShaderNodeBsdfPrincipled": {
        "Color": "Base Color", "Metallic": "Metallic", "Roughness": "Roughness", "Alpha": "Alpha"},
    "ShaderNodeBsdfDiffuse": {"Color": "Color", "Roughness": "Roughness"},
}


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


def _surfaces(node_tree):
    output = next(filter(None, map(node_tree.get_output_node, ('ALL', 'EEVEE', 'CYCLES'))), None)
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


def base(material, channel_name="Color"):
    """What the material shows under the layers of a channel, or None if there is nothing to paint on."""
    node = group_node(material)
    if node is not None:
        socket = node.inputs.get(channel_name)
    else:
        shader = surface(material)
        name = SURFACE_INPUTS[shader.bl_idname].get(channel_name) if shader is not None else None
        socket = shader.inputs[name] if name is not None else None
    if socket is None:
        return None
    return Source(socket.links[0].from_node if socket.is_linked else None, socket)


def available_channels(material):
    """Names of the channels that can still be added."""
    shader = surface(material)
    tree = paint_system_tree(material)
    if shader is None or tree is None:
        return []
    node = group_node(material)
    return [name for name in SURFACE_INPUTS[shader.bl_idname] if name not in node.outputs]
