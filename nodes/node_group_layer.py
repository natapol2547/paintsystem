"""A layer made by a shader node group, such as a gradient, a texture or a group the artist made.

The names of the group's sockets say what it does: the Color and Alpha outputs are what the layer shows,
a Vector input gets coordinates, and a Color input makes it change the layers below, like an adjustment.
"""
import bpy
from bpy.props import EnumProperty, PointerProperty, StringProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode, draw_uv_map
from .plan import LayerColor, Output

COLOR = "Color"
ALPHA = "Alpha"
VECTOR = "Vector"

COORDINATES = [
    ('UV', "UV", "Follow a UV map"),
    ('Object', "Object", "Follow the position and size of an object"),
    ('Generated', "Generated", "Fit the bounds of the mesh"),
    ('Camera', "Camera", "Face the camera"),
    ('Window', "Window", "Cover the whole view"),
    ('Reflection', "Reflection", "Follow reflections on the surface"),
]


def _is_shader_group(_layer, group):
    return group.bl_idname == "ShaderNodeTree"


class PaintSystemNodeGroupLayerNode(LayerNode, Node):
    """A layer made by a shader node group"""
    bl_idname = "PaintSystemNodeGroupLayerNode"
    bl_label = "Node Group"

    node_group: PointerProperty(
        name="Node Group", type=bpy.types.NodeTree, poll=_is_shader_group, update=notify_owner)
    coordinates: EnumProperty(name="Coordinates", items=COORDINATES, update=notify_owner)
    uv_map: StringProperty(
        name="UV Map", description="Empty uses the UV map marked for rendering", update=notify_owner)
    object: PointerProperty(
        name="Object", description="Empty uses the painted object itself", type=bpy.types.Object,
        update=notify_owner)

    def is_adjustment(self):
        return self._has_socket(COLOR, 'INPUT')

    def draw_content(self, context, layout):
        layout.prop(self, "node_group", text="")
        if self._has_socket(VECTOR, 'INPUT'):
            column = layout.column(align=True)
            column.prop(self, "coordinates", text="")
            if self.coordinates == 'UV':
                draw_uv_map(self, context, column)
            elif self.coordinates == 'Object':
                row = column.row(align=True)
                row.prop(self, "object", text="")
                row.operator("paint_system.select_guide", text="", icon='RESTRICT_SELECT_OFF')
        for node in shown_nodes(self.node_group):
            if node.type == 'VALUE':
                layout.prop(node.outputs[0], "default_value", text=node.label or node.name)
            else:
                layout.column().template_node_inputs(node)

    def add_shader_nodes(self, plan, key, location):
        color = COLOR if self._has_socket(COLOR, 'OUTPUT') else next(iter(self._sockets('OUTPUT')), None)
        if color is None:
            return None
        node = self._add_group(plan, key, {}, location)
        return LayerColor(Output(node, color), Output(node, ALPHA) if self._has_socket(ALPHA, 'OUTPUT') else 1.0)

    def add_adjustment(self, plan, key, color, location):
        return Output(self._add_group(plan, key, {COLOR: color}, location), COLOR)

    def _add_group(self, plan, key, inputs, location):
        if self._has_socket(VECTOR, 'INPUT'):
            inputs[VECTOR] = self._add_coordinates(plan, key, location)
        return plan.add_node(
            f"{key}/group", "ShaderNodeGroup", properties={"node_tree": self.node_group}, inputs=inputs,
            location=location)

    def _add_coordinates(self, plan, key, location):
        location = location[0] - 200.0, location[1] - 200.0
        if self.coordinates == 'UV':
            uv = plan.add_node(f"{key}/uv", "ShaderNodeUVMap", properties={"uv_map": self.uv_map}, location=location)
            return Output(uv, "UV")
        node = plan.add_node(
            f"{key}/coordinates", "ShaderNodeTexCoord",
            properties={"object": self.object if self.coordinates == 'Object' else None}, location=location)
        return Output(node, self.coordinates)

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
