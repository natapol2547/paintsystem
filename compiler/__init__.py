"""Keeps an ordinary shader node group in step with each Paint System tree."""
import bpy
from bpy.app.handlers import persistent

from ..nodes import changes
from ..nodes.plan import GROUP_INPUT
from ..nodes.tree import is_paint_system_tree
from .apply import apply
from .build import build_plan

OWNER = "paint_system_tree"

_images = set()  # before Undo or Redo


def compile_tree(tree):
    if tree.library is not None:
        return
    if tree.shader_group is None or _belongs_to_another_tree(tree):
        tree.shader_group = bpy.data.node_groups.new(f"{tree.name} Shader", "ShaderNodeTree")
    nodes = apply(build_plan(tree), tree.shader_group)
    # A real reference, so saving or appending a material that uses the group includes the tree.
    # It is on a node because on the group Blender 4 prints user count errors while drawing.
    if nodes[GROUP_INPUT].get(OWNER) != tree:
        nodes[GROUP_INPUT][OWNER] = tree


def tree_of(group):
    """The Paint System tree a shader group was made from, or None."""
    if group is None:
        return None
    return next((node[OWNER] for node in group.nodes if OWNER in node), None)


def _belongs_to_another_tree(tree):
    """True for a duplicated tree, which still points at the original's group."""
    owner = tree_of(tree.shader_group)
    return owner is not None and owner != tree and owner.shader_group == tree.shader_group


@persistent
def _compile_all(*_args):
    for tree in list(bpy.data.node_groups):
        if is_paint_system_tree(tree):
            compile_tree(tree)


def _all_images():
    return {(image.session_uid, image.as_pointer()) for image in bpy.data.images}


@persistent
def _before_undo(*_args):
    global _images
    _images = _all_images()


@persistent
def _after_undo(*_args):
    _compile_all()
    if _images - _all_images():
        # Blender may still draw the materials with the images that are gone now, and crash.
        for tree in filter(is_paint_system_tree, bpy.data.node_groups):
            if tree.shader_group is not None:
                tree.shader_group.update_tag()


@persistent
def _finish_waiting(*_args):
    changes.flush()


_handlers = (
    (bpy.app.handlers.load_post, _compile_all),
    (bpy.app.handlers.undo_pre, _before_undo),
    (bpy.app.handlers.redo_pre, _before_undo),
    (bpy.app.handlers.undo_post, _after_undo),
    (bpy.app.handlers.redo_post, _after_undo),
    (bpy.app.handlers.save_pre, _finish_waiting),
)


def register():
    changes.subscribe(compile_tree)
    for handlers, function in _handlers:
        handlers.append(function)


def unregister():
    for handlers, function in _handlers:
        handlers.remove(function)
    changes.unsubscribe(compile_tree)
