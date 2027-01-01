from bpy.props import EnumProperty
from bpy.types import Operator

from .. import live
from ..bake import merge
from ..material.uv import ensure_uv_map
from ..stack.read import is_adjustment, is_filter, is_paintable, source_of
from .bake import can_bake, wait_cursor
from .common import EditsLayer, current_channel, current_layer, mesh_object
from .layers import NewImage


class PAINT_SYSTEM_OT_merge_layer(EditsLayer, Operator):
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
        obj = mesh_object(context)
        try:
            merged = merge.pair(current_channel(context), current_layer(context), self.direction)
            with wait_cursor(context):
                live.finish()
                merge.merge(obj.active_material, merged, merge.uv_map_of(merged) or ensure_uv_map(obj))
        except (RuntimeError, ValueError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_SYSTEM_OT_convert_to_image(NewImage, EditsLayer, Operator):
    """Turn the active layer, or a folder with everything in it, into an image to paint on"""
    bl_idname = "paint_system.convert_to_image"
    bl_label = "Convert to Image Layer"
    bl_options = {'UNDO'}

    @classmethod
    def poll_layer(cls, context, layer):
        source = source_of(layer)
        if source is None or is_paintable(source):
            cls.poll_message_set("The layer is an image already")
            return False
        if is_filter(layer):
            return True
        if is_adjustment(layer):
            cls.poll_message_set("An adjustment layer has no paint of its own")
            return False
        return can_bake(cls, context)

    def invoke(self, context, event):
        self.set_pixels(*merge.size_of([current_layer(context)]))
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        self.draw_size(self.layout)

    def execute(self, context):
        obj = mesh_object(context)
        layer = current_layer(context)
        try:
            with wait_cursor(context):
                live.finish()
                merge.convert(
                    obj.active_material, layer, self.pixels(), merge.uv_map_of([layer]) or ensure_uv_map(obj))
        except (RuntimeError, ValueError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


classes = (PAINT_SYSTEM_OT_merge_layer, PAINT_SYSTEM_OT_convert_to_image)
