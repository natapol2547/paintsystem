"""The node group that puts one layer over the ones below it."""
import bpy

from .apply import apply
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan

NAME = ".Paint System Blend"
VERSION = 2
VERSION_KEY = "paint_system_version"

CLEAR = (0.0, 0.0, 0.0, 0.0)


def blend_group():
    group = bpy.data.node_groups.get((NAME, None))
    if group is None:
        group = bpy.data.node_groups.new(NAME, "ShaderNodeTree")
    if group.get(VERSION_KEY) != VERSION:
        apply(_plan(), group)
        group[VERSION_KEY] = VERSION
    return group


def add_blend(plan, key, label, layer, below, mode, opacity, location):
    """Add the nodes that blend `layer` onto `below`, which is None at the bottom of a stack."""
    blended = layer.color
    if mode != 'MIX' and below is not None:
        x, y = location
        mixed = plan.add_node(
            f"{key}/mode", "ShaderNodeMix",
            properties={"data_type": 'RGBA', "blend_type": mode},
            inputs={"Factor_Float": 1.0, "A_Color": below.color, "B_Color": layer.color},
            location=(x - 200.0, y))
        blended = Output(mixed, "Result_Color")
    below_color, below_alpha = below or (CLEAR, 0.0)
    node = plan.add_node(
        f"{key}/blend", "ShaderNodeGroup", label,
        properties={"node_tree": blend_group()},
        inputs={
            "Below Color": below_color,
            "Below Alpha": below_alpha,
            "Color": layer.color,
            "Blended Color": blended,
            "Alpha": layer.alpha,
            "Opacity": opacity,
        },
        location=location)
    return LayerColor(Output(node, "Result Color"), Output(node, "Result Alpha"))


def _plan():
    """Porter-Duff "over" with straight alpha.

    The blend mode only counts where there is something below to blend with.
    """
    plan = Plan()
    for name in ("Below Color", "Below Alpha", "Color", "Blended Color", "Alpha", "Opacity"):
        plan.add_socket(name, name, 'INPUT', "NodeSocketColor" if "Color" in name else "NodeSocketFloat")
    plan.add_socket("Result Color", "Result Color", 'OUTPUT', "NodeSocketColor")
    plan.add_socket("Result Alpha", "Result Alpha", 'OUTPUT', "NodeSocketFloat")
    plan.add_node(GROUP_INPUT, "NodeGroupInput")

    def given(name):
        return Output(GROUP_INPUT, name)

    def math(key, operation, a, b, column):
        plan.add_node(
            key, "ShaderNodeMath", properties={"operation": operation},
            inputs={"Value": a, "Value_001": b}, location=(column * 200.0, -200.0))
        return Output(key, "Value")

    def clamp(key, value, column):
        # "Clamp" on a Math node makes Cycles in Blender 4 hold every image in memory at once.
        plan.add_node(key, "ShaderNodeClamp", inputs={"Value": value}, location=(column * 200.0, -200.0))
        return Output(key, "Result")

    def mix(key, factor, a, b, column):
        plan.add_node(
            key, "ShaderNodeMix", properties={"data_type": 'RGBA'},
            inputs={"Factor_Float": factor, "A_Color": a, "B_Color": b}, location=(column * 200.0, 100.0))
        return Output(key, "Result_Color")

    alpha = clamp("alpha", math("scaled_alpha", 'MULTIPLY', given("Alpha"), given("Opacity"), 1), 2)
    uncovered = math("uncovered", 'SUBTRACT', 1.0, alpha, 3)
    remaining = clamp("remaining", math("scaled_below", 'MULTIPLY', given("Below Alpha"), uncovered, 4), 5)
    result_alpha = math("result_alpha", 'ADD', alpha, remaining, 6)
    share = math("share", 'DIVIDE', alpha, result_alpha, 7)
    color = mix("color", given("Below Alpha"), given("Color"), given("Blended Color"), 1)
    result_color = mix("result_color", share, given("Below Color"), color, 8)
    plan.add_node(
        GROUP_OUTPUT, "NodeGroupOutput",
        inputs={"Result Color": result_color, "Result Alpha": result_alpha}, location=(1800.0, 0.0))
    return plan
