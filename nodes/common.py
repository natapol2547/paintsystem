import bpy
from bpy.props import EnumProperty, FloatProperty

from .changes import notify_owner
from .sockets import PaintSystemLayerSocket
from .tree import TREE_IDNAME

BELOW = "Below"
RESULT = "Result"


def _blend_modes():
    modes = bpy.types.ShaderNodeMix.bl_rna.properties["blend_type"].enum_items
    return [
        (mode.identifier, "Normal" if mode.identifier == 'MIX' else mode.name, mode.description, mode.value)
        for mode in modes
    ]


class PaintSystemNode:
    """Mixin for every node that belongs in a Paint System tree."""

    @classmethod
    def poll(cls, node_tree):
        return node_tree.bl_idname == TREE_IDNAME


class LayerNode(PaintSystemNode):
    """Mixin for nodes that appear as a layer in the stack."""

    blend_mode: EnumProperty(name="Blend Mode", items=_blend_modes(), default='MIX', update=notify_owner)
    opacity: FloatProperty(
        name="Opacity", subtype='FACTOR', min=0.0, max=1.0, default=1.0, update=notify_owner)

    def init(self, context):
        self.inputs.new(PaintSystemLayerSocket.bl_idname, BELOW)
        self.outputs.new(PaintSystemLayerSocket.bl_idname, RESULT)

    def draw_buttons(self, context, layout):
        self.draw_content(context, layout)
        column = layout.column(align=True)
        column.prop(self, "blend_mode", text="")
        column.prop(self, "opacity")

    def draw_content(self, context, layout):
        """Draw the settings that only this layer type has."""

    def add_shader_nodes(self, plan, key, location):
        """Add this layer's own nodes to the plan, named under `key`.

        Returns their color and alpha outputs, or None if there is nothing to show.
        """
        raise NotImplementedError
