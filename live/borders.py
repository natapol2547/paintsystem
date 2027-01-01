"""Finds where the UV map of a mesh is cut, and where its surface goes on from there."""
import hashlib
from contextlib import contextmanager
from typing import Any, NamedTuple

import bpy
import numpy as np

# Modifiers that can move UVs or add faces with others. The rest leave the islands as they are.
_CHANGES_UVS = {'ARRAY', 'BOOLEAN', 'DATA_TRANSFER', 'MIRROR', 'NODES', 'UV_PROJECT', 'UV_WARP'}


class Islands(NamedTuple):
    """The UV islands of some meshes, in pixels."""
    borders: Any  # a row for each: both ends, how a direction turns across it, and where its start goes
    triangles: Any  # three corners in a row each


NOTHING = Islands(np.empty((0, 12)), np.empty((0, 3, 2)))


class _Corners(NamedTuple):
    """What a mesh knows about the corners of its faces. Each corner also stands for the edge to the next one."""
    uvs: Any
    vertices: Any
    edges: Any
    starts: Any  # the first corner of each face
    counts: Any  # how many corners each face has
    materials: Any  # the slot of each face


_known = {}  # by mesh and UV map: a fingerprint of its UV map


def fingerprint(obj, uv_map):
    """Changes when the islands can be different. A mesh in Edit Mode still counts as it was before."""
    mesh = obj.data
    key = mesh.session_uid, uv_map
    if key not in _known and not mesh.is_editmode and uv_map in mesh.uv_layers:
        known = hashlib.sha1()
        for values in _read(mesh, uv_map):
            known.update(values)
        _known[key] = known.hexdigest()
    return _known.get(key), [_settings(modifier) for modifier in _modifiers(obj)]


def forget(mesh):
    """Read the UV maps of a mesh again the next time."""
    if not mesh.is_editmode:
        for key in [key for key in _known if key[0] == mesh.session_uid]:
            del _known[key]


def clear():
    _known.clear()


def find(obj, uv_map, slots, size):
    """The islands of the faces whose material is in one of the slots."""
    with _final_mesh(obj) as mesh:
        if uv_map not in mesh.uv_layers or not mesh.polygons:
            return NOTHING
        corners = _read(mesh, uv_map)
        mesh.calc_loop_triangles()
        triangles = _values(mesh.loop_triangles, "loops", 'i', 3).reshape(-1, 3)
    faces = np.repeat(np.arange(len(corners.starts)), corners.counts)
    uvs = corners.uvs.reshape(-1, 2).astype(np.float64)
    # Images repeat, so every face can move to the first tile.
    uvs -= np.floor(_sums(uvs, corners) / corners.counts[:, None])[faces]
    uvs *= size
    following = np.arange(len(uvs)) + 1
    following[corners.starts + corners.counts - 1] = corners.starts
    first = uvs[corners.starts][faces]
    areas = _sums(_cross(uvs - first, uvs[following] - first), corners)
    is_used = (np.isin(corners.materials, slots) & (np.abs(areas) > 1e-6))[faces]
    borders = _find_borders(uvs, following, areas[faces] > 0.0, is_used, corners)
    return Islands(borders, uvs[triangles[is_used[triangles[:, 0]]]])


def _find_borders(uvs, following, is_left, is_used, corners):
    """`is_left` tells for each corner whether its face lies to the left of the edge that starts there."""
    edges, vertices = corners.edges, corners.vertices
    own = np.flatnonzero(is_used)
    other = _across(edges, own)
    has_other = other >= 0
    # Without another face, the surface goes back into the same one, as in a mirror.
    other = np.where(has_other, other, own)
    is_same_way = vertices[other] == vertices[own]
    start, end = uvs[own], uvs[following[own]]
    to_start = np.where(is_same_way[:, None], uvs[other], uvs[following[other]])
    to_end = np.where(is_same_way[:, None], uvs[following[other]], uvs[other])
    is_mirrored = (is_left[other] == is_same_way) == is_left[own]
    is_cut = is_mirrored | (np.abs(np.hstack((start - to_start, end - to_end))) > 0.01).any(axis=1)
    is_cut &= np.abs(end - start).max(axis=1) > 0.001
    start, end, to_start, to_end, is_mirrored, is_left = (
        values[is_cut] for values in (start, end, to_start, to_end, is_mirrored, is_left[own]))
    # All borders have their island on the left.
    start, end = np.where(is_left[:, None], start, end), np.where(is_left[:, None], end, start)
    to_start, to_end = np.where(is_left[:, None], to_start, to_end), np.where(is_left[:, None], to_end, to_start)
    along, to_along = (end - start) @ (1, 1j), (to_end - to_start) @ (1, 1j)
    turn = to_along / np.where(is_mirrored, along.conj(), along)
    turn_y = np.where(is_mirrored, -1j, 1j) * turn
    return np.column_stack((
        start, end, turn.real, turn.imag, turn_y.real, turn_y.imag, to_start, np.zeros_like(start)))


def _across(edges, corners):
    """For each of the corners, the one on the other side of its edge. -1 where there is none, or more than one."""
    in_order = corners[np.argsort(edges[corners], kind='stable')]
    is_same = np.concatenate(([False], np.diff(edges[in_order]) == 0, [False]))
    first = np.flatnonzero(is_same[1:-1] & ~is_same[:-2] & ~is_same[2:])
    found = np.full(len(edges), -1)
    found[in_order[first]], found[in_order[first + 1]] = in_order[first + 1], in_order[first]
    return found[corners]


def _sums(values, corners):
    return np.add.reduceat(values, corners.starts)


def _cross(first, second):
    return first[:, 0] * second[:, 1] - first[:, 1] * second[:, 0]


def _read(mesh, uv_map):
    return _Corners(
        _values(mesh.uv_layers[uv_map].uv, "vector", 'f', 2),
        # Through the attributes, because reading `loops` takes 50 times as long.
        _values(mesh.attributes[".corner_vert"].data, "value"), _values(mesh.attributes[".corner_edge"].data, "value"),
        _values(mesh.polygons, "loop_start"), _values(mesh.polygons, "loop_total"),
        _values(mesh.polygons, "material_index"))


def _values(items, name, kind='i', count=1):
    values = np.empty(len(items) * count, kind)
    items.foreach_get(name, values)
    return values


@contextmanager
def _final_mesh(obj):
    """The mesh, with its modifiers only if they can change the UV map, because that can take a while."""
    if not _modifiers(obj):
        yield obj.data
        return
    graph = bpy.context.evaluated_depsgraph_get()
    final = obj.evaluated_get(graph)
    try:
        yield final.to_mesh(preserve_all_data_layers=True, depsgraph=graph)
    finally:
        final.to_mesh_clear()


def _modifiers(obj):
    return [modifier for modifier in obj.modifiers if modifier.show_viewport and modifier.type in _CHANGES_UVS]


def _settings(modifier):
    names = [
        name for name, info in modifier.bl_rna.properties.items()
        if not info.is_readonly and info.type != 'COLLECTION' and not name.startswith("show_")]
    values = [getattr(modifier, name) for name in names]
    inputs = [modifier[name] for name in modifier.keys()] if modifier.type == 'NODES' else []
    return [value[:] if hasattr(value, "__len__") else value for value in (*values, *inputs)]
