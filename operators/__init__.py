"""Buttons and menu entries. Each one checks the context and calls one function elsewhere."""
import bpy

from . import bake, channels, layers, masks, material, merge, node_group_layers, paint

classes = (
    layers.classes + node_group_layers.classes + masks.classes + channels.classes + material.classes
    + paint.classes + bake.classes + merge.classes)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
