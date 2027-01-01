import bpy
from bpy.props import EnumProperty, IntProperty
from bpy.types import Operator

from .. import live
from ..paint import quick_edit
from ..stack import images
from .bake import wait_cursor
from .common import EditsImage, canvas, current_tree

PICTURES = [
    ('IMAGE', "Image", "The image of the active layer or mask"),
    ('VIEW', "View", "The active channel as the 3D View shows it, without lights"),
]


class PAINT_SYSTEM_OT_quick_edit(EditsImage, Operator):
    """Open a copy of the active image, or a picture of the view, in the image editor from Blender's preferences"""
    bl_idname = "paint_system.quick_edit"
    bl_label = "Edit in Image Editor"
    bl_options = {'UNDO'}  # without the panel of the last operator, which would open the program again

    picture: EnumProperty(name="Picture", items=PICTURES)
    size: IntProperty(
        name="Size", description="Of the longer side", default=2048, min=512, max=16384, subtype='PIXEL')

    @classmethod
    def poll_layer(cls, context, layer):
        if not bpy.data.filepath:
            cls.poll_message_set("Save the .blend first. The picture goes into a folder next to it")
            return False
        return super().poll_layer(context, layer)

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300, confirm_text="Open")

    def draw(self, context):
        layout = self.layout
        layout.row().prop(self, "picture", expand=True)
        if self.picture == 'VIEW':
            layout.prop(self, "size")
            layout.label(text="Only what you change goes on the layer", icon='INFO')
        program = layout.row()
        program.alert = not context.preferences.filepaths.image_editor
        program.prop(context.preferences.filepaths, "image_editor", text="Program")

    def execute(self, context):
        if not context.preferences.filepaths.image_editor:
            self.report({'ERROR'}, "Choose the program to edit images with")
            return {'CANCELLED'}
        try:
            with wait_cursor(context):
                if self.picture == 'IMAGE':
                    quick_edit.send(canvas(context).image)
                else:
                    live.finish()  # or the picture could show a preview
                    quick_edit.send_view(context, current_tree(context), self.size)
        except (OSError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_SYSTEM_OT_load_image_edit(EditsImage, Operator):
    """Replace the image with what the image editor saved"""
    bl_idname = "paint_system.load_image_edit"
    bl_label = "Load Image"

    @classmethod
    def poll_layer(cls, context, layer):
        return super().poll_layer(context, layer) and quick_edit.FILE in canvas(context).image

    def execute(self, context):
        target = canvas(context)
        try:
            pixels = quick_edit.load(target.image)
        except RuntimeError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        if target.lock_alpha:
            before = images.read(target.image)
            if before.shape != pixels.shape:
                self.report({'ERROR'}, "The size has changed. Turn off Lock Alpha to load it")
                return {'CANCELLED'}
            pixels[..., 3] = before[..., 3]
        images.rewrite(target.image, pixels)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_load_view_edit(EditsImage, Operator):
    """Paint what you changed in the picture of the view onto the active layer or mask"""
    bl_idname = "paint_system.load_view_edit"
    bl_label = "Load View"
    bl_options = {'REGISTER'}  # Blender records it as a stroke

    @classmethod
    def poll_layer(cls, context, layer):
        if context.mode != 'PAINT_TEXTURE':
            cls.poll_message_set("Start painting first")
            return False
        if canvas(context).lock_alpha:  # Blender does not respect it here
            cls.poll_message_set("The alpha of the layer is locked")
            return False
        return super().poll_layer(context, layer) and context.scene.get(quick_edit.VIEW) is not None

    def execute(self, context):
        view = context.scene[quick_edit.VIEW]
        try:
            pixels = quick_edit.load(view)
            if pixels.shape[1::-1] != tuple(view.size):
                self.report({'ERROR'}, "The picture of the view needs to keep its size of {} x {}".format(*view.size))
                return {'CANCELLED'}
            quick_edit.project(view, pixels)
        except RuntimeError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_SYSTEM_OT_end_edit(Operator):
    """Stop waiting for the edited picture. Its file stays where it is"""
    bl_idname = "paint_system.end_edit"
    bl_label = "End Edit"
    bl_options = {'REGISTER', 'UNDO'}

    picture: EnumProperty(name="Picture", items=PICTURES)

    def execute(self, context):
        if self.picture == 'IMAGE':
            canvas(context).image.pop(quick_edit.FILE, None)
        else:
            quick_edit.forget_view(context.scene)
        return {'FINISHED'}


classes = (
    PAINT_SYSTEM_OT_quick_edit,
    PAINT_SYSTEM_OT_load_image_edit,
    PAINT_SYSTEM_OT_load_view_edit,
    PAINT_SYSTEM_OT_end_edit,
)
