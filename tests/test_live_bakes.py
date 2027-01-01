"""Baked images that follow the layers, compared with a bake by Cycles."""
import bpy
import numpy as np
import pytest

from paint_system import bake, live
from paint_system.bake.outdated import is_outdated
from paint_system.compiler.read import shown_images
from paint_system.live import result
from paint_system.material import find
from paint_system.nodes.channel import new_channel
from paint_system.paint.canvas import canvas_of
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel
from paint_system.stack.read import layers, top_slot
from pictures import SIZE, largest_difference, paint, to_screen
from pictures import bake as bake_layers

IMAGE = "PaintSystemImageLayerNode"
SOLID = "PaintSystemSolidColorLayerNode"
FILTER = "PaintSystemFilterLayerNode"

ops = bpy.ops.paint_system


@pytest.fixture
def material(plane):
    return plane.active_material


@pytest.fixture
def tree(material):
    return find.paint_system_tree(material)


def start(material, channel, size=(SIZE, SIZE)):
    """Bake a channel, and let that follow the layers from then on."""
    bake.bake_channel(material, channel, size, "UVMap")
    channel.bake.auto_update = True
    return channel.bake.image


def update(channel, size=None):
    for index in range(len(result.read(channel))):
        recipe = result.read(channel)[index]  # again, because a filter shows as soon as it is made
        assert result.make(recipe, size or recipe.size, bakes=True)
    live.mark_up_to_date(channel)
    made = images.read(channel.bake.image)
    if channel.bake.image.is_float:
        made[..., :3] = to_screen(made[..., :3] / np.maximum(made[..., 3:], 1e-6))
    return made


def check(material, channel, limit=1.5):
    made = update(channel)
    channel.use_bake = False
    baked = bake_layers(material, channel)
    assert np.abs(made[..., 3] - baked[..., 3]).max() * 255.0 < limit
    assert largest_difference(made, baked) < limit


def change_layers(tree, **settings):
    edit.add_layer(tree, IMAGE, "Lower", **paint("Lower", 2), opacity=0.7)
    edit.add_layer(tree, IMAGE, "Upper", **paint("Upper", 3), blend_mode='MULTIPLY', **settings)


@pytest.mark.usefixtures("graphics")
@pytest.mark.parametrize("is_float", [False, True])
def test_layers(material, tree, is_float):
    channel = active_channel(tree)
    image = start(material, channel)
    if is_float:
        channel.bake.image = image = bpy.data.images.new("Float", SIZE, SIZE, alpha=True, float_buffer=True)
    change_layers(tree)
    check(material, channel)
    assert channel.bake.image == image and not is_outdated(material, channel)


@pytest.mark.usefixtures("graphics")
def test_transparent_places(material, tree):
    channel = active_channel(tree)
    start(material, channel)
    change_layers(tree)
    layers(top_slot(channel))[-1].mute = True  # the Base layer
    check(material, channel)


@pytest.mark.usefixtures("graphics")
def test_channel_without_alpha(material, tree):
    channel = active_channel(tree)
    start(material, channel)
    change_layers(tree)
    channel.use_alpha = False
    check(material, channel)


@pytest.mark.usefixtures("graphics")
def test_everything_is_hidden(material, tree):
    channel = active_channel(tree)
    start(material, channel)
    for layer in layers(top_slot(channel)):
        layer.mute = True
    assert not update(channel).any()


@pytest.mark.usefixtures("graphics")
def test_space_without_faces(material, tree):
    """Only a margin of 4 pixels around the island has a color, as in a bake by Cycles."""
    uv_map = bpy.context.object.data.uv_layers.active
    for loop in uv_map.data:
        loop.uv = 0.25 + loop.uv.x / 2.0, 0.25 + loop.uv.y / 2.0
    channel = active_channel(tree)
    edit.add_layer(tree, SOLID, "Red", color=(1.0, 0.0, 0.0, 1.0))
    start(material, channel)
    made = update(channel)
    row = SIZE // 2
    assert (made[row, 12:52] == made[row, row]).all()
    assert not made[row, :11].any() and not made[row, 53:].any()


@pytest.mark.usefixtures("graphics")
@pytest.mark.parametrize("settings", [
    {"name": "Roughness", "identifier": "roughness", "paints": "Roughness", "type": 'VALUE', "color_space": 'NON_COLOR'},
    {"name": "Normal", "type": 'VECTOR', "color_space": 'NON_COLOR'},
    {"name": "Data", "type": 'COLOR', "color_space": 'NON_COLOR'},
], ids=lambda settings: settings["name"])
def test_other_channels(material, tree, settings):
    channel = new_channel(tree, **settings)
    start(material, channel)
    check(material, channel)


@pytest.mark.usefixtures("graphics")
def test_filter_in_a_live_bake(material, tree):
    channel = active_channel(tree)
    change_layers(tree)
    filtered = edit.add_layer(tree, FILTER, "Blur", filter='BLUR')
    filtered.result.uv_map = "UVMap"
    edit.add_layer(tree, SOLID, "Solid", color=(1.0, 0.0, 0.0, 1.0), opacity=0.3)
    start(material, channel)
    check(material, channel)


def test_layers_stay_open_to_changes(material, tree):
    """Blender reports changes only of what a material uses, so the layers have to stay in the shader."""
    channel = active_channel(tree)
    layer = edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2))
    image = start(material, channel)
    assert shown_images(tree.shader_group) == {image}
    assert {node.image for node in tree.shader_group.nodes if node.type == 'TEX_IMAGE'} == {image, layer.image}
    assert canvas_of(material).image == layer.image
    channel.bake.auto_update = False
    assert {node.image for node in tree.shader_group.nodes if node.type == 'TEX_IMAGE'} == {image}
    assert canvas_of(material).image is None


def test_size_is_kept_while_a_preview_shows(material, tree):
    channel = active_channel(tree)
    image = start(material, channel, (48, 32))
    image.scale(8, 8)
    recipe, = result.read(channel)
    assert recipe.size == channel.bake.full_size() == (48, 32)


def test_size_of_bakes_from_earlier_builds(material, tree):
    channel = active_channel(tree)
    bake.bake_channel(material, channel, (48, 32), "UVMap")
    channel.bake.size = 0, 0
    channel.bake.auto_update = True
    channel.bake.image.scale(8, 8)
    assert channel.bake.full_size() == (48, 32)


def test_bake_is_up_to_date_until_a_change(material, tree):
    channel = active_channel(tree)
    layer = edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2))
    assert ops.bake_channel(size='CUSTOM', width=32, height=32) == {'FINISHED'}
    channel.bake.auto_update = True
    recipe, = result.read(channel)
    assert recipe.fingerprint == channel.bake.fingerprint and not is_outdated(material, channel)
    layer.opacity = 0.5
    recipe, = result.read(channel)
    assert recipe.fingerprint != channel.bake.fingerprint and is_outdated(material, channel)


def test_live_bake_is_kept_in_the_file(material, tree, tmp_path):
    image = start(material, active_channel(tree))
    image.pixels[0] = 0.25
    path = str(tmp_path / "live.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    image = active_channel(find.paint_system_tree(bpy.context.object.active_material)).bake.image
    assert image.pixels[0] == pytest.approx(0.25, abs=0.01)
