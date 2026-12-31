import bpy
from bpy.types import Operator

from ..paint import canvas
from .common import mesh_object


class PAINT_SYSTEM_OT_toggle_paint_mode(Operator):
    """Switch between Texture Paint and Object Mode"""
    bl_idname = "paint_system.toggle_paint_mode"
    bl_label = "Paint"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return mesh_object(context) is not None

    def execute(self, context):
        if context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
            canvas.sync()
            return {'FINISHED'}
        bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
        canvas.sync()
        _show_material(context)
        return {'FINISHED'}


def _show_material(context):
    """Strokes only show with the layers applied in Material Preview or Rendered."""
    space = context.space_data
    if space is not None and space.type == 'VIEW_3D' and space.shading.type in {'WIREFRAME', 'SOLID'}:
        space.shading.type = 'MATERIAL'


class PAINT_SYSTEM_OT_toggle_eraser(Operator):
    """Switch the brush between painting and erasing"""
    bl_idname = "paint_system.toggle_eraser"
    bl_label = "Toggle Eraser"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'PAINT_TEXTURE' and context.tool_settings.image_paint.brush is not None

    def execute(self, context):
        brush = context.tool_settings.image_paint.brush
        brush.blend = 'MIX' if brush.blend == 'ERASE_ALPHA' else 'ERASE_ALPHA'
        return {'FINISHED'}


classes = (PAINT_SYSTEM_OT_toggle_paint_mode, PAINT_SYSTEM_OT_toggle_eraser)
