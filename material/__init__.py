"""Connects a Paint System tree to the material it paints."""
from . import base


def register():
    base.register()


def unregister():
    base.unregister()
