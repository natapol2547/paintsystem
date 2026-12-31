"""Shortcuts in Texture Paint."""
import bpy

_items = []


def register():
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig is None:  # Blender runs without a window
        return
    keymap = keyconfig.keymaps.new(name="Image Paint")
    keymap_item = keymap.keymap_items.new("paint_system.toggle_eraser", 'E', 'PRESS')
    _items.append((keymap, keymap_item))
    keymap_item = keymap.keymap_items.new("paint.sample_color", 'I', 'PRESS')
    keymap_item.properties.merged = True  # the color on screen, not of one layer
    _items.append((keymap, keymap_item))
    keymap_item = keymap.keymap_items.new("wm.call_panel", 'RIGHTMOUSE', 'PRESS', shift=True)
    keymap_item.properties.name = "PAINT_SYSTEM_PT_paint_menu"
    _items.append((keymap, keymap_item))


def unregister():
    for keymap, keymap_item in _items:
        keymap.keymap_items.remove(keymap_item)
    _items.clear()
