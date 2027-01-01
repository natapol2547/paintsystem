"""Layers that lie on the surface in another way than along a UV map."""
import math

import bpy
import pytest
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Euler, Vector

from paint_system import bake
from paint_system.material import find
from paint_system.paint.canvas import canvas_of
from paint_system.stack.active import active_channel, active_layer
from paint_system.stack.view import find_view

ops = bpy.ops.paint_system
SIZE = 32
BASE = pytest.approx((0.906, 0.906), abs=0.01)  # the gray of a new material


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def near(x, y, error=0.07):
    return pytest.approx((x, y), abs=error)


def baked():
    """What the active channel shows at a place on the UV map. On the picture, that is the place on the picture."""
    obj = bpy.context.object
    channel = active_channel(tree())
    bpy.context.view_layer.update()
    bake.bake_channel(obj.active_material, channel, (SIZE, SIZE), obj.data.uv_layers.active.name)
    pixels = list(channel.bake.image.pixels)
    bake.remove_bake(channel)

    def place(x, y):
        start = (int(y * SIZE) * SIZE + int(x * SIZE)) * 4
        return pixels[start], pixels[start + 1]

    return place


def picture(folder, width=64, height=64):
    """A file with a picture that gets more red to the right and more green to the top."""
    image = bpy.data.images.new("Picture", width, height)
    image.pixels = [
        value for y in range(height) for x in range(width)
        for value in ((x + 0.5) / width, (y + 0.5) / height, 0.0, 1.0)]
    image.filepath_raw = str(folder / "picture.png")
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)
    return str(folder / "picture.png")


@pytest.fixture
def camera():
    """A camera above the plane that sees just all of it, with the 3D view looking through it."""
    scene = bpy.context.scene
    data = bpy.data.cameras.new("Camera")
    data.type = 'ORTHO'
    data.ortho_scale = 2.0
    scene.camera = bpy.data.objects.new("Camera", data)
    scene.camera.location.z = 5.0
    scene.collection.objects.link(scene.camera)
    scene.render.resolution_x = scene.render.resolution_y = 100
    find_view(bpy.context)[0].region_3d.view_perspective = 'CAMERA'
    bpy.context.view_layer.update()
    return scene.camera


def test_projection(plane, camera, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path, height=32), coordinates='Projection')
    place = baked()
    assert place(0.25, 0.5) == near(0.25, 0.5)
    assert place(0.75, 0.625) == near(0.75, 0.75)
    assert place(0.5, 0.2) == BASE  # the picture is twice as wide as the view

    plane.location.x = 3.0  # it moves with the object
    assert baked()(0.25, 0.5) == near(0.25, 0.5)


def test_projection_in_perspective(plane, camera, tmp_path):
    plane.location = (0.2, 0.1, -0.5)
    plane.rotation_euler = (0.3, -0.5, 0.7)
    plane.scale = (1.0, 2.0, 1.5)
    camera.data.type = 'PERSP'
    camera.data.shift_x = 0.1
    camera.data.lens = 30.0
    camera.location = (1.0, -2.0, 4.0)
    camera.rotation_euler = Vector((1.0, -2.0, 4.0)).to_track_quat('Z', 'Y').to_euler()
    bpy.context.view_layer.update()
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Projection')
    place = baked()
    for x in range(1, 8):
        for y in range(1, 8):
            u, v = int(x / 8 * SIZE) + 0.5, int(y / 8 * SIZE) + 0.5
            point = plane.matrix_world @ Vector((2.0 * u / SIZE - 1.0, 2.0 * v / SIZE - 1.0, 0.0))
            expected = world_to_camera_view(bpy.context.scene, camera, point)
            assert 0.0 < expected.x < 1.0 and 0.0 < expected.y < 1.0
            assert place(x / 8, y / 8) == near(expected.x, expected.y, error=0.01)


@pytest.mark.parametrize("kind", ['ORTHO', 'PERSP'])
def test_projection_does_not_reach_what_faces_away(plane, camera, tmp_path, kind):
    camera.data.type = kind
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Projection')
    assert baked()(0.5, 0.5) == near(0.5, 0.5)
    camera.location.z = -5.0
    camera.rotation_euler.y = math.pi
    bpy.context.view_layer.update()
    ops.set_projection()
    assert baked()(0.5, 0.5) == BASE


