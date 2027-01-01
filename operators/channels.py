from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator

from ..material import find, preview, setup
from ..nodes.channel import COLOR_SPACES, TYPES
from ..paint import undo
from ..stack import edit
from ..stack.active import active_channel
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


class PAINT_SYSTEM_OT_add_custom_channel(Operator):
    """Add an output to the group node, to use for anything in the material"""
    bl_idname = "paint_system.add_custom_channel"
    bl_label = "Custom Channel"
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name="Name", default="Custom")
    type: EnumProperty(name="Type", items=TYPES)
    color_space: EnumProperty(name="Color Space", items=COLOR_SPACES)

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop(self, "name")
        layout.prop(self, "type")
        if self.type == 'COLOR':
            layout.prop(self, "color_space")

    def execute(self, context):
        color_space = self.color_space if self.type == 'COLOR' else 'NON_COLOR'
        setup.add_custom_channel(current_tree(context), self.name, self.type, color_space)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_remove_channel(Operator):
    """Remove the active channel and all its layers"""
    bl_idname = "paint_system.remove_channel"
    bl_label = "Remove Channel"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        tree = current_tree(context)
        if tree is None or len(tree.channels) < 2:
            cls.poll_message_set("Use Remove Paint System to remove the last channel")
            return False
        return True

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        setup.remove_channel(active_channel(current_tree(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_move_channel(Operator):
    """Change the order of the channels, in the list and on the node in the material"""
    bl_idname = "paint_system.move_channel"
    bl_label = "Move Channel"
    bl_options = {'REGISTER', 'UNDO'}

    direction: EnumProperty(items=[('UP', "Up", ""), ('DOWN', "Down", "")])

    @classmethod
    def poll(cls, context):
        tree = current_tree(context)
        return tree is not None and len(tree.channels) > 1

    def execute(self, context):
        edit.move_channel(current_tree(context), current_channel(context), -1 if self.direction == 'UP' else 1)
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
    PAINT_SYSTEM_OT_add_custom_channel,
    PAINT_SYSTEM_OT_remove_channel,
    PAINT_SYSTEM_OT_move_channel,
    PAINT_SYSTEM_OT_toggle_channel_alpha,
    PAINT_SYSTEM_OT_preview_channel,
)
