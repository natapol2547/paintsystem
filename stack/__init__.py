"""The layer stack: a view of the links in a Paint System tree, and the edits that rewire them."""
from . import active, old_files


def register():
    active.register()
    old_files.register()


def unregister():
    old_files.unregister()
    active.unregister()
