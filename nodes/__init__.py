"""The Paint System tree: its sockets and one module per node type."""
import bpy

from . import (
    adjustment_layer, attribute_layer, base, changes, channel, filter_layer, folder, geometry_layer, group_output,
    image_layer, image_mask, linked_layer, node_group_layer, old_channel_output, random_color_layer, sockets,
    solid_color_layer, tree)

LAYER_NODES = (
    image_layer.classes + solid_color_layer.classes + random_color_layer.classes + attribute_layer.classes
    + adjustment_layer.classes + filter_layer.classes + geometry_layer.classes + node_group_layer.classes
    + linked_layer.classes + folder.classes)
MASK_NODES = image_mask.classes
STACK_END_NODES = base.classes + group_output.classes

classes = (
    sockets.classes + channel.classes + tree.classes + STACK_END_NODES + LAYER_NODES + MASK_NODES
    + old_channel_output.classes)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    changes.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
