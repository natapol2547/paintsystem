from bpy.props import EnumProperty
from bpy.types import Operator

from ..bake import merge
from ..material.uv import ensure_uv_map
from ..stack.read import is_folder
from .bake import can_bake, wait_cursor
from .common import EditsLayer, current_channel, current_layer, mesh_object


class MergesLayers(EditsLayer):
    """For operators that turn layers into one image layer."""

    def merge(self, context, merged):
        problem = merge.problem(merged) if merged is not None else "There is no layer to merge with"
        if problem is not None:
            self.report({'ERROR'}, problem)
            return {'CANCELLED'}
        obj = mesh_object(context)
        try:
            with wait_cursor(context):
                merge.merge(obj.active_material, merged, merge.uv_map_of(merged) or ensure_uv_map(obj))
        except (RuntimeError, ValueError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_SYSTEM_OT_merge_layer(MergesLayers, Operator):
    """Merge the active layer with the one next to it into one image"""
    bl_idname = "paint_system.merge_layer"
    bl_label = "Merge Layer"

    direction: EnumProperty(items=[
        ('UP', "Up", "Merge with the layer above"),
        ('DOWN', "Down", "Merge with the layer below"),
    ])

    @classmethod
    def poll_layer(cls, context, layer):
        return can_bake(cls, context)

    def execute(self, context):
        return self.merge(context, merge.pair(current_channel(context), current_layer(context), self.direction))


class PAINT_SYSTEM_OT_merge_folder(MergesLayers, Operator):
    """Turn the active folder and everything in it into one image layer"""
    bl_idname = "paint_system.merge_folder"
    bl_label = "Merge Folder"

    @classmethod
    def poll_layer(cls, context, layer):
        if not is_folder(layer):
            cls.poll_message_set("Select a folder")
            return False
        return can_bake(cls, context)

    def execute(self, context):
        return self.merge(context, [current_layer(context)])


classes = (PAINT_SYSTEM_OT_merge_layer, PAINT_SYSTEM_OT_merge_folder)
