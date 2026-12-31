from bpy.types import Operator

from ..material.uv import ensure_uv_map
from ..nodes.common import RESULT
from ..stack import clipboard, edit
from ..stack.read import is_base, layers, with_masks
from .common import AddsLayer, current_channel, current_layer, mesh_object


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
        _use_uv_maps_of(mesh_object(context), edit.paste_layers(tree, clipboard.copied_layers()))
        return {'FINISHED'}


def _layers_of(channel):
    return [layer for layer in layers(channel.inputs[RESULT]) if not is_base(layer)] if channel is not None else []


def _use_uv_maps_of(obj, pasted):
    """Layers from another object can name a UV map that this one does not have."""
    for node in with_masks(pasted):
        if getattr(node, "uv_map", "") and node.uv_map not in obj.data.uv_layers:
            node.uv_map = ensure_uv_map(obj)


classes = (PAINT_SYSTEM_OT_copy_layer, PAINT_SYSTEM_OT_copy_all_layers, PAINT_SYSTEM_OT_paste_layers)
