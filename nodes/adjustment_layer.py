from bpy.props import BoolProperty, EnumProperty, FloatProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .plan import LayerColor, Output

ADJUSTMENTS = [
    ('HUE_SATURATION', "Hue/Saturation", "Shift the hue and change how strong and bright colors are"),
    ('BRIGHTNESS_CONTRAST', "Brightness/Contrast", "Change the brightness and contrast"),
    ('GAMMA', "Gamma", "Lighten or darken the middle tones"),
    ('INVERT', "Invert", "Turn every color into its opposite"),
    ('BLACK_AND_WHITE', "Black and White", "Keep only how bright each color is"),
    ('MAP_RANGE', "Map Range", "Stretch or squeeze a range of values into another one"),
    ('VECTOR_TRANSFORM', "Vector Transform", "Turn directions or positions from one space to another"),
]
SETTINGS = {
    'HUE_SATURATION': ("hue", "saturation", "value"),
    'BRIGHTNESS_CONTRAST': ("brightness", "contrast"),
    'GAMMA': ("gamma",),
    'INVERT': (),
    'BLACK_AND_WHITE': (),
    'MAP_RANGE': ("from_min", "from_max", "to_min", "to_max", "clamp"),
    'VECTOR_TRANSFORM': ("vector_type", "convert_from", "convert_to"),
}
SPACES = [
    ('WORLD', "World", "Measured from the center of the scene"),
    ('OBJECT', "Object", "Measured from the object"),
    ('CAMERA', "Camera", "Measured from the camera"),
]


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
    from_min: FloatProperty(name="From Min", update=notify_owner)
    from_max: FloatProperty(name="From Max", default=1.0, update=notify_owner)
    to_min: FloatProperty(name="To Min", update=notify_owner)
    to_max: FloatProperty(name="To Max", default=1.0, update=notify_owner)
    clamp: BoolProperty(
        name="Clamp", description="Keep the result between To Min and To Max", default=True, update=notify_owner)
    vector_type: EnumProperty(name="Type", items=[
        ('NORMAL', "Normal", "Directions that a surface faces"),
        ('VECTOR', "Vector", "Other directions"),
        ('POINT', "Point", "Positions"),
    ], update=notify_owner)
    convert_from: EnumProperty(name="From", items=SPACES, default='WORLD', update=notify_owner)
    convert_to: EnumProperty(name="To", items=SPACES, default='OBJECT', update=notify_owner)

    def is_adjustment(self):
        return True

    def draw_content(self, context, layout):
        column = layout.column(align=True)
        column.prop(self, "adjustment", text="")
        for name in SETTINGS[self.adjustment]:
            column.prop(self, name)

    def add_adjustment(self, plan, key, color, location):
        def add(idname, color_input, color_output, inputs=None, properties=None):
            node = plan.add_node(
                f"{key}/{self.adjustment.lower()}", idname, properties=properties,
                inputs={color_input: color, **(inputs or {})}, location=location)
            return LayerColor(Output(node, color_output), 1.0)

        match self.adjustment:
            case 'HUE_SATURATION':
                return add("ShaderNodeHueSaturation", "Color", "Color", {
                    "Hue": self.hue, "Saturation": self.saturation, "Value": self.value})
            case 'BRIGHTNESS_CONTRAST':
                return add("ShaderNodeBrightContrast", "Color", "Color", {
                    "Bright": self.brightness, "Contrast": self.contrast})
            case 'GAMMA':
                return add("ShaderNodeGamma", "Color", "Color", {"Gamma": self.gamma})
            case 'INVERT':
                return add("ShaderNodeInvert", "Color", "Color")
            case 'BLACK_AND_WHITE':
                return add("ShaderNodeRGBToBW", "Color", "Val")
            case 'MAP_RANGE':
                return add("ShaderNodeMapRange", "Vector", "Vector", {
                    "From_Min_FLOAT3": (self.from_min,) * 3, "From_Max_FLOAT3": (self.from_max,) * 3,
                    "To_Min_FLOAT3": (self.to_min,) * 3, "To_Max_FLOAT3": (self.to_max,) * 3,
                }, {"data_type": 'FLOAT_VECTOR', "clamp": self.clamp})
            case 'VECTOR_TRANSFORM':
                return add("ShaderNodeVectorTransform", "Vector", "Vector", properties={
                    "vector_type": self.vector_type, "convert_from": self.convert_from,
                    "convert_to": self.convert_to})


classes = (PaintSystemAdjustmentLayerNode,)
