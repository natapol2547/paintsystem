import bpy
from bpy.props import BoolProperty, PointerProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .coordinates import HasCoordinates, add_mask
from .plan import LayerColor, Output, add_image


class PaintSystemImageLayerNode(HasCoordinates, LayerNode, Node):
    """A layer to paint on"""
    bl_idname = "PaintSystemImageLayerNode"
    bl_label = "Image"

    image: PointerProperty(name="Image", type=bpy.types.Image, update=notify_owner)
    lock_alpha: BoolProperty(
        name="Lock Alpha", description="Paint only where the layer already has paint", update=notify_owner)

    def draw_content(self, context, layout):
        layout.template_ID(self, "image", new="image.new", open="image.open")
        self.draw_coordinates(context, layout)

    def add_shader_nodes(self, plan, key, location):
        if self.image is None:
            return None
        vector, mask = self.add_placement(plan, key, location)
        # With a mask, the image ends there. Repeating it would mix its opposite edges.
        texture = add_image(plan, key, self.image, vector, location, 'REPEAT' if mask is None else 'EXTEND')
        return LayerColor(
            Output(texture, "Color"), add_mask(plan, key, Output(texture, "Alpha"), mask, location))


classes = (PaintSystemImageLayerNode,)
