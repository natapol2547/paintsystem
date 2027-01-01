"""Meshes of square faces that are placed freely on the texture."""
import bpy
import numpy as np

from paint_system.live import borders
from paint_system.material import setup


def square(x, y, side, turns=0, is_mirrored=False):
    """The UVs of a square face around a place. Each turn is a quarter."""
    corners = np.roll(np.array([(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]) * side, turns, axis=0)
    return (corners * (-1, 1) if is_mirrored else corners) + (x, y)


def add_mesh(points, faces, uvs):
    """An object with a material that has Paint System."""
    mesh = bpy.data.meshes.new("Mesh")
    mesh.from_pydata(points, [], faces)
    mesh.uv_layers.new(name="UVMap").uv.foreach_set("vector", np.ravel(uvs).astype(np.float32))
    obj = bpy.data.objects.new("Mesh", mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    setup.ensure_tree(obj)
    return obj


def add_cube(places):
    """A cube of 2 m, with the UVs of `square` for each face."""
    bpy.ops.mesh.primitive_cube_add(size=2.0)
    cube = bpy.context.object.data
    return add_mesh(
        [tuple(vertex.co) for vertex in cube.vertices], [tuple(polygon.vertices) for polygon in cube.polygons],
        [square(*place) for place in places])


def add_strip(places):
    """Squares of 1 m in a row."""
    points = [(x, y, 0.0) for x in range(len(places) + 1) for y in (0.0, 1.0)]
    faces = [(2 * x, 2 * x + 2, 2 * x + 3, 2 * x + 1) for x in range(len(places))]
    return add_mesh(points, faces, [square(*place) for place in places])


def cube_places(gap):
    """Islands that are turned, mirrored and of two sizes."""
    large, small = 0.33 - gap, 0.28
    grid = [(0.17 + column * 0.33, 0.17 + row * 0.33, large) for row in range(2) for column in range(3)]
    grid[5] = (0.85, 0.85, small)
    turns = [(0, False), (1, False), (2, True), (3, False), (1, True), (2, False)]
    return [(*place, *turn) for place, turn in zip(grid, turns)]


def positions(obj, size):
    """For each pixel, which point of the mesh it shows, and whether it shows one."""
    mesh = obj.data
    pixels = np.dstack(np.meshgrid(*[(np.arange(size) + 0.5) / size] * 2))
    points, is_shown = np.zeros((size, size, 3)), np.zeros((size, size), bool)
    for polygon in mesh.polygons:
        uvs = np.array([mesh.uv_layers["UVMap"].uv[loop].vector for loop in polygon.loop_indices])
        corners = np.array([mesh.vertices[vertex].co for vertex in polygon.vertices])
        part = (pixels - uvs[0]) @ np.linalg.inv((uvs[1] - uvs[0], uvs[3] - uvs[0]))
        inside = ((part > 0.0) & (part < 1.0)).all(axis=2)
        points[inside] = (corners[0] + part @ (corners[1] - corners[0], corners[3] - corners[0]))[inside]
        is_shown |= inside
    return points, is_shown


def both_sides(obj, size, depth):
    """Places in pixels along all borders, `depth` inside of them, and those at the same depth on the other side."""
    rows = borders.find(obj, "UVMap", [0], (size, size)).borders
    start, end, turn_x, turn_y, to_start = rows[:, :10].reshape(-1, 5, 2).transpose(1, 0, 2)
    along = end - start
    inward = along[:, ::-1] * (-1, 1) / np.linalg.norm(along, axis=1, keepdims=True)
    parts = np.linspace(0.1, 0.9, 33)[:, None, None]
    here = along * parts + inward * depth
    beyond = along * parts - inward * depth
    return start + here, to_start + turn_x * beyond[..., :1] + turn_y * beyond[..., 1:]
