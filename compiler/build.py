"""Turns a Paint System tree into a plan for its shader node group."""
from ..nodes.base import PaintSystemBaseNode
from ..stack.read import channel_outputs, layers
from .blend import CLEAR, add_blend
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output, Plan

COLUMN = 480.0
ROW = -600.0


def build_plan(tree):
    plan = Plan()
    plan.add_node(GROUP_INPUT, "NodeGroupInput", location=(-300.0, 0.0))
    results = {}
    width = 0.0
    for row, channel in enumerate(channel_outputs(tree)):
        key = channel.name
        color, alpha = f"{key}/color", f"{key}/alpha"
        name = channel.channel_name
        for in_out in ('OUTPUT', 'INPUT'):
            is_input = in_out == 'INPUT'
            plan.add_socket(
                _side(color, in_out), name, in_out, "NodeSocketColor",
                default=(1.0, 1.0, 1.0, 1.0) if is_input else None)
            plan.add_socket(
                _side(alpha, in_out), f"{name} Alpha", in_out, "NodeSocketFloat",
                default=1.0 if is_input else None, limits=(0.0, 1.0) if is_input else None)
        base = LayerColor(
            Output(GROUP_INPUT, _side(color, 'INPUT')), Output(GROUP_INPUT, _side(alpha, 'INPUT')))
        result, channel_width = _add_stack(plan, channel, base, row * ROW)
        width = max(width, channel_width)
        result_color, result_alpha = result or (CLEAR, 0.0)
        results[_side(color, 'OUTPUT')] = result_color
        results[_side(alpha, 'OUTPUT')] = result_alpha
    plan.add_node(GROUP_OUTPUT, "NodeGroupOutput", inputs=results, location=(width, 0.0))
    return plan


def _side(key, in_out):
    return f"{key}/{in_out.lower()}"


def _add_stack(plan, channel, base, y):
    result = None
    x = 0.0
    for node in reversed(layers(channel)):
        if node.mute:
            continue
        if isinstance(node, PaintSystemBaseNode):
            result = base
            continue
        key = f"{channel.name}/{node.name}"
        content = node.add_shader_nodes(plan, key, (x, y))
        if content is None:
            continue
        result = add_blend(
            plan, key, node.label or node.name, content, result, node.blend_mode, node.opacity,
            (x + COLUMN - 180.0, y))
        x += COLUMN + 60.0
    return result, x
