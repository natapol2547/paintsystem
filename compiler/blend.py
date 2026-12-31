"""The shader nodes that blend one layer with the ones below it."""
import bpy

from .apply import apply
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan

VERSION = 3
VERSION_KEY = "paint_system_version"

CLEAR = (0.0, 0.0, 0.0, 0.0)


def add_blend(plan, key, label, layer, below, mode, opacity, location):
    """Add the nodes that blend `layer` onto `below`, which is None at the bottom of a stack."""
    x, y = location
    blended = layer.color
    if mode != 'MIX' and below is not None:
        blended = _add_mix(plan, f"{key}/mode", label, mode, 1.0, below.color, layer.color, (x - 200.0, y))
    below_color, below_alpha = below or (CLEAR, 0.0)
    return _add_group(plan, f"{key}/blend", label, _over_group(), location, {
        "Below Color": below_color,
        "Below Alpha": below_alpha,
        "Color": layer.color,
        "Blended Color": blended,
        "Alpha": layer.alpha,
        "Opacity": opacity,
    })


def add_clipped(plan, key, label, layer, base, mode, opacity, location):
    """Add the nodes that blend `layer` onto `base` and keep the alpha of `base`."""
    x, y = location
    factor = plan.add_node(
        f"{key}/clip", "ShaderNodeMath", properties={"operation": 'MULTIPLY'},
        inputs={"Value": layer.alpha, "Value_001": opacity}, location=(x - 200.0, y - 200.0))
    color = _add_mix(
        plan, f"{key}/blend", label, mode, Output(factor, "Value"), base.color, layer.color, location)
    return LayerColor(color, base.alpha)


def add_fade(plan, key, label, inside, below, opacity, mask, location):
    """Add the nodes that go from `below` to `inside`, for a folder that passes its layers through."""
    x, y = location
    factor = opacity
    if mask is not None:
        masked = plan.add_node(
            f"{key}/masked", "ShaderNodeMath", properties={"operation": 'MULTIPLY'},
            inputs={"Value": mask, "Value_001": opacity}, location=(x - 200.0, y - 200.0))
        factor = Output(masked, "Value")
    below_color, below_alpha = below or (CLEAR, 0.0)
    return _add_group(plan, f"{key}/fade", label, _fade_group(), location, {
        "Below Color": below_color,
        "Below Alpha": below_alpha,
        "Color": inside.color,
        "Alpha": inside.alpha,
        "Factor": factor,
    })


def _add_mix(plan, key, label, mode, factor, a, b, location):
    plan.add_node(
        key, "ShaderNodeMix", label, properties={"data_type": 'RGBA', "blend_type": mode},
        inputs={"Factor_Float": factor, "A_Color": a, "B_Color": b}, location=location)
    return Output(key, "Result_Color")


def _add_group(plan, key, label, group, location, inputs):
    plan.add_node(
        key, "ShaderNodeGroup", label, properties={"node_tree": group}, inputs=inputs, location=location)
    return LayerColor(Output(key, "Result Color"), Output(key, "Result Alpha"))


def _over_group():
    return _shared_group(".Paint System Blend", _over_plan)


def _fade_group():
    return _shared_group(".Paint System Fade", _fade_plan)


def _shared_group(name, make_plan):
    group = bpy.data.node_groups.get((name, None))
    if group is None:
        group = bpy.data.node_groups.new(name, "ShaderNodeTree")
    if group.get(VERSION_KEY) != VERSION:
        apply(make_plan(), group)
        group[VERSION_KEY] = VERSION
    return group


class _GroupPlan(Plan):
    """A plan for a shared group, with short names for the nodes it needs."""

    def __init__(self, *inputs):
        super().__init__()
        for name in inputs:
            self._add_named_socket(name, 'INPUT')
        self.add_node(GROUP_INPUT, "NodeGroupInput")

    def _add_named_socket(self, name, in_out):
        self.add_socket(name, name, in_out, "NodeSocketColor" if "Color" in name else "NodeSocketFloat")

    def math(self, key, operation, a, b):
        self.add_node(
            key, "ShaderNodeMath", properties={"operation": operation},
            inputs={"Value": a, "Value_001": b}, location=self._place(-200.0))
        return Output(key, "Value")

    def clamp(self, key, value):
        # "Clamp" on a Math node makes Cycles in Blender 4 hold every image in memory at once.
        self.add_node(key, "ShaderNodeClamp", inputs={"Value": value}, location=self._place(-200.0))
        return Output(key, "Result")

    def mix(self, key, factor, a, b):
        return _add_mix(self, key, "", 'MIX', factor, a, b, self._place(100.0))

    def result(self, color, alpha):
        self._add_named_socket("Result Color", 'OUTPUT')
        self._add_named_socket("Result Alpha", 'OUTPUT')
        self.add_node(
            GROUP_OUTPUT, "NodeGroupOutput", inputs={"Result Color": color, "Result Alpha": alpha},
            location=self._place(0.0))
        return self

    def _place(self, y):
        return len(self.nodes) * 200.0, y


def given(name):
    return Output(GROUP_INPUT, name)


def _over_plan():
    """Porter-Duff "over" with straight alpha.

    The blend mode only counts where there is something below to blend with.
    """
    plan = _GroupPlan("Below Color", "Below Alpha", "Color", "Blended Color", "Alpha", "Opacity")
    alpha = plan.clamp("alpha", plan.math("scaled_alpha", 'MULTIPLY', given("Alpha"), given("Opacity")))
    uncovered = plan.math("uncovered", 'SUBTRACT', 1.0, alpha)
    remaining = plan.clamp("remaining", plan.math("scaled_below", 'MULTIPLY', given("Below Alpha"), uncovered))
    result_alpha = plan.math("result_alpha", 'ADD', alpha, remaining)
    share = plan.math("share", 'DIVIDE', alpha, result_alpha)
    color = plan.mix("color", given("Below Alpha"), given("Color"), given("Blended Color"))
    return plan.result(plan.mix("result_color", share, given("Below Color"), color), result_alpha)


def _fade_plan():
    """Linear fade between two colors with straight alpha."""
    plan = _GroupPlan("Below Color", "Below Alpha", "Color", "Alpha", "Factor")
    inside = plan.math("inside", 'MULTIPLY', given("Alpha"), given("Factor"))
    rest = plan.math("rest", 'SUBTRACT', 1.0, given("Factor"))
    outside = plan.math("outside", 'MULTIPLY', given("Below Alpha"), rest)
    alpha = plan.math("result_alpha", 'ADD', inside, outside)
    share = plan.math("share", 'DIVIDE', inside, alpha)
    return plan.result(plan.mix("result_color", share, given("Below Color"), given("Color")), alpha)
