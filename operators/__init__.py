"""Buttons and menu entries. Each one checks the context and calls one function elsewhere."""
import bpy

from . import (
    bake, channels, clipboard, coordinates, filter_layers, filters, layers, masks, material, merge, node_group_layers,
    paint, quick_edit)

classes = (
    layers.classes + node_group_layers.classes + filter_layers.classes + coordinates.classes + clipboard.classes
    + masks.classes + filters.classes + channels.classes + material.classes + paint.classes + bake.classes
    + merge.classes + quick_edit.classes)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
