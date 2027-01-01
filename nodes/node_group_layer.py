"""A layer made by a shader node group, such as a gradient, a texture or a group the artist made.

The names of the group's sockets say what it does: the Color and Alpha outputs are what the layer shows,
a Vector input gets coordinates, and a Color input makes it change the layers below, like an adjustment.
"""
import bpy
from bpy.props import PointerProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .coordinates import HasCoordinates, add_mask
from .plan import LayerColor, Output

COLOR = "Color"
ALPHA = "Alpha"
VECTOR = "Vector"


def _is_shader_group(_layer, group):
    return group.bl_idname == "ShaderNodeTree"


class PaintSystemNodeGroupLayerNode(HasCoordinates, LayerNode, Node):
    """A layer made by a shader node group"""
    bl_idname = "PaintSystemNodeGroupLayerNode"
    bl_label = "Node Group"

    node_group: PointerProperty(
        name="Node Group", type=bpy.types.NodeTree, poll=_is_shader_group, update=notify_owner)

    def is_adjustment(self):
        return self._has_socket(COLOR, 'INPUT')

    def draw_content(self, context, layout):
        layout.prop(self, "node_group", text="")
        if self._has_socket(VECTOR, 'INPUT'):
            self.draw_coordinates(context, layout)
        for node in shown_nodes(self.node_group):
            if node.type == 'VALUE':
                layout.prop(node.outputs[0], "default_value", text=node.label or node.name)
            else:
                layout.column().template_node_inputs(node)

    def add_shader_nodes(self, plan, key, location):
        color = COLOR if self._has_socket(COLOR, 'OUTPUT') else next(iter(self._sockets('OUTPUT')), None)
        if color is None:
            return None
        node, mask = self._add_group(plan, key, {}, location)
        alpha = Output(node, ALPHA) if self._has_socket(ALPHA, 'OUTPUT') else 1.0
        return LayerColor(Output(node, color), add_mask(plan, key, alpha, mask, location))

    def add_adjustment(self, plan, key, color, location):
        node, _mask = self._add_group(plan, key, {COLOR: color}, location)
        return Output(node, COLOR)

    def _add_group(self, plan, key, inputs, location):
        mask = None
        if self._has_socket(VECTOR, 'INPUT'):
            inputs[VECTOR], mask = self.add_placement(plan, key, location)
        node = plan.add_node(
            f"{key}/group", "ShaderNodeGroup", properties={"node_tree": self.node_group}, inputs=inputs,
            location=location)
        return node, mask

    def _sockets(self, in_out):
        if self.node_group is None:
            return []
        items = self.node_group.interface.items_tree
        return [item.name for item in items if item.item_type == 'SOCKET' and item.in_out == in_out]

    def _has_socket(self, name, in_out):
        return name in self._sockets(in_out)


def shown_nodes(group):
    """The nodes whose settings the panel shows: those that are not collapsed in the Shader Editor."""
    if group is None:
        return []
    return [node for node in group.nodes if not node.hide and node.type not in {'GROUP_INPUT', 'GROUP_OUTPUT', 'FRAME'}]


classes = (PaintSystemNodeGroupLayerNode,)
