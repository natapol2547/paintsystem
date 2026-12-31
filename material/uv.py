"""UV maps for painting."""
from math import radians

import bpy

NAME = "UVMap"


def ensure_uv_map(obj):
    """The name of the active UV map of a mesh. Unwraps the mesh if it has none."""
    layers = obj.data.uv_layers
    if layers.active is None:
        layers.new(name=NAME)
        _unwrap(obj)
    return obj.data.uv_layers.active.name


def _unwrap(obj):
    # Edit Mode opens every selected mesh, and only this one should be unwrapped.
    others = [other for other in bpy.context.selected_objects if other != obj]
    for other in others:
        other.select_set(False)
    mode = obj.mode
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.reveal(select=False)
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=radians(30.0), island_margin=0.005)
    bpy.ops.object.mode_set(mode=mode)
    for other in others:
        other.select_set(True)