def test_projection_does_not_reach_behind_the_camera(plane, camera, tmp_path):
    camera.data.type = 'PERSP'
    camera.location.z = -5.0
    bpy.context.view_layer.update()
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Projection')
    assert baked()(0.5, 0.5) == BASE


@pytest.mark.parametrize("kind", ['ORTHO', 'PERSP'])
def test_look_from_the_projection(plane, camera, tmp_path, kind):
    camera.data.type = kind
    camera.location = (1.0, -2.0, 4.0)
    camera.rotation_euler = (0.5, 0.2, 0.1)
    plane.location.x = 1.0
    plane.scale = (2.0, 3.0, 1.0)
    bpy.context.view_layer.update()
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Projection')
    assert ops.view_projection() == {'FINISHED'}
    view = find_view(bpy.context)[0].region_3d
    assert view.view_perspective == kind
    assert view.view_rotation.rotation_difference(camera.matrix_world.to_quaternion()).angle < 0.001
    # The view looks along the same line, and turns around the place on it that is closest to the mesh.
    to_view = view.view_rotation.to_matrix().inverted()
    offset = to_view @ (view.view_location - camera.location)
    assert tuple(offset.xy) == pytest.approx((0.0, 0.0), abs=0.001)
    assert (to_view @ (plane.location - view.view_location)).z == pytest.approx(0.0, abs=0.001)
    if kind == 'PERSP':
        assert -offset.z == pytest.approx(view.view_distance, abs=0.001)


def test_decal(plane, camera, tmp_path):
    camera.location.x = 0.25
    bpy.context.view_layer.update()
    ops.open_image_layer(filepath=picture(tmp_path, height=32), coordinates='Decal')
    layer = active_layer(tree())
    guide = layer.object
    assert guide.parent == plane
    assert tuple(guide.matrix_world.translation) == pytest.approx((0.25, 0.0, 0.0), abs=0.001)
    assert tuple(guide.scale) == pytest.approx((1.0, 0.5, 1.0))  # as wide as half of the plane
    place = baked()
    assert place(0.625, 0.5) == near(0.5, 0.5)
    assert place(0.75, 0.5) == near(0.75, 0.5)
    assert place(0.3, 0.5) == place(0.625, 0.7) == BASE

    guide.location.z = 0.6  # the box ends above the plane
    assert baked()(0.625, 0.5) == BASE
    ops.remove_layer()
    assert not [obj for obj in bpy.data.objects if obj.type == 'EMPTY']


def test_decal_on_a_mesh_that_is_not_in_the_middle(cube, camera, tmp_path):
    cube.location = (3.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Decal')
    guide = active_layer(tree()).object
    place = guide.matrix_world.translation
    assert max(abs(place.x - 3.0), abs(place.y), abs(place.z)) == pytest.approx(1.0, abs=0.001)


def test_mapping(plane, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path))
    layer = active_layer(tree())
    assert canvas_of(plane.active_material).image == layer.image

    layer.mapping_location.x = 0.25
    assert baked()(0.25, 0.5) == near(0.5, 0.5)
    layer.mapping_location.x = 0.0
    layer.mapping_scale.x = 2.0
    place = baked()
    assert place(0.25, 0.5) == near(0.5, 0.5)
    assert place(0.7, 0.5) == near(0.4, 0.5)  # it repeats
    layer.mapping_scale.x = 1.0
    layer.mapping_rotation.z = math.radians(90.0)
    assert baked()(0.25, 0.6) == near(0.4, 0.25)

    assert canvas_of(plane.active_material).image is None  # the brush would miss
    assert ops.convert_to_image.poll()
    ops.reset_mapping()
    assert baked()(0.25, 0.6) == near(0.25, 0.6)
    assert canvas_of(plane.active_material).image == layer.image


