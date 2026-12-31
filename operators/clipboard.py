from bpy.types import Operator

from ..material.uv import ensure_uv_map
from ..nodes.common import RESULT
from ..stack import clipboard, edit, guides
from ..stack.read import is_base, layers, with_masks
from .common import AddsLayer, current_channel, current_layer, current_tree, mesh_object


class PAINT_SYSTEM_OT_copy_layer(Operator):
    """Copy the active layer, to paste it in another folder, channel or material"""
    bl_idname = "paint_system.copy_layer"
    bl_label = "Copy Layer"

    @classmethod
    def poll(cls, context):
        layer = current_layer(context)
        if layer is None:
            cls.poll_message_set("Select a layer")
            return False
        if is_base(layer):
            cls.poll_message_set("The Base layer comes from the material")
            return False
        return True

    def execute(self, context):
        clipboard.copy([current_layer(context)])
        return {'FINISHED'}


class PAINT_SYSTEM_OT_copy_all_layers(Operator):
    """Copy every layer of the channel, to paste them in another channel or material"""
    bl_idname = "paint_system.copy_all_layers"
    bl_label = "Copy All Layers"

    @classmethod
    def poll(cls, context):
        return bool(_layers_of(current_channel(context)))

    def execute(self, context):
        clipboard.copy(_layers_of(current_channel(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_paste_layers(AddsLayer, Operator):
    """Paste copies of the copied layers above the active one"""
    bl_idname = "paint_system.paste_layers"
    bl_label = "Paste"

    @classmethod
    def poll(cls, context):
        if not clipboard.copied_layers():
            cls.poll_message_set("Copy a layer first")
            return False
        return super().poll(context)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        _fit_to(mesh_object(context), edit.paste_layers(tree, clipboard.copied_layers()))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_paste_linked_layers(AddsLayer, Operator):
    """Show the copied layers here too. Painting on one changes both, but blending, opacity and masks can differ"""
    bl_idname = "paint_system.paste_linked_layers"
    bl_label = "Paste Linked"

    @classmethod
    def poll(cls, context):
        copied = clipboard.copied_layers()
        if not copied:
            cls.poll_message_set("Copy a layer first")
            return False
        if copied[0].id_data != current_tree(context):
            cls.poll_message_set("Linked layers have to be in the same material")
            return False
        return super().poll(context)

    def execute(self, context):
        edit.paste_layers(current_tree(context), clipboard.copied_layers(), linked=True)
        return {'FINISHED'}


def _layers_of(channel):
    return [layer for layer in layers(channel.inputs[RESULT]) if not is_base(layer)] if channel is not None else []


def _fit_to(obj, pasted):
    """Layers from another object can use a UV map that this one does not have, and gradients follow the other one."""
    for node in with_masks(pasted):
        if getattr(node, "uv_map", "") and node.uv_map not in obj.data.uv_layers:
            node.uv_map = ensure_uv_map(obj)
        guide = getattr(node, "object", None)
        if guide is not None and guides.MARK in guide:
            guide.parent = obj


classes = (
    PAINT_SYSTEM_OT_copy_layer,
    PAINT_SYSTEM_OT_copy_all_layers,
    PAINT_SYSTEM_OT_paste_layers,
    PAINT_SYSTEM_OT_paste_linked_layers,
)
