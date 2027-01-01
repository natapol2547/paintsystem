"""The node groups that new gradient, texture and adjustment layers start with.

Each layer gets its own group, so the artist can change it. The panel shows the nodes that are not collapsed,
with a Value node as a number that has the label of the node.
"""
import bpy

from ..nodes.node_group_layer import ALPHA, COLOR, VECTOR
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan
from .apply import apply

COLUMN = 260.0

GRADIENTS = [
    ('LINEAR', "Linear", "A gradient along an arrow that you can move, turn and scale"),
    ('RADIAL', "Radial", "A gradient from the center of a sphere that you can move, turn and scale"),
    ('DISTANCE', "Distance", "A gradient that gets further away from the camera"),
]
# For each texture, its shader node and the output to color with a ramp, or None if the node has its own colors.
_TEXTURE_NODES = {
    'NOISE': ("ShaderNodeTexNoise", "Fac"),
    'VORONOI': ("ShaderNodeTexVoronoi", "Distance"),
    'WAVE': ("ShaderNodeTexWave", "Fac"),
    'MAGIC': ("ShaderNodeTexMagic", "Fac"),
    'GRADIENT': ("ShaderNodeTexGradient", "Fac"),
    'WHITE_NOISE': ("ShaderNodeTexWhiteNoise", "Value"),
    'CHECKER': ("ShaderNodeTexChecker", None),
    'BRICK': ("ShaderNodeTexBrick", None),
}
TEXTURES = [
    ('NOISE', "Noise", "Soft, cloudy noise"),
    ('VORONOI', "Voronoi", "Cells around random points"),
    ('WAVE', "Wave", "Bands or rings"),
    ('MAGIC', "Magic", "Swirling color bands"),
    ('GRADIENT', "Gradient", "A gradient across the coordinates"),
    ('WHITE_NOISE', "White Noise", "A random value at every point"),
    ('CHECKER', "Checker", "Two colors in a checkerboard"),
    ('BRICK', "Brick", "Bricks with mortar"),
]
ADJUSTMENTS = [
    ('CURVES', "Curves", "Change the brightness of each color channel with curves"),
    ('GRADIENT_MAP', "Gradient Map", "Give dark and bright colors a color from a gradient"),
]


def gradient(kind):
    if kind == 'DISTANCE':
        plan = _GroupPlan()
        position = plan.helper("ShaderNodeMapRange", "Result", {
            "Value": plan.helper("ShaderNodeCameraData", "View Distance", {}),
            "From Min": plan.setting("Start", 0.0), "From Max": plan.setting("End", 10.0)})
        return plan.group("Distance", plan.ramp(position))
    plan = _GroupPlan(VECTOR)
    if kind == 'LINEAR':
        position = plan.helper("ShaderNodeSeparateXYZ", "Z", {"Vector": plan.given(VECTOR)})
    else:
        position = plan.helper(
            "ShaderNodeVectorMath", "Value", {"Vector": plan.given(VECTOR)}, {"operation": 'LENGTH'})
    return plan.group("Gradient", plan.ramp(position))


def texture(kind):
    plan = _GroupPlan(VECTOR)
    idname, output = _TEXTURE_NODES[kind]
    mapping = plan.add("ShaderNodeMapping", {"Vector": plan.given(VECTOR)})
    node = plan.add(idname, {"Vector": Output(mapping, "Vector")})
    name = next(name for identifier, name, _description in TEXTURES if identifier == kind)
    return plan.group(name, plan.ramp(Output(node, output)) if output else LayerColor(Output(node, COLOR), 1.0))


def adjustment(kind):
    plan = _GroupPlan(COLOR)
    if kind == 'CURVES':
        curves = plan.add("ShaderNodeRGBCurve", {COLOR: plan.given(COLOR)})
        return plan.group("Curves", LayerColor(Output(curves, COLOR), None))
    return plan.group("Gradient Map", LayerColor(plan.ramp(plan.given(COLOR)).color, None))


class _GroupPlan(Plan):
    """A plan whose nodes are lined up from left to right."""

    def __init__(self, given=None):
        super().__init__()
        self._settings = {}
        if given is not None:
            self._add_group_socket(given, 'INPUT', "NodeSocketColor" if given == COLOR else "NodeSocketVector")
            self.add_node(GROUP_INPUT, "NodeGroupInput")

    def _add_group_socket(self, name, in_out, type):
        self.add_socket(f"{in_out}/{name}", name, in_out, type)

    def given(self, name):
        return Output(GROUP_INPUT, f"INPUT/{name}")

    def add(self, idname, inputs, properties=None, label=""):
        return self.add_node(
            f"{idname}/{label}", idname, label, properties=properties, inputs=inputs, location=self._place())

    def helper(self, idname, output, inputs, properties=None):
        """Add a collapsed node, which the panel does not show."""
        return Output(self.add(idname, inputs, {"hide": True, **(properties or {})}), output)

    def setting(self, name, value):
        """Add a number that the panel shows with its name."""
        node = self.add("ShaderNodeValue", {}, label=name)
        self._settings[node] = value
        return Output(node, "Value")

    def ramp(self, factor):
        node = self.add("ShaderNodeValToRGB", {"Fac": factor})
        return LayerColor(Output(node, COLOR), Output(node, ALPHA))

    def group(self, name, result):
        """Make the node group. An adjustment has no alpha of its own."""
        self._add_group_socket(COLOR, 'OUTPUT', "NodeSocketColor")
        outputs = {f"OUTPUT/{COLOR}": result.color}
        if result.alpha is not None:
            self._add_group_socket(ALPHA, 'OUTPUT', "NodeSocketFloat")
            outputs[f"OUTPUT/{ALPHA}"] = result.alpha
        self.add_node(GROUP_OUTPUT, "NodeGroupOutput", inputs=outputs, location=self._place())
        group = bpy.data.node_groups.new(name, "ShaderNodeTree")
        nodes = apply(self, group)
        for key, value in self._settings.items():
            nodes[key].outputs[0].default_value = value
        return group

    def _place(self):
        return len(self.nodes) * COLUMN, 0.0
