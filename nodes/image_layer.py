import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy.types import Node

from .common import LayerNode
from .changes import notify_owner
from .plan import LayerColor, Output, add_image


class PaintSystemImageLayerNode(LayerNode, Node):
    """A layer to paint on"""
    bl_idname = "PaintSystemImageLayerNode"
    bl_label = "Image"
    bl_width_default = 220.0

    image: PointerProperty(name="Image", type=bpy.types.Image, update=notify_owner)
    uv_map: StringProperty(
        name="UV Map", description="Empty uses the UV map marked for rendering", update=notify_owner)
    lock_alpha: BoolProperty(
        name="Lock Alpha", description="Paint only where the layer already has paint", update=notify_owner)

    def draw_content(self, context, layout):
        layout.template_ID(self, "image", new="image.new", open="image.open")
        layout.prop(self, "uv_map", icon='GROUP_UVS')

    def add_shader_nodes(self, plan, key, location):
        if self.image is None:
            return None
        texture = add_image(plan, key, self.image, self.uv_map, location)
        return LayerColor(Output(texture, "Color"), Output(texture, "Alpha"))


classes = (PaintSystemImageLayerNode,)
