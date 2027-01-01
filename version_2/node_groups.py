"""Makes the node group of a Node Group layer from the nodes that Paint System 2 had for the layer."""
from ..nodes.node_group_layer import ALPHA, COLOR, VECTOR
from .parts import Parts

# The nodes that the panel shows. The others are collapsed.
_SHOWN = {
    "source", "map_range", "hue_saturation_value", "add_2", "hue_multiply_add", "saturation_multiply_add",
    "value_multiply_add"}


def make(layer, find_places=lambda parts, links: []):
    """A node group of only what the layer shows, without what blended it.

    `find_places` returns the inputs that get the coordinates from the layer.
    """
    group = layer.node_tree.copy()
    group.name = layer.name
    parts = Parts(group)
    places = find_places(parts, group.links)
    shown = [(name, output) for name, output in ((COLOR, parts.color), (ALPHA, parts.alpha)) if output is not None]
    kept = _nodes_behind([output.node for _name, output in shown], places)
    below = [link.to_socket for link in parts.nodes["group_input"].outputs["Color"].links if link.to_node.name in kept]
    for node in list(group.nodes):
        if node.name not in kept:
            group.nodes.remove(node)
        else:
            node.hide = node.label not in _SHOWN
            node.label = ""

    group.interface.clear()
    given, output = group.nodes.new("NodeGroupInput"), group.nodes.new("NodeGroupOutput")
    for name, sockets, type in ((COLOR, below, "NodeSocketColor"), (VECTOR, places, "NodeSocketVector")):
        if sockets:
            group.interface.new_socket(name, in_out='INPUT', socket_type=type)
        for socket in sockets:
            source = given.outputs[name]
            group.links.new(_average(group, source) if name == COLOR and socket.type == 'VALUE' else source, socket)
    for name, source in shown:
        group.interface.new_socket(
            name, in_out='OUTPUT', socket_type="NodeSocketColor" if name == COLOR else "NodeSocketFloat")
        group.links.new(source, output.inputs[name])
    given.location.x = min(node.location.x for node in group.nodes) - 200.0
    output.location.x = max(node.location.x + node.width for node in group.nodes) + 60.0
    return group


def _average(group, color):
    """The average of red, green and blue.

    It is what these nodes got before in EEVEE, and since Blender 5 in Cycles. A color would become its luminance.
    """
    node = group.nodes.new("ShaderNodeVectorMath")
    node.operation = 'DOT_PRODUCT'
    node.inputs[1].default_value = (1.0 / 3.0,) * 3
    node.hide = True
    group.links.new(color, node.inputs[0])
    return node.outputs["Value"]


def after(label, output):
    """For `make`: the inputs that an output of the node with a label feeds."""
    return lambda parts, links: [link.to_socket for link in parts.nodes[label].outputs[output].links]


def after_light(parts, links):
    """For `make`: the direction of the surface in a fake light, seen from the light instead of from the scene."""
    lit = parts.nodes["dot_product"]
    links.new(parts.nodes["combine_xyz"].outputs["Vector"], lit.inputs[0])
    return [lit.inputs[1]]


def _nodes_behind(nodes, places):
    """The names of nodes and all that feed them, except through the given inputs."""
    found = set()
    waiting = [node for node in nodes if node.type != 'GROUP_INPUT']
    while waiting:
        node = waiting.pop()
        if node.name in found:
            continue
        found.add(node.name)
        sources = [link.from_node for socket in node.inputs if socket not in places for link in socket.links]
        waiting += [source for source in sources if source.type != 'GROUP_INPUT']
    return found
