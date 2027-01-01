"""Where UV maps are cut."""
import bpy
import numpy as np
import pytest

from paint_system.live import borders
from uv_meshes import add_cube, add_strip, both_sides, cube_places, square

SIZE = 100


def find(obj, slots=(0,)):
    return borders.find(obj, "UVMap", slots, (SIZE, SIZE))


def point_at(obj, pixel):
    """The point of the mesh at a place on the texture."""
    mesh = obj.data
    for polygon in mesh.polygons:
        uvs = np.array([mesh.uv_layers["UVMap"].uv[loop].vector for loop in polygon.loop_indices])
        corners = np.array([mesh.vertices[vertex].co for vertex in polygon.vertices])
        part = (pixel / SIZE - uvs[0]) @ np.linalg.inv((uvs[1] - uvs[0], uvs[3] - uvs[0]))
        if ((part >= 0.0) & (part <= 1.0)).all():
            return corners[0] + part @ (corners[1] - corners[0], corners[3] - corners[0])
    return None


def test_the_surface_goes_on_behind_every_edge_of_a_cube():
    cube = add_cube(cube_places(gap=0.02))
    assert len(find(cube).borders) == 24
    assert len(find(cube).triangles) == 12
    here, beyond = both_sides(cube, SIZE, 0.01)
    for first, second in zip(here.reshape(-1, 2), beyond.reshape(-1, 2)):
        assert np.linalg.norm(point_at(cube, first) - point_at(cube, second)) < 0.002


def test_faces_that_are_joined_on_the_texture_have_no_border_between_them():
    strip = add_strip([(0.25, 0.5, 0.2), (0.45, 0.5, 0.2)])
    assert len(find(strip).borders) == 6


def test_an_open_edge_leads_back_into_its_own_face():
    strip = add_strip([(0.5, 0.5, 0.4)])
    here, beyond = both_sides(strip, SIZE, 2.0)
    assert beyond == pytest.approx(here)


def test_the_middle_of_a_folded_uv_map_is_a_border():
    """Both halves of a mesh can lie on top of each other."""
    strip = add_strip([(0.5, 0.5, 0.4, 0, True), (0.5, 0.5, 0.4)])
    assert len(find(strip).borders) == 8


def test_faces_on_other_tiles():
    strip = add_strip([(0.9, 0.5, 0.2), (1.1, 0.5, 0.2), (-2.5, 3.5, 0.2)])
    found = find(strip)
    assert found.borders[:, :4].min() > -0.01 and found.borders[:, :4].max() < 100.01
    assert len(found.borders) == 12


def test_faces_without_an_area_or_of_another_material():
    strip = add_strip([(0.2, 0.2, 0.2), (0.5, 0.5, 0.2), (0.8, 0.8, 0.0)])
    assert len(find(strip).borders) == 8
    strip.data.materials.append(None)
    strip.data.polygons[0].material_index = 1
    assert len(find(strip).borders) == 4
    assert len(find(strip, (0, 1)).borders) == 8
    assert len(find(strip, ()).borders) == 0


def test_mesh_without_the_uv_map_or_faces():
    empty = bpy.data.objects.new("Empty", bpy.data.meshes.new("Empty"))
    assert len(find(empty).borders) == 0
    empty.data.uv_layers.new(name="UVMap")
    assert len(find(empty).borders) == 0


def test_modifiers_that_move_uvs():
    strip = add_strip([(0.2, 0.2, 0.2)])
    strip.modifiers.new("Smooth", 'SUBSURF').levels = 2
    before = borders.fingerprint(strip, "UVMap")
    assert len(find(strip).borders) == 4
    mirror = strip.modifiers.new("Mirror", 'MIRROR')
    mirror.offset_u = 0.5
    bpy.context.view_layer.update()
    places = find(strip).borders[:, 0]
    assert places.min() < 30.0 and places.max() > 70.0
    with_mirror = borders.fingerprint(strip, "UVMap")
    assert with_mirror != before
    mirror.offset_u = 0.4
    assert borders.fingerprint(strip, "UVMap") != with_mirror
    mirror.show_viewport = False
    assert borders.fingerprint(strip, "UVMap") == before


def test_fingerprint():
    strip = add_strip([(0.2, 0.2, 0.2), (0.5, 0.5, 0.2)])
    mesh = strip.data
    before = borders.fingerprint(strip, "UVMap")

    def changed():
        borders.forget(mesh)
        return borders.fingerprint(strip, "UVMap") != before

    mesh.vertices[0].co.z = 3.0
    assert not changed()
    bpy.ops.object.mode_set(mode='EDIT')
    assert not changed()
    bpy.ops.object.mode_set(mode='OBJECT')
    assert not changed()
    mesh.uv_layers["UVMap"].uv.foreach_set("vector", np.ravel([square(0.5, 0.5, 0.1)] * 2).astype(np.float32))
    assert changed()
