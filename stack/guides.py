"""Empties that place the gradient of a layer."""
import math

import bpy
from mathutils import Euler, Vector

from ..nodes.tree import is_paint_system_tree

MARK = "paint_system_guide"


def new(name, obj, kind):
    """Add an empty that fits the bounds of `obj` and moves with it.

    A linear gradient runs along the arrow, a radial one from the center of the sphere to its surface.
    """
    low, high = _world_bounds(obj)
    size = high - low
    guide = bpy.data.objects.new(name, None)
    guide[MARK] = True
    if kind == 'RADIAL':
        guide.empty_display_type = 'SPHERE'
        guide.location = (low + high) / 2.0
        guide.scale = [max(size) / 2.0 or 1.0] * 3
    else:
        guide.empty_display_type = 'SINGLE_ARROW'
        is_flat = size.z < max(size) * 0.001
        length = size.y if is_flat else size.z
        guide.location = (low.x + high.x) / 2.0, low.y if is_flat else (low.y + high.y) / 2.0, low.z
        guide.rotation_euler = Euler((math.radians(-90.0) if is_flat else 0.0, 0.0, 0.0))
        guide.scale = [length or 1.0] * 3
    guide.parent = obj
    guide.matrix_parent_inverse = obj.matrix_world.inverted_safe()
    show(guide, obj)
    return guide


def duplicate(guide):
    """A guide of its own for the copy of a layer. Objects that the artist picked are shared."""
    if guide is None or MARK not in guide:
        return guide
    copy = guide.copy()
    for collection in guide.users_collection:
        collection.objects.link(copy)
    return copy


def show(guide, obj):
    """Put a guide in the collection of its object, if it is not in the scene."""
    if guide.users_collection:
        return
    collection = next(iter(obj.users_collection), bpy.context.scene.collection)
    collection.objects.link(guide)


def remove_unused(guide):
    """Delete a guide that no layer uses anymore. Objects that the artist picked are kept."""
    if guide is None or MARK not in guide:
        return
    trees = filter(is_paint_system_tree, bpy.data.node_groups)
    if not any(getattr(node, "object", None) == guide for tree in trees for node in tree.nodes):
        bpy.data.objects.remove(guide)


def _world_bounds(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    corners = [obj.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
    return (
        Vector(map(min, zip(*corners))),
        Vector(map(max, zip(*corners))))
