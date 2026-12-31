from bpy.props import IntProperty, PointerProperty, StringProperty
from bpy.types import NodeTree

from . import changes

TREE_IDNAME = "PaintSystemTree"


class PaintSystemTree(NodeTree):
    """Layers for painting a material"""
    bl_idname = TREE_IDNAME
    bl_label = "Paint System"
    bl_icon = 'BRUSHES_ALL'
    # Hides the Group Sockets panel. Blender 4.2 ignores this and still shows it.
    bl_use_group_interface = False

    shader_group: PointerProperty(
        name="Shader Group", type=NodeTree,
        description="The shader nodes made from this tree. Edits to them are overwritten")

    active_channel: StringProperty(
        name="Active Channel", description="Name of the Channel Output node shown in the Layers panel",
        update=changes.notify_owner)

    change_count: IntProperty(description="Shows whether an undo went back over a change to the layers")

    @classmethod
    def get_from_context(cls, context):
        """Open the tree of the selected object, the way the Shader Editor opens its material."""
        from ..material.find import paint_system_tree  # imports this module itself
        material = context.object.active_material if context.object is not None else None
        return paint_system_tree(material), None, None

    def update(self):
        changes.notify_soon(self)


def is_paint_system_tree(tree):
    return tree is not None and tree.bl_idname == TREE_IDNAME


classes = (PaintSystemTree,)
