"""Tells the rest of the add-on when a Paint System tree has changed."""
from contextlib import contextmanager

import bpy

_listeners = []
_waiting = set()
_pause_depth = 0

# Why listeners are being told: None for an operator, 'PROPERTY' for something changed in the interface,
# and 'LATE' for a change that came after its undo step was recorded.
cause = None


def subscribe(listener):
    """Call `listener(tree)` after changes to a Paint System tree."""
    _listeners.append(listener)


def unsubscribe(listener):
    _listeners.remove(listener)


def notify(tree):
    if _pause_depth:
        _waiting.add(tree.session_uid)
        return
    _waiting.discard(tree.session_uid)
    for listener in _listeners:
        listener(tree)


def notify_owner(owner, _context):
    """Property update callback for anything stored in a Paint System tree."""
    with caused_by('PROPERTY'):
        notify(owner.id_data)


def notify_soon(tree):
    """Notify once Blender is idle.

    For `NodeTree.update()`: Blender can crash if a listener edits another tree
    while it is still updating this one.
    """
    _waiting.add(tree.session_uid)
    if not bpy.app.timers.is_registered(flush_late):
        bpy.app.timers.register(flush_late, first_interval=0.0)


def flush_late():
    with caused_by('LATE'):
        flush()


def flush():
    """Notify for every tree that is still waiting."""
    if _pause_depth or not _waiting:
        return
    trees = [tree for tree in bpy.data.node_groups if tree.session_uid in _waiting]
    _waiting.clear()
    for tree in trees:
        notify(tree)


@contextmanager
def caused_by(new_cause):
    global cause
    previous, cause = cause, new_cause
    try:
        yield
    finally:
        cause = previous


@contextmanager
def grouped():
    """Report many edits as one change per tree, as soon as the block ends."""
    global _pause_depth
    _pause_depth += 1
    try:
        yield
    finally:
        _pause_depth -= 1
        flush()


def unregister():
    _waiting.clear()
    if bpy.app.timers.is_registered(flush_late):
        bpy.app.timers.unregister(flush_late)
