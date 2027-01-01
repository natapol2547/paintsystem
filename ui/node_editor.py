from bpy.types import NODE_MT_add

from ..nodes import LAYER_NODES, MASK_NODES, STACK_END_NODES
from ..nodes.tree import OUTPUT_IDNAME, is_paint_system_tree
from ..stack.read import group_output


def _draw_add_menu(self, context):
    tree = context.space_data.edit_tree
    if not is_paint_system_tree(tree):
        return
    layout = self.layout
    layout.operator_context = 'INVOKE_REGION_WIN'  # so a new node follows the mouse until it is placed
    for node_types in (LAYER_NODES, MASK_NODES, STACK_END_NODES):
        layout.separator()
        for cls in node_types:
            if cls.bl_idname == OUTPUT_IDNAME and group_output(tree) is not None:
                continue  # a second one would do nothing
            add = layout.operator("node.add_node", text=cls.bl_label)
            add.type = cls.bl_idname
            add.use_transform = True


def register():
    NODE_MT_add.append(_draw_add_menu)


def unregister():
    NODE_MT_add.remove(_draw_add_menu)
