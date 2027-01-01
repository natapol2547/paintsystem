from bpy.props import StringProperty
from bpy.types import Operator

from ..material import find, preview, setup
from ..paint import undo
from ..stack.active import active_channel, select_channel
from ..stack.read import channel_outputs
from .common import current_channel, current_tree, mesh_object


class PAINT_SYSTEM_OT_add_channel(Operator):
    """Paint another input of the material"""
    bl_idname = "paint_system.add_channel"
    bl_label = "Add Channel"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty()

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def execute(self, context):
        material = mesh_object(context).active_material
        if self.name not in find.available_channels(material):
            self.report({'ERROR'}, f'The material has no free "{self.name}" input')
            return {'CANCELLED'}
        setup.add_channel(current_tree(context), self.name)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_remove_channel(Operator):
    """Remove the active channel and all its layers"""
    bl_idname = "paint_system.remove_channel"
    bl_label = "Remove Channel"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        tree = current_tree(context)
        if tree is None or len(channel_outputs(tree)) < 2:
            cls.poll_message_set("Use Remove Paint System to remove the last channel")
            return False
        return True

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        setup.remove_channel(active_channel(current_tree(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_select_channel(Operator):
    """Show the layers of this channel"""
    bl_idname = "paint_system.select_channel"
    bl_label = "Select Channel"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Channel", description="Name of its Channel Output node")

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def execute(self, context):
        tree = current_tree(context)
        channel = tree.nodes.get(self.name)
        if channel is None:
            return {'CANCELLED'}
        select_channel(tree, channel)
        preview.follow(tree)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_toggle_channel_alpha(Operator):
    """Give the group node an output for where this channel has paint. For Color, it makes the material see-through"""
    bl_idname = "paint_system.toggle_channel_alpha"
    bl_label = "Alpha Output"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return current_channel(context) is not None

    def execute(self, context):
        channel = current_channel(context)
        setup.set_alpha(channel, not channel.use_alpha)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_preview_channel(Operator):
    """Show only this channel on the model, without lights"""
    bl_idname = "paint_system.preview_channel"
    bl_label = "Preview Channel"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return current_channel(context) is not None

    def execute(self, context):
        material = mesh_object(context).active_material
        if preview.is_on(material):
            preview.hide(material)
        else:
            preview.show(material, current_channel(context))
            space = context.space_data
            if space is not None and space.type == 'VIEW_3D' and space.shading.type not in {'MATERIAL', 'RENDERED'}:
                space.shading.type = 'MATERIAL'
        preview.update_view(context.scene)
        undo.record_next_step()
        return {'FINISHED'}


classes = (
    PAINT_SYSTEM_OT_add_channel,
    PAINT_SYSTEM_OT_remove_channel,
    PAINT_SYSTEM_OT_select_channel,
    PAINT_SYSTEM_OT_toggle_channel_alpha,
    PAINT_SYSTEM_OT_preview_channel,
)
