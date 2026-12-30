"""Tells the rest of the add-on when a Paint System tree has changed."""
from contextlib import contextmanager

_listeners = []
_pause_depth = 0
_changed_while_paused = []


def subscribe(listener):
    """Call `listener(tree)` after every change to a Paint System tree."""
    _listeners.append(listener)


def unsubscribe(listener):
    _listeners.remove(listener)


def notify(tree):
    if _pause_depth:
        if tree not in _changed_while_paused:
            _changed_while_paused.append(tree)
        return
    for listener in _listeners:
        listener(tree)


def notify_owner(owner, _context):
    """Property update callback for anything stored in a Paint System tree."""
    notify(owner.id_data)


@contextmanager
def grouped():
    """Report many edits as one change per tree, once the block ends.

    Do not remove a tree inside the block.
    """
    global _pause_depth
    _pause_depth += 1
    try:
        yield
    finally:
        _pause_depth -= 1
        if not _pause_depth:
            trees = _changed_while_paused[:]
            _changed_while_paused.clear()
            for tree in trees:
                notify(tree)
