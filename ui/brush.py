"""Blender's own brush and color settings, inside the main panel."""
from bl_ui.properties_paint_common import BrushAssetShelf, UnifiedPaintPanel, brush_settings

from . import color_window
from .icons import icon


def draw_brush(layout, context):
    settings = context.tool_settings.image_paint
    header, body = layout.panel("paint_system_brush", default_closed=True)
    header.label(text="Brush", **icon("brush"))
    if body is None:
        return
    if hasattr(BrushAssetShelf, "draw_popup_selector"):
        BrushAssetShelf.draw_popup_selector(body, context, settings.brush)
    else:  # Blender 4.2 has no brush assets
        body.template_ID_preview(settings, "brush", new="brush.add", rows=3, cols=8)
    if settings.brush is None:
        return
    column = body.box().column(align=True)
    brush_settings(column, context, settings.brush)
    header, advanced = column.panel("paint_system_brush_advanced", default_closed=True)
    header.label(text="Advanced Settings")
    if advanced is not None:
        advanced.prop(settings, "use_occlude", text="Occlude Faces")
        advanced.prop(settings, "use_backface_culling")
        advanced.prop(settings, "use_normal_falloff")
        advanced.prop(settings, "normal_angle", text="Falloff Angle")


def draw_color(layout, context):
    settings = context.tool_settings.image_paint
    brush = settings.brush
    if brush is None or not brush.image_paint_capabilities.has_color:
        return
    header, body = layout.panel("paint_system_color", default_closed=False)
    header.label(text="Color", **icon("color"))
    swatches = header.row(align=True)
    pair = swatches.row(align=True)
    pair.ui_units_x = 3.0
    UnifiedPaintPanel.prop_unified_color(pair, context, brush, "color", text="")
    UnifiedPaintPanel.prop_unified_color(pair, context, brush, "secondary_color", text="")
    swatches.operator("paint.brush_colors_flip", text="", icon='FILE_REFRESH')
    color_window.draw_toggle(header, context)
    if body is None:
        return
    UnifiedPaintPanel.prop_unified_color_picker(body.row(), context, brush, "color", value_slider=True)
    header, history = body.panel("paint_system_color_history", default_closed=True)
    header.label(text="Color History")
    if history is not None:
        if context.scene.paint_system_color_history is not None:
            history.template_palette(context.scene, "paint_system_color_history")
        else:
            history.label(text="No colors yet")
    header, palette = body.panel("paint_system_palette", default_closed=True)
    header.label(text="Color Palette")
    if palette is not None:
        palette.template_ID(settings, "palette", new="palette.new")
        if settings.palette is not None:
            palette.template_palette(settings, "palette")
