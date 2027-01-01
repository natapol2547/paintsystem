"""Layers with colors from the object or the mesh, and adjustments."""
import bpy
import pytest

from paint_system import bake
from paint_system.material import find
from paint_system.stack import edit
from paint_system.stack.active import active_channel, active_layer

ops = bpy.ops.paint_system
SIZE = 8


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def color(x=0.5, y=0.5):
    obj = bpy.context.object
    channel = active_channel(tree())
    bake.bake_channel(obj.active_material, channel, (SIZE, SIZE), obj.data.uv_layers.active.name)
    start = (int(y * SIZE) * SIZE + int(x * SIZE)) * 4
    shown = channel.bake_image.pixels[start:start + 3]
    bake.remove_bake(channel)
    return [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in shown]


@pytest.mark.parametrize("adjustment, settings, expected", [
    ('HUE_SATURATION', {"saturation": 0.0}, [0.5, 0.5, 0.5]),
    ('BRIGHTNESS_CONTRAST', {"brightness": 0.25}, [0.75, 0.25, 0.25]),
    ('GAMMA', {"gamma": 2.0}, [0.25, 0.0, 0.0]),
    ('INVERT', {}, [0.5, 1.0, 1.0]),
    ('BLACK_AND_WHITE', {}, [0.106, 0.106, 0.106]),
    ('MAP_RANGE', {"to_min": 1.0, "to_max": 0.5}, [0.75, 1.0, 1.0]),
    ('MAP_RANGE', {"from_max": 0.25}, [1.0, 0.0, 0.0]),
    ('VECTOR_TRANSFORM', {"vector_type": 'POINT'}, [0.25, 0.0, 0.0]),
])
def test_adjustments(plane, adjustment, settings, expected):
    edit.add_layer(tree(), "PaintSystemSolidColorLayerNode", "Red", color=(0.5, 0.0, 0.0, 1.0))
    ops.new_adjustment_layer(adjustment=adjustment)
    plane.scale = (2.0, 2.0, 2.0)
    bpy.context.view_layer.update()
    for name, value in settings.items():
        setattr(active_layer(tree()), name, value)
    assert color() == pytest.approx(expected, abs=0.01)
