import math

import bpy
import pytest

from paint_system import bake
from paint_system.bake import render
from paint_system.material import find
from paint_system.nodes.geometry_layer import KINDS
from paint_system.stack.active import active_channel, active_layer

ops = bpy.ops.paint_system
SIZE = 16


@pytest.fixture
def layer(plane):
    """A Geometry layer on a plane that is turned and moved, baked to an image of numbers."""
    ops.new_geometry_layer(geometry='NORMAL')
    plane.rotation_euler.y = math.radians(90.0)
    plane.location = (0.25, 0.5, 2.0)
    bpy.context.view_layer.update()
    return active_layer(find.paint_system_tree(plane.active_material))


def color(x=0.5, y=0.5):
    obj = bpy.context.object
    channel = active_channel(find.paint_system_tree(obj.active_material))
    bake.bake_channel(obj.active_material, channel, (SIZE, SIZE), obj.data.uv_layers.active.name)
    start = (int(y * SIZE) * SIZE + int(x * SIZE)) * 4
    shown = channel.bake.image.pixels[start:start + 3]
    bake.remove_bake(channel)
    return [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in shown]


def test_normal(layer):
    assert color() == pytest.approx([1.0, 0.0, 0.0], abs=0.01)
    layer.space = 'OBJECT'
    assert color() == pytest.approx([0.0, 0.0, 1.0], abs=0.01)
    layer.normalize = True
    assert color() == pytest.approx([0.5, 0.5, 1.0], abs=0.01)


def test_flat_faces_ignore_smooth_shading():
    bpy.ops.mesh.primitive_uv_sphere_add(segments=8, ring_count=4)
    bpy.ops.object.shade_smooth()
    ops.new_geometry_layer(geometry='NORMAL')
    layer = active_layer(find.paint_system_tree(bpy.context.object.active_material))
    layer.normalize = True
    smooth = [color(x / 16, 0.6) for x in range(16)]
    layer.flat = True
    flat = [color(x / 16, 0.6) for x in range(16)]
    assert len({tuple(round(value, 2) for value in shown) for shown in flat}) < len(
        {tuple(round(value, 2) for value in shown) for shown in smooth})


def test_position(layer):
    layer.geometry = 'POSITION'
    assert color() == pytest.approx([0.25, 0.5, 1.0], abs=0.1)  # the image ends at 1
    layer.space = 'OBJECT'
    assert color(0.75, 0.25) == pytest.approx([0.5, 0.0, 0.0], abs=0.1)


def test_backfacing_is_black_on_the_front(layer):
    layer.geometry = 'BACKFACING'
    assert color() == pytest.approx([0.0, 0.0, 0.0], abs=0.01)


def test_ambient_occlusion_is_dark_where_surfaces_are_close(cube):
    ops.new_geometry_layer(geometry='AMBIENT_OCCLUSION')
    layer = active_layer(find.paint_system_tree(cube.active_material))
    assert color() == pytest.approx([1.0, 1.0, 1.0], abs=0.01)
    layer.inside = True
    layer.distance = 10.0
    assert max(color()) < 0.1


def test_ambient_occlusion_bakes_on_the_processor(layer, monkeypatch):
    devices = []
    monkeypatch.setattr(render, "_bake", lambda scene, *_: devices.append(scene.cycles.device))
    bpy.context.scene.cycles.device = 'GPU'
    color()
    assert set(devices) == {'GPU'}
    devices.clear()
    layer.geometry = 'AMBIENT_OCCLUSION'
    color()
    assert set(devices) == {'CPU'}


def test_each_kind_can_be_added_and_switched(cube):
    for kind, name, _description in KINDS:
        assert ops.new_geometry_layer(geometry=kind) == {'FINISHED'}
        layer = active_layer(find.paint_system_tree(cube.active_material))
        assert (layer.label, layer.geometry) == (f"{name} 1", kind)
