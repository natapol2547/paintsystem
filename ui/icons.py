"""The add-on's own icons, by the name of their file in icons/.

The ones called type_ have a color for each type of layer. They are only for the layer list.
"""
from pathlib import Path

import bpy
import bpy.utils.previews

FOLDER = Path(__file__).parent.parent / "icons"

_previews = None
_light_theme_previews = None


def icon(name):
    """The arguments that show an icon, as in `layout.label(text="Layers", **icon("layers"))`."""
    if _is_light_theme() and name in _light_theme_previews:
        preview = _light_theme_previews[name]
    else:
        preview = _previews[name]
    # Blender loads icons in the background, and an icon stays blank for good when that is
    # interrupted. Reading the size loads the icon right here.
    preview.icon_size[:]
    return {"icon_value": preview.icon_id}


def _is_light_theme():
    """Whether text is dark, as in Blender's Light theme. White and pale icons are hard to see there."""
    return sum(bpy.context.preferences.themes[0].user_interface.wcol_regular.text) < 1.5


def _load(folder):
    previews = bpy.utils.previews.new()
    for path in folder.glob("*.png"):
        previews.load(path.stem, str(path), 'IMAGE')
    return previews


def register():
    global _previews, _light_theme_previews
    _previews = _load(FOLDER)
    _light_theme_previews = _load(FOLDER / "light_theme")


def unregister():
    bpy.utils.previews.remove(_previews)
    bpy.utils.previews.remove(_light_theme_previews)