def test_outside_of_the_image(plane, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path))
    layer = active_layer(tree())
    layer.mapping_scale.x = 2.0
    shown = {}
    for extension in ('REPEAT', 'EXTEND', 'CLIP', 'MIRROR'):
        layer.extension = extension
        shown[extension] = baked()(0.7, 0.5)
    assert shown == {'REPEAT': near(0.4, 0.5), 'EXTEND': near(1.0, 0.5), 'CLIP': BASE, 'MIRROR': near(0.6, 0.5)}


def test_interpolation(plane, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path, width=2))
    layer = active_layer(tree())
    assert baked()(0.5, 0.5) == near(0.5, 0.5)
    layer.interpolation = 'Closest'
    assert baked()(0.45, 0.5) == near(0.25, 0.5)


def test_mapping_of_a_decal(plane, camera, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Decal')
    layer = active_layer(tree())
    left, right = baked()(0.3, 0.5), baked()(0.7, 0.5)
    layer.mapping_scale.x = 2.0
    place = baked()
    assert place(0.3, 0.5)[0] == pytest.approx(2 * left[0], abs=0.07)
    assert right != BASE and place(0.7, 0.5) == BASE  # it ends instead of repeating


def test_only_images_on_a_uv_map_can_be_painted(plane, camera, tmp_path):
    ops.open_image_layer(filepath=picture(tmp_path), coordinates='Decal')
    layer = active_layer(tree())
    assert canvas_of(plane.active_material).image is None
    ops.convert_to_image(size='CUSTOM', width=SIZE, height=SIZE)
    converted = active_layer(tree())
    assert (converted.coordinates, converted.label) == ('UV', "picture")
    assert canvas_of(plane.active_material).image == converted.image
    assert not ops.convert_to_image.poll()
    assert layer not in tree().nodes.values()


def test_fake_light(plane):
    ops.new_fake_light_layer()
    layer = active_layer(tree())
    guide = layer.object
    assert (layer.label, layer.coordinates, guide.parent) == ("Fake Light 1", 'Normal', plane)
    for angle, height in ((0.0, 1.0), (60.0, 0.5), (120.0, 0.0)):
        guide.rotation_euler = Euler((math.radians(angle), 0.0, 0.4))
        shown = baked()(0.5, 0.5)[0]
        assert (shown / 12.92 if shown < 0.04 else ((shown + 0.055) / 1.055) ** 2.4) == pytest.approx(height, abs=0.01)


def test_fake_light_follows_another_object(plane):
    ops.new_fake_light_layer()
    layer = active_layer(tree())
    shader = tree().shader_group
    sun = bpy.data.objects.new("Sun", bpy.data.lights.new("Sun", 'SUN'))
    bpy.context.collection.objects.link(sun)
    sun.rotation_mode = 'QUATERNION'
    sun.rotation_quaternion = Euler((math.radians(90.0), 0.0, 0.0)).to_quaternion()
    layer.object = sun
    assert len(shader.animation_data.drivers) == 3
    assert baked()(0.5, 0.5)[0] == pytest.approx(0.0, abs=0.01)
    plane.rotation_euler.x = math.radians(90.0)
    assert baked()(0.5, 0.5)[0] == pytest.approx(1.0, abs=0.01)
    layer.object = None
    assert len(shader.animation_data.drivers) == 0


def test_add_a_missing_guide(plane, camera):
    ops.new_texture_layer(texture='CHECKER')
    layer = active_layer(tree())
    for coordinates, display in (('Object', 'SINGLE_ARROW'), ('Normal', 'SINGLE_ARROW'), ('Decal', 'CUBE')):
        layer.object = None
        layer.coordinates = coordinates
        ops.add_guide()
        assert layer.object.empty_display_type == display


@pytest.mark.parametrize("coordinates", ['Generated', 'Camera', 'Window', 'Reflection', 'Position', 'Normal', 'Object'])
def test_other_coordinates(plane, coordinates):
    ops.new_texture_layer(texture='NOISE')
    active_layer(tree()).coordinates = coordinates
    shader = tree().shader_group
    assert all(link.is_valid for link in shader.links)
    assert not any(node.bl_idname == "ShaderNodeUVMap" for node in shader.nodes)
