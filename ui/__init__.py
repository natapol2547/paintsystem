import bpy

from . import icons, keymap, layers, main, menus, node_editor

classes = menus.classes + main.classes + layers.classes


def register():
    icons.register()
    for cls in classes:
        bpy.utils.register_class(cls)
    node_editor.register()
    keymap.register()


def unregister():
    keymap.unregister()
    node_editor.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    icons.unregister()
