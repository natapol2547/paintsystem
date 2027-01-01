"""Reads shader node groups that were not made from a plan, and puts plans into words."""
import bpy

from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, Node, ObjectRotation, Output, Plan
from .blend import VERSION_KEY

_VIEW_NODES = {"ShaderNodeCameraData", "ShaderNodeFresnel", "ShaderNodeLayerWeight"}
_VIEW_SOCKETS = {"ShaderNodeTexCoord": {"Camera", "Window", "Reflection"}, "ShaderNodeNewGeometry": {"Incoming"}}
_COMMON = set(bpy.types.ShaderNode.bl_rna.properties.keys())


def read_group(group):
    """The plan of a node group. The sockets of groups go by their name, as in the plans that the add-on makes."""
    plan = Plan()
    keys = {}
    for node in group.nodes:
        if node.type in {'REROUTE', 'FRAME'} or node.type == 'GROUP_OUTPUT' and not node.is_active_output:
            continue
        key = {'GROUP_INPUT': GROUP_INPUT, 'GROUP_OUTPUT': GROUP_OUTPUT}.get(node.type, node.name)
        keys[node.name] = key
        properties = {name: getattr(node, name) for name in node.bl_rna.properties.keys() if name not in _COMMON}
        # Backwards, so that of sockets with the same name, the first one counts.
        values = {
            _name(node, socket): _value(socket) for socket in reversed(node.inputs) if hasattr(socket, "default_value")}
        if node.type in {'VALUE', 'RGB', 'NORMAL'}:
            values["Value"] = _value(node.outputs[0])
        plan.nodes[key] = Node(key, node.bl_idname, properties={"mute": node.mute, **properties}, values=values)
    for link in group.links:
        source = _source(link)
        if source is not None and link.to_node.name in keys:
            output = Output(keys[source.node.name], _name(source.node, source))
            plan.links[keys[link.to_node.name], _name(link.to_node, link.to_socket)] = output
    return plan


def describe(value):
    """A value of a plan as plain text and numbers, which change when it can look different."""
    if isinstance(value, Plan):
        nodes = [
            (node.key, node.type, describe(node.properties), describe(node.values)) for node in value.nodes.values()]
        return nodes, sorted(value.links.items())
    if isinstance(value, dict):
        return {key: describe(item) for key, item in value.items()}
    if isinstance(value, bpy.types.NodeTree) and VERSION_KEY not in value:
        return value.name_full, describe(read_group(value))
    if isinstance(value, bpy.types.Image):
        return value.name_full, value.colorspace_settings.name, value.alpha_mode
    if isinstance(value, bpy.types.ID):
        return value.name_full
    if isinstance(value, bpy.types.ColorRamp):
        elements = [(element.position, tuple(element.color)) for element in value.elements]
        return describe((value.color_mode, value.interpolation, value.hue_interpolation, tuple(elements)))
    if isinstance(value, bpy.types.CurveMapping):
        points = [(tuple(point.location), point.handle_type) for curve in value.curves for point in curve.points]
        return describe((value.extend, value.tone, tuple(value.black_level), tuple(value.white_level), tuple(points)))
    if isinstance(value, float):
        return round(value, 5)
    if isinstance(value, (tuple, bpy.types.bpy_prop_array)):
        return tuple(describe(item) for item in value)
    return type(value).__name__ if isinstance(value, bpy.types.bpy_struct) else value


def shown_images(group):
    """The images in a node group that its output shows. The layers under a filter are in the group too."""
    sources = {}
    for link in group.links:
        sources.setdefault(link.to_node.name, []).append(link.from_node)
    found = set()
    waiting = [node for node in group.nodes if node.type == 'GROUP_OUTPUT']
    while waiting:
        node = waiting.pop()
        if node.name not in found:
            found.add(node.name)
            waiting += sources.get(node.name, [])
    return {group.nodes[name].image for name in found if group.nodes[name].type == 'TEX_IMAGE'}


def data_blocks(plan):
    """Every image, object and node group that a plan uses, in its node groups too."""
    found = {
        value for node in plan.nodes.values() for value in (*node.properties.values(), *node.values.values())
        if isinstance(value, bpy.types.ID)}
    found |= {
        value.object for node in plan.nodes.values() for value in node.values.values()
        if isinstance(value, ObjectRotation) and value.object is not None}
    for group in [value for value in found if isinstance(value, bpy.types.NodeTree) and VERSION_KEY not in value]:
        found |= data_blocks(read_group(group))
    return found


def depends_on_view(plan):
    """Whether a plan uses where the camera is or looks."""
    for source in plan.links.values():
        node = plan.nodes[source.node]
        if node.type in _VIEW_NODES or source.socket in _VIEW_SOCKETS.get(node.type, ()):
            return True
        if 'CAMERA' in (node.properties.get("convert_from"), node.properties.get("convert_to")):
            return True
        group = node.properties.get("node_tree")
        if group is not None and VERSION_KEY not in group and depends_on_view(read_group(group)):
            return True
    return False


def _source(link):
    """The socket that a link comes from, looking through reroutes, or None."""
    while link.from_node.type == 'REROUTE':
        if not link.from_node.inputs[0].is_linked:
            return None
        link = link.from_node.inputs[0].links[0]
    return link.from_socket if link.is_valid and not link.is_muted else None


def _name(node, socket):
    return socket.name if node.type in {'GROUP', 'GROUP_INPUT', 'GROUP_OUTPUT'} else socket.identifier


def _value(socket):
    value = socket.default_value
    return tuple(value) if hasattr(value, "__len__") and not isinstance(value, str) else value
