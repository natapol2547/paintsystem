from bpy.props import FloatVectorProperty
from bpy.types import Node

from .common import LayerNode
from .changes import notify_owner
from .plan import LayerColor


class PaintSystemSolidColorLayerNode(LayerNode, Node):
    """A layer filled with one color"""
    bl_idname = "PaintSystemSolidColorLayerNode"
    bl_label = "Solid Color"

    color: FloatVectorProperty(
        name="Color", subtype='COLOR', size=4, min=0.0, max=1.0, default=(1.0, 1.0, 1.0, 1.0),
        update=notify_owner)

    def draw_content(self, context, layout):
        layout.prop(self, "color", text="")

    def add_shader_nodes(self, plan, key, location):
        return LayerColor(tuple(self.color), self.color[3])


classes = (PaintSystemSolidColorLayerNode,)
