from bpy.props import PointerProperty
from bpy.types import NodeTree

from . import changes

TREE_IDNAME = "PaintSystemTree"


class PaintSystemTree(NodeTree):
    """Layers for painting a material"""
    bl_idname = TREE_IDNAME
    bl_label = "Paint System"
    bl_icon = 'BRUSHES_ALL'

    shader_group: PointerProperty(
        name="Shader Group", type=NodeTree,
        description="The shader nodes made from this tree. Edits to them are overwritten")

    def update(self):
        changes.notify_soon(self)


def is_paint_system_tree(tree):
    return tree is not None and tree.bl_idname == TREE_IDNAME


classes = (PaintSystemTree,)
