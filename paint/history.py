"""A palette of the colors that were painted with, the last one first."""
import bpy
from bpy.app.handlers import persistent
from bpy.props import PointerProperty

from . import brush

LENGTH = 20
SAME = 0.002  # colors that differ less are one color

_is_undone = False  # the next update comes from Undo or Redo, not from a stroke


def read(scene):
    palette = scene.paint_system_color_history
    return [brush.read_color(item) for item in palette.colors] if palette is not None else []


def prepare(scene):
    """Add the palette before painting starts. If a stroke did, undoing it would also change the color of the brush."""
    if scene.paint_system_color_history is None:
        scene.paint_system_color_history = bpy.data.palettes.new("Paint System History")


def add(scene, color):
    colors = read(scene)
    if colors and _is_same(colors[0], color):
        return
    items = scene.paint_system_color_history.colors
    items.clear()
    for value in [color, *(other for other in colors if not _is_same(other, color))][:LENGTH]:
        brush.write_color(items.new(), value)


def _is_same(color, other):
    return max(abs(a - b) for a, b in zip(color, other)) < SAME


@persistent
def _on_undo(_scene):
    global _is_undone
    _is_undone = True


@persistent
def _on_update(scene, depsgraph):
    global _is_undone
    if _is_undone:
        _is_undone = False
        return
    context = bpy.context
    if scene.paint_system_color_history is None or context.mode != 'PAINT_TEXTURE' or not brush.has_color(context):
        return
    settings = context.tool_settings.image_paint
    is_painted = settings.canvas is not None and settings.canvas.is_dirty and any(
        update.id.original == settings.canvas for update in depsgraph.updates)
    if is_painted and settings.brush.blend != 'ERASE_ALPHA':
        add(scene, brush.color(context))


def register():
    bpy.types.Scene.paint_system_color_history = PointerProperty(
        name="Color History", description="The colors you painted with", type=bpy.types.Palette)
    bpy.app.handlers.depsgraph_update_post.append(_on_update)
    bpy.app.handlers.undo_post.append(_on_undo)
    bpy.app.handlers.redo_post.append(_on_undo)


def unregister():
    bpy.app.handlers.redo_post.remove(_on_undo)
    bpy.app.handlers.undo_post.remove(_on_undo)
    bpy.app.handlers.depsgraph_update_post.remove(_on_update)
    del bpy.types.Scene.paint_system_color_history
