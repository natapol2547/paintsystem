"""Thumbnails for the layer list: an image on a checkerboard, with rounded corners."""
import bpy
import bpy.utils.previews
import numpy as np
from bpy.app.handlers import persistent

SIZE = 32  # of Blender's own icon of an image, which these are made from
CHECK = 8
CHECK_COLORS = (0.42, 0.58)
CORNER_RADIUS = 0.1875  # of the size
BORDER = 4
GAP = 2  # between the border and the image
GAP_COLOR = 0.1

_previews = None
_drawn = {}  # the pixels and the border that each thumbnail was made from


def thumbnail(layout, image, is_painted=False):
    """The arguments that show the thumbnail of an image, as `icon()` gives for an icon.

    A border marks the one that the brush paints on. It has the color of the active object, because the color of a
    selection would not show on the row, which has that color too.
    """
    border = tuple(bpy.context.preferences.themes[0].view_3d.object_active) if is_painted else None
    layout.icon(image)  # makes Blender draw its own icon again if the image has changed
    key = f"{image.session_uid} with border" if is_painted else str(image.session_uid)
    paint = _icon_pixels(image)
    if key not in _previews:
        size = SIZE + 2 * (BORDER + GAP) * is_painted
        _previews.new(key).icon_size = (size, size)
    last_paint, last_border = _drawn.get(key, (None, None))
    if last_paint is None or last_border != border or not np.array_equal(paint, last_paint):
        _drawn[key] = paint, border
        _previews[key].icon_pixels_float.foreach_set(_draw(paint, border).ravel())
    return {"icon_value": _previews[key].icon_id}


def _icon_pixels(image):
    pixels = np.zeros((SIZE, SIZE, 4), dtype=np.float32)
    if image.preview is not None and tuple(image.preview.icon_size) == (SIZE, SIZE):
        image.preview.icon_pixels_float.foreach_get(pixels.ravel())
    return pixels


def _draw(paint, border=None):
    y, x = np.mgrid[:SIZE, :SIZE]
    checks = np.where((x // CHECK + y // CHECK) % 2, *CHECK_COLORS)
    pixels = np.ones_like(paint)
    pixels[..., :3] = checks[..., None] + (paint[..., :3] - checks[..., None]) * paint[..., 3:]
    pixels *= _rounded_square(SIZE)
    if border is not None:
        pixels = _put_on(pixels, (GAP_COLOR,) * 3, GAP)
        pixels = _put_on(pixels, border, BORDER)
    return pixels


def _put_on(pixels, color, margin):
    """The pixels on a larger rounded square."""
    size = len(pixels) + 2 * margin
    below = np.ones((size, size, 4), dtype=np.float32)
    below[..., :3] = color
    below *= _rounded_square(size)
    inside = below[margin:-margin, margin:-margin]
    inside[:] = pixels + inside * (1 - pixels[..., 3:])
    return below


def _rounded_square(size):
    """1 inside, 0 in the corners, and in between on their edge."""
    y, x = np.mgrid[:size, :size]
    middle = (size - 1) / 2
    radius = CORNER_RADIUS * size
    straight = size / 2 - radius
    dx = np.maximum(np.abs(x - middle) - straight, 0.0)
    dy = np.maximum(np.abs(y - middle) - straight, 0.0)
    return np.clip(radius + 0.5 - np.hypot(dx, dy), 0.0, 1.0)[..., None]


@persistent
def _redraw(_scene, depsgraph):
    """Blender leaves the sidebar as it is after a stroke, so the thumbnail would stay one stroke behind."""
    if not depsgraph.id_type_updated('IMAGE'):
        return
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def register():
    global _previews
    _previews = bpy.utils.previews.new()
    bpy.app.handlers.depsgraph_update_post.append(_redraw)


def unregister():
    bpy.app.handlers.depsgraph_update_post.remove(_redraw)
    bpy.utils.previews.remove(_previews)
    _drawn.clear()
