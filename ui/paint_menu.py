"""Colors and brush settings at the cursor, while painting."""
from bl_ui.properties_paint_common import UnifiedPaintPanel
from bpy.types import Panel

from ..paint.brush import color_owner


class PAINT_SYSTEM_PT_paint_menu(Panel):
    """Choose the color, size and strength of the brush"""
    bl_label = "Paint"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'INSTANCED'}
    bl_ui_units_x = 10

    @classmethod
    def poll(cls, context):
        return context.mode == 'PAINT_TEXTURE' and context.tool_settings.image_paint.brush is not None

    def draw(self, context):
        layout = self.layout
        brush = context.tool_settings.image_paint.brush
        if brush.image_paint_capabilities.has_color:
            _draw_color(layout.column(align=True), color_owner(context))  # Blender 4.2 would draw a box over the wheel
        settings = layout.box().column(align=True)
        for name in ("size", "strength"):
            UnifiedPaintPanel.prop_unified(
                settings, context, brush, name, unified_name=f"use_unified_{name}",
                pressure_name=f"use_pressure_{name}", slider=True)


def _draw_color(layout, owner):
    picker = layout.row()
    picker.scale_y = 1.2
    picker.template_color_picker(owner, "color", value_slider=True)
    swatches = layout.row(align=True)
    swatches.prop(owner, "color", text="")
    swatches.prop(owner, "secondary_color", text="")
    swatches.operator("paint.brush_colors_flip", text="", icon='FILE_REFRESH')


classes = (PAINT_SYSTEM_PT_paint_menu,)
