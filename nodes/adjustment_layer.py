from bpy.props import EnumProperty, FloatProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .plan import Output

ADJUSTMENTS = [
    ('HUE_SATURATION', "Hue/Saturation", "Shift the hue and change how strong and bright colors are"),
    ('BRIGHTNESS_CONTRAST', "Brightness/Contrast", "Change the brightness and contrast"),
    ('GAMMA', "Gamma", "Lighten or darken the middle tones"),
    ('INVERT', "Invert", "Turn every color into its opposite"),
]
# For each adjustment, its shader node and the input that each property of the layer sets.
SHADER_NODES = {
    'HUE_SATURATION': (
        "ShaderNodeHueSaturation", {"hue": "Hue", "saturation": "Saturation", "value": "Value"}),
    'BRIGHTNESS_CONTRAST': ("ShaderNodeBrightContrast", {"brightness": "Bright", "contrast": "Contrast"}),
    'GAMMA': ("ShaderNodeGamma", {"gamma": "Gamma"}),
    'INVERT': ("ShaderNodeInvert", {}),
}


class PaintSystemAdjustmentLayerNode(LayerNode, Node):
    """Changes the colors of the layers below it"""
    bl_idname = "PaintSystemAdjustmentLayerNode"
    bl_label = "Adjustment"

    adjustment: EnumProperty(name="Adjustment", items=ADJUSTMENTS, update=notify_owner)
    hue: FloatProperty(
        name="Hue", description="0.5 keeps the hue", subtype='FACTOR', min=0.0, max=1.0, default=0.5,
        update=notify_owner)
    saturation: FloatProperty(
        name="Saturation", subtype='FACTOR', min=0.0, max=2.0, default=1.0, update=notify_owner)
    value: FloatProperty(name="Value", subtype='FACTOR', min=0.0, max=2.0, default=1.0, update=notify_owner)
    brightness: FloatProperty(name="Brightness", soft_min=-1.0, soft_max=1.0, update=notify_owner)
    contrast: FloatProperty(name="Contrast", soft_min=-1.0, soft_max=1.0, update=notify_owner)
    gamma: FloatProperty(name="Gamma", min=0.001, max=10.0, default=1.0, update=notify_owner)

    def draw_content(self, context, layout):
        column = layout.column(align=True)
        column.prop(self, "adjustment", text="")
        for name in SHADER_NODES[self.adjustment][1]:
            column.prop(self, name)

    def add_adjustment(self, plan, key, color, location):
        """Add the nodes that change `color`. Returns the output with the new color."""
        idname, inputs = SHADER_NODES[self.adjustment]
        values = {socket: getattr(self, name) for name, socket in inputs.items()}
        node = plan.add_node(
            f"{key}/{self.adjustment.lower()}", idname, inputs={"Color": color, **values}, location=location)
        return Output(node, "Color")


classes = (PaintSystemAdjustmentLayerNode,)
