"""Turns materials made with Paint System 2 into layers of this version."""
from . import data


def register():
    data.register()


def unregister():
    data.unregister()
