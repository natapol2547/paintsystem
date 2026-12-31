import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy.types import Node

from .changes import notify_owner
from .common import MASK, PaintSystemNode
from .plan import Output, add_image
from .sockets import PaintSystemMaskSocket


class PaintSystemImageMaskNode(PaintSystemNode, Node):
    """Hides parts of a layer. White shows, black hides. One mask can feed several layers"""
    bl_idname = "PaintSystemImageMaskNode"
    bl_label = "Image Mask"
    bl_width_default = 220.0

    image: PointerProperty(name="Image", type=bpy.types.Image, update=notify_owner)
    uv_map: StringProperty(
        name="UV Map", description="Empty uses the UV map marked for rendering", update=notify_owner)
    invert: BoolProperty(name="Invert", description="Swap the visible and hidden parts", update=notify_owner)

    def init(self, context):
        self.outputs.new(PaintSystemMaskSocket.bl_idname, MASK)

    def draw_buttons(self, context, layout):
        layout.template_ID(self, "image", new="image.new", open="image.open")
        layout.prop(self, "uv_map", icon='GROUP_UVS')
        layout.prop(self, "invert")

    def add_shader_nodes(self, plan, key, location):
        """Returns the output that holds the mask, or None if there is no image."""
        if self.image is None:
            return None
        x, y = location
        texture = add_image(plan, key, self.image, self.uv_map, location)
        gray = plan.add_node(
            f"{key}/gray", "ShaderNodeRGBToBW", inputs={"Color": Output(texture, "Color")},
            location=(x + 280.0, y))
        value = Output(gray, "Val")
        if self.invert:
            inverted = plan.add_node(
                f"{key}/invert", "ShaderNodeMath", properties={"operation": 'SUBTRACT'},
                inputs={"Value": 1.0, "Value_001": value}, location=(x + 440.0, y))
            value = Output(inverted, "Value")
        return value


classes = (PaintSystemImageMaskNode,)
