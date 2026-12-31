"""Texture painting: which image the brush paints on, the colors of the brush, and keeping painted images safe."""
from . import canvas, history, keep, save, undo


def register():
    undo.register()
    canvas.register()
    history.register()
    save.register()
    keep.register()


def unregister():
    keep.unregister()
    save.unregister()
    history.unregister()
    canvas.unregister()
    undo.unregister()
