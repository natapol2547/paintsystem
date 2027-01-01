import bpy

from . import (
    channels, color_window, icons, keymap, layers, main, menus, node_editor, node_headers, paint_menu, pen, thumbnails)

classes = menus.classes + main.classes + channels.classes + layers.classes + paint_menu.classes


def register():
    icons.register()
    thumbnails.register()
    for cls in classes:
        bpy.utils.register_class(cls)
    channels.register()
    color_window.register()
    node_editor.register()
    node_headers.register()
    keymap.register()


def unregister():
    keymap.unregister()
    node_headers.unregister()
    node_editor.unregister()
    color_window.unregister()
    pen.clear()
    channels.unregister()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    thumbnails.unregister()
    icons.unregister()
