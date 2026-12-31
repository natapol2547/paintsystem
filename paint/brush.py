"""The brush color, which Blender keeps in different places."""
from mathutils import Color


def color(context):
    """The color of the brush as it looks on screen, which is also how 8-bit images store it."""
    settings = context.tool_settings.image_paint
    shared = getattr(settings, "unified_paint_settings", None) or context.tool_settings.unified_paint_settings
    owner = shared if shared.use_unified_color or settings.brush is None else settings.brush
    value = Color(owner.color)
    is_linear = owner.bl_rna.properties["color"].subtype == 'COLOR'  # from Blender 5.0 on
    return value.from_scene_linear_to_srgb() if is_linear else value
