import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty

from .changes import notify_owner
from .sockets import PaintSystemLayerSocket, PaintSystemMaskSocket
from .tree import TREE_IDNAME

BELOW = "Below"
MASK = "Mask"
RESULT = "Result"
LAYER = "Layer"  # a layer alone, before it is blended onto what is below


def choices_of(node_type, name):
    """The items of a setting that Blender has on a shader node."""
    items = node_type.bl_rna.properties[name].enum_items
    return [(item.identifier, item.name, item.description, item.value) for item in items]


def blend_modes():
    modes = choices_of(bpy.types.ShaderNodeMix, "blend_type")
    return [(mode, "Normal" if mode == 'MIX' else name, *rest) for mode, name, *rest in modes]


def draw_image(node, context, layout):
    """Draw the image of a layer or mask, and the UV map it follows."""
    layout.template_ID(node, "image", new="image.new", open="image.open")
    draw_uv_map(node, context, layout)


def draw_uv_map(node, context, layout):
    obj = context.object
    if obj is not None and obj.type == 'MESH':
        layout.prop_search(node, "uv_map", obj.data, "uv_layers", icon='GROUP_UVS')
    else:
        layout.prop(node, "uv_map", icon='GROUP_UVS')


class PaintSystemNode:
    """Mixin for every node that belongs in a Paint System tree."""

    @classmethod
    def poll(cls, node_tree):
        return node_tree.bl_idname == TREE_IDNAME


class LayerNode(PaintSystemNode):
    """Mixin for nodes that appear as a layer in the stack."""
    bl_width_default = 220.0

    blend_mode: EnumProperty(name="Blend Mode", items=blend_modes(), default='MIX', update=notify_owner)
    opacity: FloatProperty(
        name="Opacity", subtype='FACTOR', min=0.0, max=1.0, default=1.0, update=notify_owner)
    clip: BoolProperty(
        name="Clip to Layer Below", description="Show this layer only where the layer below it is visible",
        update=notify_owner)
    lock: BoolProperty(
        name="Lock Layer", description="Protect the layer from painting and changes", update=notify_owner)

    can_be_linked = True

    def init(self, context):
        self.inputs.new(PaintSystemLayerSocket.bl_idname, BELOW)
        self.inputs.new(PaintSystemMaskSocket.bl_idname, MASK)
        self.outputs.new(PaintSystemLayerSocket.bl_idname, RESULT)
        if self.can_be_linked:
            self.outputs.new(PaintSystemLayerSocket.bl_idname, LAYER)

    def draw_buttons(self, context, layout):
        from ..ui.layer_settings import draw_node  # imports the nodes itself
        draw_node(layout, context, self)

    def is_adjustment(self):
        """Whether the layer changes the color below it instead of having its own."""
        return False

    def has_mapping(self):
        """Whether the layer lies on coordinates that can be chosen. Those that do have `HasCoordinates`."""
        return False

    def draw_content(self, context, layout):
        """Draw the settings that only this layer type has."""

    def add_shader_nodes(self, plan, key, location):
        """Add this layer's own nodes to the plan, named under `key`.

        Returns their color and alpha outputs, or None if there is nothing to show.
        """
        raise NotImplementedError

    def add_adjustment(self, plan, key, color, location):
        """The same for an adjustment, which changes `color`. Its alpha is how much of the new color shows."""
        raise NotImplementedError
