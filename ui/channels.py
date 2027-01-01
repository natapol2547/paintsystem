from bpy.props import IntProperty
from bpy.types import Menu, Panel, UIList

from ..material import find, preview
from ..nodes import changes
from ..nodes.tree import PaintSystemTree
from ..operators.common import current_channel, current_tree, mesh_object
from ..stack.active import active_channel, select_channel
from ..stack.read import channel_outputs
from .icons import icon
from .main import SidebarPanel, is_wide
from .menus import HeaderPopover


def channel_icon(name):
    kinds = {"Color": "color_socket", "Emission": "color_socket", "Normal": "vector_socket"}
    return icon(kinds.get(name, "float_socket"))


class PAINT_SYSTEM_UL_channels(UIList):
    """Shows the nodes of a tree that are channels, in their order."""

    def filter_items(self, context, tree, property):
        search = self.filter_name.lower()
        positions = {channel.name: position for position, channel in enumerate(channel_outputs(tree))}
        others = iter(range(len(positions), len(tree.nodes)))
        flags, order = [], []
        for node in tree.nodes:
            is_shown = node.name in positions and search in node.channel_name.lower()
            flags.append(self.bitflag_filter_item if is_shown else 0)
            order.append(positions[node.name] if node.name in positions else next(others))
        return flags, order

    def draw_item(self, context, layout, tree, channel, _icon, active_data, active_property, index=0, flt_flag=0):
        row = layout.row(align=True)
        row.label(text=channel.channel_name, **channel_icon(channel.channel_name))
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
            "PAINT_SYSTEM_PT_channel", text=channel.channel_name if is_wide(context) else "",
            **channel_icon(channel.channel_name))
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
        names = find.available_channels(mesh_object(context).active_material)
        for name in names:
            self.layout.operator("paint_system.add_channel", text=name, **channel_icon(name)).name = name
        if not names:
            self.layout.label(text="Every input already has a channel")


def _draw_list(layout, tree):
    row = layout.row()
    row.template_list(
        "PAINT_SYSTEM_UL_channels", "", tree, "nodes", tree, "active_channel_index",
        rows=max(3, len(channel_outputs(tree))))
    buttons = row.column(align=True)
    buttons.operator_context = 'INVOKE_REGION_WIN'
    buttons.menu("PAINT_SYSTEM_MT_add_channel", text="", icon='ADD')
    buttons.operator("paint_system.remove_channel", text="", icon='REMOVE')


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
    node = find.normal_node(material, channel.channel_name)
    if node is not None and node.bl_idname == "ShaderNodeNormalMap":
        column.prop(node, "space")
        if node.space == 'TANGENT':
            column.prop_search(node, "uv_map", context.object.data, "uv_layers", icon='GROUP_UVS')
    for socket in find.strength_inputs(material, channel.channel_name):
        row = column.row()
        row.enabled = not socket.is_linked
        row.prop(socket, "default_value", text=socket.name)


def _get_index(tree):
    channel = active_channel(tree)
    return tree.nodes.find(channel.name) if channel is not None else -1


def _set_index(tree, index):
    if 0 <= index < len(tree.nodes) and tree.nodes[index] != active_channel(tree):
        with changes.caused_by('PROPERTY'):
            select_channel(tree, tree.nodes[index])
        preview.follow(tree)


classes = (
    PAINT_SYSTEM_UL_channels,
    PAINT_SYSTEM_PT_channels,
    PAINT_SYSTEM_PT_channel,
    PAINT_SYSTEM_MT_add_channel,
)


def register():
    # Blender's list widget needs the active row as a number: its position in tree.nodes.
    PaintSystemTree.active_channel_index = IntProperty(name="Active Channel", get=_get_index, set=_set_index)


def unregister():
    del PaintSystemTree.active_channel_index
