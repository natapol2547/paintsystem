"""Lays out the nodes of the stack, so a tree edited from the panel is readable in the node editor."""
from ..nodes.common import LAYER
from ..nodes.folder import CONTENTS
from .read import group_output, is_folder, layers, mask_of, top_slot

COLUMN = 280.0
ROW = 420.0
STACK = 700.0  # a layer with a texture is about this tall when its mapping is open
MASK = 200.0


def arrange(tree):
    """Each stack runs left to right, bottom layer first, with the masks above it.

    A folder's contents are in a row below it, and end where the folder is, so they do not cover tall layers.

    Layers that are only shown by linked ones are on the left.
    """
    y = right = 0.0
    seen = set()
    for channel in tree.channels:
        width, height = _place(top_slot(channel), 0.0, y, seen)
        right = max(right, width)
        y -= height + STACK
    output = group_output(tree)
    if output is not None:
        output.location = (right, 0.0)
    beside = [node for node in tree.nodes if node.name not in seen and _feeds_linked_layers(node)]
    for index, node in enumerate(beside, start=1):
        node.location = (-COLUMN * index, 0.0)


def _feeds_linked_layers(node):
    output = node.outputs.get(LAYER)
    return output is not None and output.is_linked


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
            mask.location = (x, y + MASK)
        x += COLUMN
    return x, height
