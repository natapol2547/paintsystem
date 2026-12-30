import bpy
from bpy.props import PointerProperty
from bpy.types import Node

from .common import LayerNode
from .changes import notify_owner
from .plan import LayerColor, Output


class PaintSystemImageLayerNode(LayerNode, Node):
    """A layer to paint on"""
    bl_idname = "PaintSystemImageLayerNode"
    bl_label = "Image"
    bl_width_default = 220.0

    image: PointerProperty(name="Image", type=bpy.types.Image, update=notify_owner)

    def draw_content(self, context, layout):
        layout.template_ID(self, "image", new="image.new", open="image.open")

    def add_shader_nodes(self, plan, key, location):
        if self.image is None:
            return None
        texture = plan.add_node(
            f"{key}/image", "ShaderNodeTexImage", properties={"image": self.image}, location=location)
        return LayerColor(Output(texture, "Color"), Output(texture, "Alpha"))


classes = (PaintSystemImageLayerNode,)
