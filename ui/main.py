from bpy.types import Panel

from ..material import find
from ..operators.common import current_channel, current_tree, mesh_object
from ..stack.active import active_channel
from ..stack.read import channel_outputs
from . import brush
from .icons import icon
from .menus import channel_icon


class SidebarPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Paint System"


class PAINT_SYSTEM_PT_main(SidebarPanel, Panel):
    bl_label = "Paint System"
    bl_order = 0

    def draw_header(self, context):
        self.layout.label(**icon("sunflower"))

    def draw_header_preset(self, context):
        if current_tree(context) is not None:
            self.layout.operator("paint_system.remove", text="", icon='REMOVE')

    def draw(self, context):
        layout = self.layout
        obj = mesh_object(context)
        if obj is None:
            layout.label(text="Select a mesh to paint", icon='INFO')
            return
        if current_tree(context) is not None:
            _draw_paint_buttons(layout, context)
        _draw_material(layout, obj)
        if current_tree(context) is not None:
            _draw_channels(layout, context)
        if context.mode == 'PAINT_TEXTURE':
            brush.draw_brush(layout, context)
            brush.draw_color(layout, context)


def _draw_paint_buttons(layout, context):
    row = layout.row(align=True)
    row.scale_x = row.scale_y = 1.7
    row.operator(
        "paint_system.toggle_paint_mode", text="Toggle Paint Mode", depress=context.mode == 'PAINT_TEXTURE',
        **icon("paintbrush"))
    row.operator("wm.save_mainfile", text="", **icon("save"))
    if current_channel(context) is not None:
        row = layout.row()
        row.scale_y = 1.3
        row.menu("PAINT_SYSTEM_MT_bake", text="Bake and Export")


def _draw_material(layout, obj):
    material = obj.active_material
    if material is None and not obj.material_slots:
        return
    row = layout.row(align=True)
    row.scale_x, row.scale_y = 1.5, 1.2
    row.menu("PAINT_SYSTEM_MT_material", text="" if material else "Empty Slot", icon='MATERIAL')
    if material is not None:
        row.prop(material, "name", text="")
    tree = find.paint_system_tree(material)
    users = len(find.materials_using(tree)) if tree is not None else 0
    if users > 1:
        row.operator("paint_system.make_single_user", text=str(users))


def _draw_channels(layout, context):
    tree = current_tree(context)
    active = active_channel(tree)
    header, body = layout.panel("paint_system_channels", default_closed=True)
    header.label(text="Channels", **icon("channel"))
    if active is None:
        header.menu("PAINT_SYSTEM_MT_add_channel", text="Add Channel", icon='ADD')
        return
    if body is None:
        header.menu("PAINT_SYSTEM_MT_channel", text=active.channel_name, **channel_icon(active.channel_name))
        return
    row = body.row()
    channels = row.column(align=True)
    channels.scale_y = 1.2
    for channel in channel_outputs(tree):
        channels.operator(
            "paint_system.select_channel", text=channel.channel_name, depress=channel == active,
            **channel_icon(channel.channel_name)).name = channel.name
    buttons = row.column(align=True)
    buttons.menu("PAINT_SYSTEM_MT_add_channel", text="", icon='ADD')
    buttons.operator("paint_system.remove_channel", text="", icon='REMOVE')


classes = (PAINT_SYSTEM_PT_main,)
