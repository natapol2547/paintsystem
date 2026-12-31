"""The color under the layers with its alpha, as one property that the panel can show.

Blender keeps the two in separate sockets, and ignores the alpha of a color socket.
"""
import bpy
from bpy.props import FloatVectorProperty

from ..nodes import changes
from ..nodes.channel_output import alpha_socket
from . import find


def _sockets(material):
    """The color and alpha sockets of the Color channel, or those of the shader before there are layers."""
    color = find.base(material).socket
    name = alpha_socket("Color") if find.group_node(material) is not None else "Alpha"
    return color, color.node.inputs.get(name)


def _get(material):
    if find.base(material) is None:
        return 0.0, 0.0, 0.0, 1.0
    color, alpha = _sockets(material)
    return *color.default_value[:3], alpha.default_value if alpha is not None else 1.0


def _set(material, value):
    if find.base(material) is None:
        return
    color, alpha = _sockets(material)
    color.default_value = value
    if alpha is not None:
        alpha.default_value = value[3]
    tree = find.paint_system_tree(material)
    if tree is not None:
        with changes.caused_by('PROPERTY'):
            changes.notify(tree)


def register():
    bpy.types.Material.paint_system_base_color = FloatVectorProperty(
        name="Color", description="The color under the layers. Its alpha makes the material see-through",
        subtype='COLOR', size=4, min=0.0, max=1.0, get=_get, set=_set)


def unregister():
    del bpy.types.Material.paint_system_base_color
