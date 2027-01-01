from bpy.props import FloatProperty, FloatVectorProperty, IntProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .plan import LayerColor, Output


def _amount(name):
    return FloatProperty(
        name=name, description=f"How far the {name.lower()} can be from that of the color", subtype='FACTOR',
        min=0.0, soft_max=1.0, max=10.0, default=1.0, update=notify_owner)


class PaintSystemRandomColorLayerNode(LayerNode, Node):
    """A layer with another color on each object that uses the material"""
    bl_idname = "PaintSystemRandomColorLayerNode"
    bl_label = "Random Color"

    color: FloatVectorProperty(
        name="Color", description="The color that the random ones are around", subtype='COLOR', size=4,
        min=0.0, max=1.0, default=(0.5, 0.25, 0.25, 1.0), update=notify_owner)
    hue: _amount("Hue")
    saturation: _amount("Saturation")
    value: _amount("Value")
    seed: IntProperty(name="Seed", description="Change it to get other colors", update=notify_owner)

    def draw_content(self, context, layout):
        column = layout.column()
        column.prop(self, "color")
        amounts = column.column(align=True)
        for name in ("hue", "saturation", "value"):
            amounts.prop(self, name)
        column.prop(self, "seed")

    def add_shader_nodes(self, plan, key, location):
        x, y = location

        def add(name, idname, inputs=None, **properties):
            nonlocal x
            x += 180.0
            return plan.add_node(
                f"{key}/{name}", idname, properties=properties, inputs=inputs, location=(x - 1000.0, y - 200.0))

        random = add("object", "ShaderNodeObjectInfo")
        seeded = add("seed", "ShaderNodeMath", {"Value": Output(random, "Random"), "Value_001": float(self.seed)})
        noise = add("noise", "ShaderNodeTexWhiteNoise", {"W": Output(seeded, "Value")}, noise_dimensions='1D')
        # Turns the noise, from 0 to 1, into a shift to both sides of what changes nothing.
        reach = 0.5 * self.hue, self.saturation, self.value
        shift = add("shift", "ShaderNodeVectorMath", {
            "Vector": Output(noise, "Color"), "Vector_001": tuple(2.0 * side for side in reach),
            "Vector_002": (0.5 - reach[0], 1.0 - reach[1], 1.0 - reach[2])}, operation='MULTIPLY_ADD')
        parts = add("parts", "ShaderNodeSeparateXYZ", {"Vector": Output(shift, "Vector")})
        color = plan.add_node(f"{key}/color", "ShaderNodeHueSaturation", inputs={
            "Color": tuple(self.color), "Hue": Output(parts, "X"), "Saturation": Output(parts, "Y"),
            "Value": Output(parts, "Z")}, location=location)
        return LayerColor(Output(color, "Color"), 1.0)


classes = (PaintSystemRandomColorLayerNode,)
