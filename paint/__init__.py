"""Texture painting: which image the brush paints on, and keeping painted images safe."""
from . import canvas, save, undo


def register():
    undo.register()
    canvas.register()
    save.register()


def unregister():
    save.unregister()
    canvas.unregister()
    undo.unregister()
