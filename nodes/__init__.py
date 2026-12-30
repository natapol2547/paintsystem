"""The Paint System tree: its sockets and one module per node type."""
import bpy

from . import base, changes, channel_output, image_layer, sockets, solid_color_layer, tree

LAYER_NODES = image_layer.classes + solid_color_layer.classes
STACK_END_NODES = base.classes + channel_output.classes

classes = sockets.classes + tree.classes + STACK_END_NODES + LAYER_NODES


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    changes.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
