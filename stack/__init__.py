"""The layer stack: a view of the links in a Paint System tree, and the edits that rewire them."""
from . import active


def register():
    active.register()


def unregister():
    active.unregister()
