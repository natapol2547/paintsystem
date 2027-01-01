from bpy.props import IntProperty
from bpy.types import Menu, Panel, UIList

from ..material import find, preview
from ..nodes import changes
from ..nodes.channel import STANDARD
from ..nodes.tree import PaintSystemTree
from ..operators.common import current_channel, current_tree, mesh_object
from ..stack.active import active_channel, select_channel
from .icons import icon
from .main import SidebarPanel, is_wide
from .menus import HeaderPopover


TYPE_ICONS = {'COLOR': "color_socket", 'VALUE': "float_socket", 'VECTOR': "vector_socket"}


def channel_icon(channel):
    return standard_icon(channel.paints) if channel.paints else icon(TYPE_ICONS[channel.type])


def standard_icon(name):
    return icon("vector_socket" if name == "Normal" else TYPE_ICONS[STANDARD[name].type])


class PAINT_SYSTEM_UL_channels(UIList):
    def draw_item(self, context, layout, tree, channel, _icon, active_data, active_property, index=0, flt_flag=0):
        row = layout.row(align=True)
        row.label(**channel_icon(channel))
        row.prop(channel, "name", text="", emboss=False)
        if channel.is_baked():
            row.label(text="Baked", **icon("bake"))


class PAINT_SYSTEM_PT_channels(SidebarPanel, Panel):
    bl_label = "Channels"
    bl_order = 1
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def draw_header(self, context):
        self.layout.label(**icon("channels"))

    def draw_header_preset(self, context):
        channel = current_channel(context)
        if channel is None:
            self.layout.popover("PAINT_SYSTEM_PT_channel", text="No Channel")
            return
        self.layout.popover(
            "PAINT_SYSTEM_PT_channel", text=channel.name if is_wide(context) else "",
            **channel_icon(channel))
        self.layout.operator(
            "paint_system.preview_channel", text="", depress=preview.is_on(context.object.active_material),
            **icon("channel"))

    def draw(self, context):
        layout = self.layout
        tree = current_tree(context)
        layout.enabled = tree.library is None
        box = layout.box()
        _draw_list(box, tree)
        channel = active_channel(tree)
        if channel is not None:
            _draw_settings(box, context, channel)


class PAINT_SYSTEM_PT_channel(HeaderPopover, Panel):
    """Choose, add or remove what the layers paint"""
    bl_label = "Channel"

    def draw(self, context):
        _draw_list(self.layout, current_tree(context))


class PAINT_SYSTEM_MT_add_channel(Menu):
    bl_label = "Add Channel"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        for name in find.available_channels(mesh_object(context).active_material):
            layout.operator("paint_system.add_channel", text=name, **standard_icon(name)).name = name
        layout.separator()
        layout.operator("paint_system.add_custom_channel", text="Custom...", **icon("channel"))


def _draw_list(layout, tree):
    row = layout.row()
    row.template_list(
        "PAINT_SYSTEM_UL_channels", "", tree, "channels", tree, "active_channel_index",
        rows=max(3, len(tree.channels)))
    buttons = row.column(align=True)
    buttons.operator_context = 'INVOKE_REGION_WIN'
    buttons.menu("PAINT_SYSTEM_MT_add_channel", text="", icon='ADD')
    buttons.operator("paint_system.remove_channel", text="", icon='REMOVE')
    buttons.separator()
    buttons.operator("paint_system.move_channel", text="", icon='TRIA_UP').direction = 'UP'
    buttons.operator("paint_system.move_channel", text="", icon='TRIA_DOWN').direction = 'DOWN'


def _draw_settings(layout, context, channel):
    header, body = layout.panel("paint_system_channel_settings")
    header.label(text="Channel Settings")
    if body is None:
        return
    material = context.object.active_material
    column = body.column()
    column.operator(
        "paint_system.toggle_channel_alpha", depress=channel.use_alpha,
        icon='CHECKBOX_HLT' if channel.use_alpha else 'CHECKBOX_DEHLT')
    if not find.group_node(material).outputs[channel.name].is_linked:
        column.label(text="Not linked to the shader yet", icon='INFO')
    node = find.normal_node(material, channel)
    if node is not None and node.bl_idname == "ShaderNodeNormalMap":
        column.prop(node, "space")
        if node.space == 'TANGENT':
            column.prop_search(node, "uv_map", context.object.data, "uv_layers", icon='GROUP_UVS')
    for socket in find.strength_inputs(material, channel):
        row = column.row()
        row.enabled = not socket.is_linked
        row.prop(socket, "default_value", text=socket.name)


def _get_index(tree):
    channel = active_channel(tree)
    return tree.channels.find(channel.name) if channel is not None else -1


def _set_index(tree, index):
    if 0 <= index < len(tree.channels) and tree.channels[index] != active_channel(tree):
        with changes.caused_by('PROPERTY'):
            select_channel(tree, tree.channels[index])
        preview.follow(tree)


classes = (
    PAINT_SYSTEM_UL_channels,
    PAINT_SYSTEM_PT_channels,
    PAINT_SYSTEM_PT_channel,
    PAINT_SYSTEM_MT_add_channel,
)


def register():
    # Blender's list widget needs the active row as a number: its position in tree.channels.
    PaintSystemTree.active_channel_index = IntProperty(name="Active Channel", get=_get_index, set=_set_index)


def unregister():
    del PaintSystemTree.active_channel_index
