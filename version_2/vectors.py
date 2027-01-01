"""The nodes around the group for channels with directions.

Paint System 2 turned directions into the space they were painted in, and back, inside its group. Now that is done by
nodes in the material, like the Normal Map node of this version's Normal channel.
"""
import bpy

from ..material.setup import set_value, value_of

_SPACE = 200.0
_TANGENT_GROUP = ".PS Tangent Normal"  # every channel with tangent space has it in its nodes
_DEFAULTS = {
    'NORMAL': ("ShaderNodeNewGeometry", "Normal"), 'WORLD_POSITION': ("ShaderNodeNewGeometry", "Position"),
    'OBJECT_POSITION': ("ShaderNodeTexCoord", "Object")}


def is_turned(channel):
    """Whether the shader gets another space than the one that is painted in."""
    return channel.type == 'VECTOR' and channel.use_space_transform_output and not channel.disable_output_transform


def paints_normal_map(channel):
    """Whether a Normal Map node can read the colors of a channel."""
    return is_turned(channel) and channel.normalize_input


def add_nodes(group, name, channel):
    """Add what a channel needs in front of a group node and after it."""
    links = group.id_data.links
    if is_turned(channel):
        targets = [link.to_socket for link in group.outputs[name].links]
        chain = _Chain(group, channel, 1.0)
        turned = chain.turn(
            group.outputs[name], channel.vector_space, channel.output_vector_space, decode=channel.normalize_input)
        for target in targets:
            links.new(turned, target)
    if channel.type == 'VECTOR' and channel.use_space_transform_input:
        _add_input(group, name, channel)


def _add_input(group, name, channel):
    socket = group.inputs[name]
    chain = _Chain(group, channel, -5.0)
    is_empty = not socket.is_linked and not any(value_of(socket)[:3])
    if socket.is_linked:
        source = socket.links[0].from_socket
    elif is_empty and channel.default_value in _DEFAULTS:
        idname, output = _DEFAULTS[channel.default_value]
        source = chain.add(idname).outputs[output]
    elif is_empty:
        set_value(socket, 0.5 if channel.normalize_input else 0.0)
        return
    else:
        node = chain.add("ShaderNodeCombineXYZ")
        for part, value in zip(node.inputs, value_of(socket)):
            part.default_value = value
        source = node.outputs[0]
    group.id_data.links.new(
        chain.turn(source, channel.input_vector_space, channel.vector_space, encode=channel.normalize_input), socket)


class _Chain:
    """Adds nodes one after the other, in a row below a group node."""

    def __init__(self, group, channel, start):
        self.tree = group.id_data
        self.channel = channel
        self.place = group.location.x + start * _SPACE, group.location.y - 300.0

    def add(self, idname, source=None, socket=None, **settings):
        node = self.tree.nodes.new(idname)
        for name, value in settings.items():
            setattr(node, name, value)
        node.location = self.place
        self.place = self.place[0] + _SPACE, self.place[1]
        if source is not None:
            self.tree.links.new(source, node.inputs[socket])
        return node

    def turn(self, vector, start, end, decode=False, encode=False):
        """Turn a vector from one space to another. `decode` reads it from a color, and `encode` makes it one."""
        uv_map = self.channel.tangent_uv_map
        if decode or start == 'TANGENT':
            vector = self.add("ShaderNodeNormalMap", vector, "Color", space=start, uv_map=uv_map).outputs["Normal"]
            start = 'WORLD'
        is_tangent = end == 'TANGENT'
        end = 'WORLD' if is_tangent else end
        if start != end:
            vector = self.add(
                "ShaderNodeVectorTransform", vector, "Vector", vector_type=self.channel.vector_type, convert_from=start,
                convert_to=end).outputs[0]
        if is_tangent:
            tangent = self.add("ShaderNodeTangent", direction_type='UV_MAP', uv_map=uv_map)
            group = self.add(
                "ShaderNodeGroup", vector, None, node_tree=bpy.data.node_groups[_TANGENT_GROUP])
            return group.outputs[0]
        if encode:
            node = self.add("ShaderNodeVectorMath", vector, 0, operation='MULTIPLY_ADD')
            node.inputs[1].default_value = node.inputs[2].default_value = (0.5, 0.5, 0.5)
            vector = node.outputs[0]
        return vector
