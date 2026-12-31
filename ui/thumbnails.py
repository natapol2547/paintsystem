"""Thumbnails for the layer list: an image on a checkerboard, with rounded corners."""
import bpy
import bpy.utils.previews
import numpy as np
from bpy.app.handlers import persistent

SIZE = 32  # of Blender's own icon of an image, which these are made from
CHECK = 8
CHECK_COLORS = (0.42, 0.58)
CORNER_RADIUS = 6.0

_previews = None
_paint = {}  # the pixels that each thumbnail was made from


def thumbnail(layout, image):
    """The arguments that show the thumbnail of an image, as `icon()` gives for an icon."""
    layout.icon(image)  # makes Blender draw its own icon again if the image has changed
    key = str(image.session_uid)
    paint = _icon_pixels(image)
    if key not in _previews:
        _previews.new(key).icon_size = (SIZE, SIZE)
    if key not in _paint or not np.array_equal(paint, _paint[key]):
        _paint[key] = paint
        _previews[key].icon_pixels_float.foreach_set(_draw(paint).ravel())
    return {"icon_value": _previews[key].icon_id}


def _icon_pixels(image):
    pixels = np.zeros((SIZE, SIZE, 4), dtype=np.float32)
    if image.preview is not None and tuple(image.preview.icon_size) == (SIZE, SIZE):
        image.preview.icon_pixels_float.foreach_get(pixels.ravel())
    return pixels


def _draw(paint):
    y, x = np.mgrid[:SIZE, :SIZE]
    checks = np.where((x // CHECK + y // CHECK) % 2, *CHECK_COLORS)
    pixels = np.ones_like(paint)
    pixels[..., :3] = checks[..., None] + (paint[..., :3] - checks[..., None]) * paint[..., 3:]
    pixels *= _rounded_square(x, y)[..., None]
    return pixels


def _rounded_square(x, y):
    """1 inside, 0 in the corners, and in between on their edge."""
    middle = (SIZE - 1) / 2
    straight = SIZE / 2 - CORNER_RADIUS
    dx = np.maximum(np.abs(x - middle) - straight, 0.0)
    dy = np.maximum(np.abs(y - middle) - straight, 0.0)
    return np.clip(CORNER_RADIUS + 0.5 - np.hypot(dx, dy), 0.0, 1.0)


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
    _paint.clear()
