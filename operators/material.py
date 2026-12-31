from bpy.props import IntProperty
from bpy.types import Operator

from ..material import find, preview, setup
from ..paint import undo
from .common import current_tree, mesh_object


class PAINT_SYSTEM_OT_remove(Operator):
    """Remove Paint System from the material and restore its original links"""
    bl_idname = "paint_system.remove"
    bl_label = "Remove Paint System"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        setup.remove(mesh_object(context).active_material)
        preview.update_view(context.scene)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_make_single_user(Operator):
    """Other materials use the same layers. Click to give this material its own copy"""
    bl_idname = "paint_system.make_single_user"
    bl_label = "Make Layers Single-User"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        tree = current_tree(context)
        return tree is not None and len(find.materials_using(tree)) > 1

    def execute(self, context):
        setup.make_single_user(mesh_object(context).active_material)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_add_surface(Operator):
    """Add a Principled BSDF to paint on. The old material output stays, but is no longer used"""
    bl_idname = "paint_system.add_surface"
    bl_label = "Add Principled BSDF"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return mesh_object(context) is not None

    def execute(self, context):
        setup.add_surface(mesh_object(context))
        undo.record_next_step()
        return {'FINISHED'}


class PAINT_SYSTEM_OT_select_material(Operator):
    """Paint the material in this slot"""
    bl_idname = "paint_system.select_material"
    bl_label = "Select Material"
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty()

    @classmethod
    def poll(cls, context):
        return mesh_object(context) is not None

    def execute(self, context):
        mesh_object(context).active_material_index = self.index
        undo.record_next_step()
        return {'FINISHED'}


classes = (
    PAINT_SYSTEM_OT_remove,
    PAINT_SYSTEM_OT_make_single_user,
    PAINT_SYSTEM_OT_add_surface,
    PAINT_SYSTEM_OT_select_material,
)
