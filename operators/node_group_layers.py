import bpy
from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator

from ..compiler import presets
from ..material.uv import ensure_uv_map
from ..nodes.node_group_layer import PaintSystemNodeGroupLayerNode
from ..stack import edit, guides
from ..stack.read import source_of
from .common import AddsLayer, current_layer, mesh_object
from .layers import next_name


class PAINT_SYSTEM_OT_new_gradient_layer(AddsLayer, Operator):
    """Add a gradient along an arrow, from the center of a sphere or away from the camera"""
    bl_idname = "paint_system.new_gradient_layer"
    bl_label = "Gradient"

    gradient: EnumProperty(name="Gradient", items=presets.GRADIENTS)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        obj = mesh_object(context)
        name = next_name(tree, "Gradient")
        settings = {"node_group": presets.gradient(self.gradient)}
        if self.gradient != 'DISTANCE':
            settings.update(coordinates='Object', object=guides.new(f"{obj.name} {name}", obj, self.gradient))
        edit.add_layer(tree, PaintSystemNodeGroupLayerNode.bl_idname, name, **settings)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_texture_layer(AddsLayer, Operator):
    """Add a layer with a generated pattern"""
    bl_idname = "paint_system.new_texture_layer"
    bl_label = "Texture"

    texture: EnumProperty(name="Texture", items=presets.TEXTURES)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        name = next(name for identifier, name, _description in presets.TEXTURES if identifier == self.texture)
        edit.add_layer(
            tree, PaintSystemNodeGroupLayerNode.bl_idname, next_name(tree, name),
            node_group=presets.texture(self.texture),
            uv_map=ensure_uv_map(mesh_object(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_node_group_layer(AddsLayer, Operator):
    """Add a layer from a shader node group with a Color output"""
    bl_idname = "paint_system.new_node_group_layer"
    bl_label = "Node Group"

    node_group: StringProperty(name="Node Group")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        self.layout.prop_search(self, "node_group", bpy.data, "node_groups")

    def execute(self, context):
        group = bpy.data.node_groups.get(self.node_group)
        if group is None or group.bl_idname != "ShaderNodeTree":
            self.report({'ERROR'}, "Choose a shader node group")
            return {'CANCELLED'}
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        edit.add_layer(
            tree, PaintSystemNodeGroupLayerNode.bl_idname, next_name(tree, group.name), node_group=group,
            uv_map=ensure_uv_map(mesh_object(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_select_guide(Operator):
    """Select the object that places this layer, so you can move, turn and scale it"""
    bl_idname = "paint_system.select_guide"
    bl_label = "Select Guide"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return _guide(context) is not None

    def execute(self, context):
        guide = _guide(context)
        guides.show(guide, context.object)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        guide.hide_set(False)
        # The mesh stays the active object, so the panel keeps showing its layers.
        for obj in context.view_layer.objects:
            obj.select_set(obj == guide)
        return {'FINISHED'}


def _guide(context):
    """Of the node that the button is on, or else of the active layer."""
    layer = getattr(context, "node", None) or current_layer(context)
    return getattr(source_of(layer), "object", None) if layer is not None else None


classes = (
    PAINT_SYSTEM_OT_new_gradient_layer,
    PAINT_SYSTEM_OT_new_texture_layer,
    PAINT_SYSTEM_OT_new_node_group_layer,
    PAINT_SYSTEM_OT_select_guide,
)
