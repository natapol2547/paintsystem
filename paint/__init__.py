"""Texture painting: which image the brush paints on, the colors of the brush, and keeping painted images safe."""
from . import canvas, history, save, undo


def register():
    undo.register()
    canvas.register()
    history.register()
    save.register()


def unregister():
    save.unregister()
    history.unregister()
    canvas.unregister()
    undo.unregister()
