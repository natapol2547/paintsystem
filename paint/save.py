"""Stores painted images when the file is saved. Blender itself would lose the strokes."""
import bpy
from bpy.app.handlers import persistent

from ..material import find
from ..nodes.tree import is_paint_system_tree
from ..stack import images


@persistent
def _store_images(*_args):
    owners = [node for tree in bpy.data.node_groups if is_paint_system_tree(tree) for node in tree.nodes]
    owners += [source.node for source in map(find.base, bpy.data.materials) if source is not None]
    for image in {getattr(owner, "image", None) for owner in owners} - {None}:
        if image.is_dirty:
            images.store(image)


def register():
    bpy.app.handlers.save_pre.append(_store_images)


def unregister():
    bpy.app.handlers.save_pre.remove(_store_images)
