"""Lays out the nodes of the stack, so a tree edited from the panel is readable in the node editor."""
from ..nodes.common import RESULT
from ..nodes.folder import CONTENTS
from .read import channel_outputs, is_folder, layers, mask_of

COLUMN = 280.0
ROW = 420.0


def arrange(tree):
    """Each stack runs left to right, bottom layer first. A folder's contents are in a row below it."""
    y = 0.0
    for channel in channel_outputs(tree):
        width, height = _place(channel.inputs[RESULT], 0.0, y, set())
        channel.location = (width, y)
        y -= height + ROW


def _place(slot, x, y, seen):
    """Place the layers on an input starting at (x, y). Returns the x after them and the height used."""
    height = 0.0
    for layer in reversed(layers(slot)):
        if layer.name in seen:
            continue
        seen.add(layer.name)
        if is_folder(layer):
            inner_x, inner_height = _place(layer.inputs[CONTENTS], x, y - ROW, seen)
            height = max(height, inner_height + ROW)
            x = max(x, inner_x)
        layer.location = (x, y)
        mask = mask_of(layer)
        if mask is not None and mask.name not in seen:
            seen.add(mask.name)
            mask.location = (x - COLUMN * 0.2, y - ROW * 0.6)
        x += COLUMN
    return x, height
