from bl_ui.properties_paint_common import UnifiedPaintPanel
from bpy.types import Panel

from ..material import find
from ..operators.common import current_channel, current_tree, mesh_object
from . import brush
from .icons import icon


class SidebarPanel:
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Paint System"


class PAINT_SYSTEM_PT_main(SidebarPanel, Panel):
    bl_label = ""
    bl_order = 0

    def draw_header(self, context):
        row = self.layout.row(align=True)
        row.label(**icon("sunflower"))
        obj = mesh_object(context)
        if obj is None or not obj.material_slots:
            row.label(text="Paint System")
        else:
            _draw_material(row, context, obj.active_material)

    def draw_header_preset(self, context):
        if current_channel(context) is not None:
            self.layout.menu("PAINT_SYSTEM_MT_bake", text="", icon='EXPORT')

    def draw(self, context):
        layout = self.layout
        if mesh_object(context) is None:
            layout.label(text="Select a mesh to paint", icon='INFO')
            return
        _draw_paint_buttons(layout, context)
        if UnifiedPaintPanel.get_brush_mode(context) == 'PAINT_TEXTURE':  # not with tools such as Annotate
            brush.draw_brush(layout, context)
            brush.draw_color(layout, context)


def width_in_units(context):
    """How many square buttons fit next to each other in the sidebar."""
    return context.region.width / (20.0 * context.preferences.system.ui_scale)


def is_wide(context):
    return width_in_units(context) > 12.0


def _draw_material(row, context, material):
    name = material.name if material is not None else "Empty Slot"
    tree = find.paint_system_tree(material)
    users = len(find.materials_using(tree)) if tree is not None else 0
    button = row.row(align=True)
    room = width_in_units(context) - (8.0 if users > 1 else 7.0)
    if len(name) * 0.3 + 1.5 > room:  # a longer button would cover the bake button
        button.ui_units_x = room
    button.popover("PAINT_SYSTEM_PT_material", text=name)
    if users > 1:
        row.operator("paint_system.make_single_user", text=str(users))


def _draw_paint_buttons(layout, context):
    is_painting = context.mode == 'PAINT_TEXTURE'
    row = layout.row(align=True)
    row.scale_x = row.scale_y = 1.7
    paint = row.row(align=True)
    paint.enabled = is_painting or current_tree(context) is not None
    paint.operator(
        "paint_system.toggle_paint_mode", text="Exit Paint Mode" if is_painting else "Start Painting",
        depress=is_painting, **icon("paintbrush"))
    row.operator("wm.save_mainfile", text="", **icon("save"))


classes = (PAINT_SYSTEM_PT_main,)
