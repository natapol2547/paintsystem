from contextlib import contextmanager
from pathlib import Path

import bpy
from bpy.props import BoolProperty, StringProperty
from bpy.types import Operator

from .. import bake
from ..material.uv import ensure_uv_map
from ..stack import images
from ..stack.read import channel_outputs
from .common import current_channel, current_tree, mesh_object
from .layers import SIZES, NewImage


def baked_channels(tree):
    return [channel for channel in channel_outputs(tree) if channel.bake_image is not None]


def can_bake(cls, context):
    """The part of poll that every operator that bakes shares."""
    if context.mode == 'EDIT_MESH':
        cls.poll_message_set("Leave Edit Mode first")
        return False
    if "cycles" not in context.preferences.addons:
        cls.poll_message_set("Baking needs the Cycles Render Engine add-on")
        return False
    return True


@contextmanager
def wait_cursor(context):
    context.window.cursor_modal_set('WAIT')
    try:
        yield
    finally:
        context.window.cursor_modal_restore()


class BakesChannels(NewImage):
    """For operators that bake. They start with the size and UV map of the last bake."""
    bl_options = {'UNDO'}

    uv_map: StringProperty(name="UV Map", description="Empty uses the active one, or unwraps the mesh if it has none")

    @classmethod
    def poll(cls, context):
        if current_channel(context) is None:
            cls.poll_message_set("Add a layer first")
            return False
        return can_bake(cls, context)

    def invoke(self, context, event):
        channel = current_channel(context)
        active = mesh_object(context).data.uv_layers.active
        self.uv_map = channel.bake_uv_map or (active.name if active is not None else "")
        if channel.bake_image is not None:
            self.width, self.height = channel.bake_image.size
            size = str(self.width)
            self.size = size if self.width == self.height and size in {item[0] for item in SIZES} else 'CUSTOM'
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        self.draw_size(self.layout)
        self.layout.prop_search(self, "uv_map", mesh_object(context).data, "uv_layers", icon='GROUP_UVS')

    def execute(self, context):
        obj = mesh_object(context)
        uv_map = self.uv_map or ensure_uv_map(obj)
        try:
            with wait_cursor(context):
                for channel in self.channels(context):
                    bake.bake_channel(obj.active_material, channel, self.pixels(), uv_map)
        except (RuntimeError, ValueError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class PAINT_SYSTEM_OT_bake_channel(BakesChannels, Operator):
    """Turn the layers of the active channel into one image. The layers are kept"""
    bl_idname = "paint_system.bake_channel"
    bl_label = "Bake Channel"

    def channels(self, context):
        return [current_channel(context)]


class PAINT_SYSTEM_OT_bake_all_channels(BakesChannels, Operator):
    """Turn the layers of every channel into one image per channel. The layers are kept"""
    bl_idname = "paint_system.bake_all_channels"
    bl_label = "Bake All Channels"

    def channels(self, context):
        return channel_outputs(current_tree(context))


class NeedsBake:
    """For operators that use the baked image of the active channel."""

    @classmethod
    def poll(cls, context):
        channel = current_channel(context)
        if channel is None or channel.bake_image is None:
            cls.poll_message_set("Bake the channel first")
            return False
        return True


class PAINT_SYSTEM_OT_remove_bake(NeedsBake, Operator):
    """Delete the baked image and show the layers"""
    bl_idname = "paint_system.remove_bake"
    bl_label = "Delete Baked Image"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        bake.remove_bake(current_channel(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_export_bake(NeedsBake, Operator):
    """Save a copy of the baked image of the active channel"""
    bl_idname = "paint_system.export_bake"
    bl_label = "Export Baked Image"

    def execute(self, context):
        with context.temp_override(edit_image=current_channel(context).bake_image):
            bpy.ops.image.save_as('INVOKE_DEFAULT', copy=True)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_export_all_bakes(Operator):
    """Save a copy of every baked image to a folder. Files with the same name are replaced"""
    bl_idname = "paint_system.export_all_bakes"
    bl_label = "Export All Channels"

    directory: StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        tree = current_tree(context)
        if tree is None or not baked_channels(tree):
            cls.poll_message_set("Bake a channel first")
            return False
        return True

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def draw(self, context):
        column = self.layout.column(align=True)
        column.label(text="Files to save:")
        for channel in baked_channels(current_tree(context)):
            column.label(text=_file_name(channel.bake_image), icon='IMAGE_DATA')

    def execute(self, context):
        folder = Path(bpy.path.abspath(self.directory))
        channels = baked_channels(current_tree(context))
        try:
            for channel in channels:
                images.export(channel.bake_image, folder / _file_name(channel.bake_image))
        except RuntimeError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f"Saved {len(channels)} image{'s' if len(channels) > 1 else ''} to {folder}")
        return {'FINISHED'}


def _file_name(image):
    return f"{bpy.path.clean_name(image.name)}.png"


classes = (
    PAINT_SYSTEM_OT_bake_channel,
    PAINT_SYSTEM_OT_bake_all_channels,
    PAINT_SYSTEM_OT_remove_bake,
    PAINT_SYSTEM_OT_export_bake,
    PAINT_SYSTEM_OT_export_all_bakes,
)
