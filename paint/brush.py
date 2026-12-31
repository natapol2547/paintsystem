"""The colors of the brush, which Blender keeps in different places."""
from mathutils import Color


def color(context, name="color"):
    """A color of the brush as it looks on screen, which is also how 8-bit images store it."""
    return read_color(color_owner(context), name)


def set_color(context, value, name="color"):
    write_color(color_owner(context), value, name)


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


def has_color(context):
    brush = context.tool_settings.image_paint.brush
    return brush is not None and brush.image_paint_capabilities.has_color


def read_color(owner, name="color"):
    """The color of a brush or palette, as it looks on screen."""
    value = Color(getattr(owner, name))
    return value.from_scene_linear_to_srgb() if _is_linear(owner, name) else value


def write_color(owner, value, name="color"):
    setattr(owner, name, Color(value).from_srgb_to_scene_linear() if _is_linear(owner, name) else value)


def _is_linear(owner, name):
    return owner.bl_rna.properties[name].subtype == 'COLOR'  # from Blender 5.0 on
