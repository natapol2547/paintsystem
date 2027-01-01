import bpy
from bpy.props import BoolProperty, EnumProperty, PointerProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode, choices_of
from .coordinates import ENDS_AT_IMAGE, HasCoordinates, add_mask
from .plan import LayerColor, Output, add_image


class PaintSystemImageLayerNode(HasCoordinates, LayerNode, Node):
    """A layer to paint on"""
    bl_idname = "PaintSystemImageLayerNode"
    bl_label = "Image"

    image: PointerProperty(name="Image", type=bpy.types.Image, update=notify_owner)
    interpolation: EnumProperty(
        name="Interpolation", items=choices_of(bpy.types.ShaderNodeTexImage, "interpolation"), default='Linear',
        update=notify_owner)
    extension: EnumProperty(
        name="Extension", description="What to show outside of the image, where the coordinates go further",
        items=choices_of(bpy.types.ShaderNodeTexImage, "extension"), default='REPEAT', update=notify_owner)
    lock_alpha: BoolProperty(
        name="Lock Alpha", description="Paint only where the layer already has paint", update=notify_owner)

    def draw_content(self, context, layout):
        layout.template_ID(self, "image", new="image.new", open="image.open")
        row = layout.row(align=True)
        row.prop(self, "interpolation", text="")
        if self.coordinates not in ENDS_AT_IMAGE:
            row.prop(self, "extension", text="")

    def add_shader_nodes(self, plan, key, location):
        if self.image is None:
            return None
        vector, mask = self.add_placement(plan, key, location)
        # With a mask, the image ends there. Repeating it would mix its opposite edges.
        extension = self.extension if mask is None else 'EXTEND'
        texture = add_image(plan, key, self.image, vector, location, extension, self.interpolation)
        return LayerColor(
            Output(texture, "Color"), add_mask(plan, key, Output(texture, "Alpha"), mask, location))


classes = (PaintSystemImageLayerNode,)
