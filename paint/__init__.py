"""Texture painting: which image the brush paints on, and keeping painted images safe."""
from . import canvas, save


def register():
    canvas.register()
    save.register()


def unregister():
    save.unregister()
    canvas.unregister()
