"""Keeps strokes that are only in memory.

Before 4.5, Blender frees the pixels of images that it has not drawn for two minutes, even if they were painted on.
That happens to hidden and baked layers, and to the images that Undo goes back to.
"""
import bpy

FREES_STROKES = bpy.app.version < (4, 5, 0) and not bpy.app.background


def _touch_painted_images():
    for image in bpy.data.images:
        if image.is_dirty:
            image.gl_touch()
    time_out = bpy.context.preferences.system.texture_time_out  # 0 means never
    return min(30.0, time_out / 2) if time_out else 30.0


def register():
    if FREES_STROKES:
        bpy.app.timers.register(_touch_painted_images, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_touch_painted_images):
        bpy.app.timers.unregister(_touch_painted_images)
