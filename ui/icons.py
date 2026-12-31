"""The add-on's own icons, by the name of their file in icons/."""
from pathlib import Path

import bpy.utils.previews

FOLDER = Path(__file__).parent.parent / "icons"

_previews = None


def icon(name):
    """The arguments that show an icon, as in `layout.label(text="Layers", **icon("layers"))`."""
    return {"icon_value": _previews[name].icon_id}


def register():
    global _previews
    _previews = bpy.utils.previews.new()
    for path in FOLDER.glob("*.png"):
        _previews.load(path.stem, str(path), 'IMAGE')


def unregister():
    bpy.utils.previews.remove(_previews)
