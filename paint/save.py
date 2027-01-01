"""Keeps painted images and their thumbnails when a file is saved and opened again."""
import bpy
from bpy.app.handlers import persistent

from ..material import find
from ..nodes.tree import is_paint_system_tree
from ..stack import images
from ..stack.read import is_filter


def _layer_images():
    """Every image that a layer, a mask, the Base layer or a bake uses."""
    trees = [tree for tree in bpy.data.node_groups if is_paint_system_tree(tree)]
    owners = [node for tree in trees for node in tree.nodes]
    owners += [node.result for node in owners if is_filter(node)]
    owners += [channel.bake for tree in trees for channel in tree.channels]
    owners += [source.node for source in map(find.base, bpy.data.materials) if source is not None]
    return {getattr(owner, "image", None) for owner in owners} - {None}


@persistent
def _store_images(*_args):
    """Blender does not save strokes that are only in memory."""
    for image in _layer_images():
        if image.is_dirty:
            images.store(image)


@persistent
def _redraw_sidebar(*_args):
    """Edit in Image Editor needs a saved file. Blender 4 would still show it as disabled after the first save."""
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


@persistent
def _restore_thumbnails_soon(*_args):
    if not bpy.app.background:
        bpy.app.timers.register(restore_thumbnails, first_interval=0.0)


def restore_thumbnails():
    """Draw blank thumbnails again. Saving right after a stroke stores one that is not finished yet."""
    for image in _layer_images():
        if image.preview is not None and not any(image.preview.icon_pixels):
            image.asset_generate_preview()


def register():
    bpy.app.handlers.save_pre.append(_store_images)
    bpy.app.handlers.save_post.append(_redraw_sidebar)
    bpy.app.handlers.load_post.append(_restore_thumbnails_soon)


def unregister():
    bpy.app.handlers.load_post.remove(_restore_thumbnails_soon)
    bpy.app.handlers.save_post.remove(_redraw_sidebar)
    bpy.app.handlers.save_pre.remove(_store_images)
