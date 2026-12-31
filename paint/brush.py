"""The brush color, which Blender keeps in different places."""
from mathutils import Color


def color(context):
    """The color of the brush as it looks on screen, which is also how 8-bit images store it."""
    owner = color_owner(context)
    value = Color(owner.color)
    is_linear = owner.bl_rna.properties["color"].subtype == 'COLOR'  # from Blender 5.0 on
    return value.from_scene_linear_to_srgb() if is_linear else value


def color_owner(context):
    """What holds the color: the brush, or the settings that all brushes share."""
    settings = context.tool_settings.image_paint
    brush = settings.brush
    shared = getattr(settings, "unified_paint_settings", None) or context.tool_settings.unified_paint_settings
    if brush is None:
        return shared
    # From Blender 5.3 on, each brush has a switch of its own.
    switch = brush if "use_unified_color" in brush.bl_rna.properties else shared
    return shared if switch.use_unified_color else brush
