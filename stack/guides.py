"""Empties that place a gradient, a light or a decal."""
import math

import bpy
from mathutils import Euler, Matrix, Vector

from ..nodes.tree import is_paint_system_tree
from .view import surface_point

MARK = "paint_system_guide"
TO_LIGHT = Euler((math.radians(45.0), 0.0, math.radians(-30.0)))


def new(name, obj, kind):
    """Add an empty that fits the bounds of `obj` and moves with it.

    A linear gradient runs along the arrow, a radial one from the center of the sphere to its surface,
    and the arrow of a light points to where the light comes from.
    """
    low, high = _world_bounds(obj)
    size = high - low
    center = (low + high) / 2.0
    if kind == 'RADIAL':
        return _add(name, obj, 'SPHERE', Matrix.LocRotScale(center, None, _cubed(max(size) / 2.0)))
    if kind == 'LIGHT':
        return _add(name, obj, 'SINGLE_ARROW', Matrix.LocRotScale(center, TO_LIGHT, _cubed(max(size))))
    is_flat = size.z < max(size) * 0.001
    start = Vector((center.x, low.y if is_flat else center.y, low.z))
    rotation = Euler((math.radians(-90.0) if is_flat else 0.0, 0.0, 0.0))
    return _add(name, obj, 'SINGLE_ARROW', Matrix.LocRotScale(
        start, rotation, _cubed(size.y if is_flat else size.z)))


def new_decal(name, obj, view, aspect):
    """Add a box around the image of a decal, on the surface in the middle of a view and facing it."""
    low, high = _world_bounds(obj)
    size = max(high - low) / 2.0 or 1.0
    scale = Vector((min(1.0, aspect), min(1.0, 1.0 / aspect), 1.0)) * size
    guide = _add(name, obj, 'CUBE', Matrix.LocRotScale(
        surface_point(view, obj), view.matrix.inverted_safe().to_quaternion(), scale))
    guide.empty_display_size = 0.5
    return guide


def _add(name, obj, display_type, matrix):
    guide = bpy.data.objects.new(name, None)
    guide[MARK] = True
    guide.empty_display_type = display_type
    guide.location, rotation, guide.scale = matrix.decompose()
    guide.rotation_euler = rotation.to_euler()
    guide.parent = obj
    guide.matrix_parent_inverse = obj.matrix_world.inverted_safe()
    show(guide, obj)
    return guide


def _cubed(size):
    return Vector.Fill(3, size or 1.0)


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
