"""Results of filter layers, compared with a bake of the layers below them."""
import bpy
import numpy as np
import pytest

from paint_system.compiler import presets
from paint_system.live import borders, result
from paint_system.material import find
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, select
from pictures import SIZE, bake, largest_difference, paint

IMAGE = "PaintSystemImageLayerNode"
SOLID = "PaintSystemSolidColorLayerNode"
GROUP = "PaintSystemNodeGroupLayerNode"
GEOMETRY = "PaintSystemGeometryLayerNode"
ADJUSTMENT = "PaintSystemAdjustmentLayerNode"
FILTER = "PaintSystemFilterLayerNode"

pytestmark = pytest.mark.usefixtures("graphics")


@pytest.fixture
def material(plane):
    return plane.active_material


@pytest.fixture
def tree(material):
    return find.paint_system_tree(material)


def add_filter(tree, **settings):
    """Without other settings, one that changes nothing."""
    layer = edit.add_layer(tree, FILTER, "Filter", **{"filter": 'SHARPEN', "amount": 0.0, **settings})
    layer.result.uv_map = "UVMap"
    return layer


def make(tree, size=(SIZE, SIZE)):
    """Make all filters of the active channel."""
    for layer_filter in result.read(active_channel(tree)):
        assert result.make(layer_filter, size, bakes=True)


def check(material, layer, limit=1.5):
    """Compare the result of a filter that changes nothing with a bake of what is below."""
    tree = find.paint_system_tree(material)
    layer.size = str(512)
    make(tree)
    made = images.read(layer.result.image)
    layer.mute = True
    assert largest_difference(made, bake(material, active_channel(tree))) < limit
    layer.mute = False
    assert largest_difference(made, bake(material, active_channel(tree))) < limit


def link_base(material, node, output=0):
    tree = material.node_tree
    tree.links.new(node.outputs[output], find.group_node(material).inputs["Color"])


def test_base_color(material, tree):
    find.group_node(material).inputs["Color"].default_value = (0.1, 0.4, 0.7, 1.0)
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    check(material, add_filter(tree))


def test_base_image_with_nodes(material, tree):
    nodes, links = material.node_tree.nodes, material.node_tree.links
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = paint("Base", 3)["image"]
    hue = nodes.new("ShaderNodeHueSaturation")
    hue.inputs["Saturation"].default_value = 0.4
    links.new(texture.outputs["Color"], hue.inputs["Color"])
    link_base(material, hue)
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    layer = add_filter(tree)
    found, = result.read(active_channel(tree))
    assert found.size == (SIZE, SIZE) and texture.image in found.uses
    assert result.bake_seconds(found) == 0.0
    check(material, layer)


def test_base_that_needs_cycles(material, tree):
    link_base(material, material.node_tree.nodes.new("ShaderNodeTexChecker"))
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    layer = add_filter(tree)
    found, = result.read(active_channel(tree))
    assert result.bake_seconds(found) is None
    assert not result.make(found, (SIZE, SIZE), bakes=False)
    check(material, layer, limit=3.0)


@pytest.mark.parametrize("texture", ['NOISE', 'CHECKER', 'GRADIENT'])
def test_textures(material, tree, texture):
    edit.add_layer(tree, GROUP, texture, node_group=presets.texture(texture), uv_map="UVMap", opacity=0.6)
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    check(material, add_filter(tree), limit=3.0)


def test_adjustment_that_needs_cycles(material, tree):
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2))
    edit.add_layer(tree, ADJUSTMENT, "Turn", adjustment='VECTOR_TRANSFORM', convert_from='OBJECT', convert_to='WORLD')
    bpy.context.object.rotation_euler.z = 1.0
    bpy.context.view_layer.update()
    check(material, add_filter(tree), limit=3.0)


def test_pictures_are_kept_until_their_layer_changes(tree):
    checker = edit.add_layer(tree, GROUP, "Checker", node_group=presets.texture('CHECKER'), uv_map="UVMap")
    paint_layer = edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    add_filter(tree)
    make(tree)

    def seconds():
        found, = result.read(active_channel(tree))
        return result.bake_seconds(found)

    assert seconds() == 0.0
    paint_layer.opacity = 0.2
    checker.opacity = 0.8
    assert seconds() == 0.0
    node = next(node for node in checker.node_group.nodes if node.bl_idname == "ShaderNodeTexChecker")
    node.inputs["Scale"].default_value = 9.0
    assert seconds() > 0.0


def test_pictures_follow_the_uv_map(plane, tree):
    edit.add_layer(tree, GROUP, "Noise", node_group=presets.texture('NOISE'), coordinates='Object')
    add_filter(tree)
    make(tree)
    plane.data.uv_layers[0].data[0].uv = (0.5, 0.5)
    borders.forget(plane.data)
    found, = result.read(active_channel(tree))
    assert result.bake_seconds(found) > 0.0


def test_filters_of_different_sizes_keep_their_pictures(tree):
    edit.add_layer(tree, GROUP, "Noise", node_group=presets.texture('NOISE'), uv_map="UVMap")
    lower, upper = add_filter(tree, size='512', opacity=0.5), add_filter(tree, size='1024', opacity=0.5)

    def make_all():
        for layer_filter in result.read(active_channel(tree)):
            result.make(layer_filter, layer_filter.size, bakes=True)
        return [result.bake_seconds(layer_filter) for layer_filter in result.read(active_channel(tree))]

    def sizes():
        return {size for _tree, _output, _uv_map, size in result._pictures}

    assert make_all() == [0.0, 0.0]
    assert sizes() == {(512, 512), (1024, 1024)}
    upper.size = '2048'
    assert make_all() == [0.0, 0.0]
    assert sizes() == {(512, 512), (2048, 2048)}


def test_filter_on_a_filter(material, tree):
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2))
    lower = add_filter(tree)
    edit.add_layer(tree, SOLID, "Tint", color=(0.9, 0.2, 0.1, 0.5))
    upper = add_filter(tree)
    found = result.read(active_channel(tree))
    assert [filter.layer for filter in found] == [lower, upper]
    make(tree)
    lower.result.image.scale(8, 8)  # a preview
    assert [filter.size for filter in result.read(active_channel(tree))] == [(SIZE, SIZE)] * 2
    check(material, upper, limit=3.0)


def test_blur(tree):
    """A blur of one point is a bell curve as wide as the radius."""
    image = images.new("Point", 128, 128, is_data=True)
    pixels = np.zeros((128, 128, 4), dtype=np.float32)
    pixels[..., 3] = 1.0
    pixels[60:68, 60:68, :3] = 1.0
    image.pixels.foreach_set(pixels.ravel())
    edit.add_layer(tree, IMAGE, "Point", image=image)
    for radius in (4.0, 12.0, 24.0):
        layer = add_filter(tree, filter='BLUR', radius=radius)
        layer.result.uv_map = "UVMap"
        make(tree, (128, 128))
        row = to_linear(images.read(layer.result.image)[..., 0]).sum(axis=0)
        x = np.arange(128) - 63.5
        width = np.sqrt((row * x ** 2).sum() / row.sum())
        # A square of 8 pixels is 8 / sqrt(12) wide, and that adds to the blur.
        assert width == pytest.approx(np.hypot(radius, 8 / np.sqrt(12)), rel=0.06)
        edit.remove_layer(tree, layer)


def add_picture(tree, pixels):
    image = images.new("Picture", *pixels.shape[1::-1])
    image.pixels.foreach_set(np.dstack((pixels, np.ones(pixels.shape[:2]))).astype(np.float32).ravel())
    edit.add_layer(tree, IMAGE, "Picture", image=image, uv_map="UVMap")


def made_by(tree, layer, size):
    make(tree, size)
    return images.read(layer.result.image)[..., :3]


def test_brush_strokes(tree):
    """They show the picture in every size, in a way that only depends on the settings."""
    ramp = np.linspace(0.1, 0.9, 256)
    picture = np.stack(np.broadcast_arrays(ramp, ramp[:, None], 0.5), axis=-1)
    add_picture(tree, picture)
    layer = add_filter(tree, filter='STROKES', stroke_lightness=0.0)
    made = made_by(tree, layer, (256, 256))
    assert 0.002 < np.abs(made - picture).mean() < 0.02
    small = made_by(tree, layer, (128, 128))
    assert np.abs(small - made.reshape(128, 2, 128, 2, 3).mean(axis=(1, 3))).mean() < 0.01
    assert (made_by(tree, layer, (256, 256)) == made).all()
    layer.seed = 1
    assert np.abs(made_by(tree, layer, (256, 256)) - made).mean() > 0.002


def test_oil_paint(tree):
    """Edges stay sharp while small differences go away."""
    picture = np.full((256, 256, 3), 0.3)
    picture[:, 128:] = 0.7
    noise = np.random.default_rng(1).uniform(-0.1, 0.1, (256, 256, 1))
    add_picture(tree, picture + noise)
    made = made_by(tree, add_filter(tree, filter='OIL', oil_radius=8.0), (256, 256))
    away = np.abs(made - picture)[20:-20, 20:-20, 0]
    assert away.mean() < 0.02
    assert (away[:, :108 - 3].max(), away[:, 108 + 3:].max()) < (0.08, 0.08)


def to_linear(color):
    return np.where(color < 0.04045, color / 12.92, ((color + 0.055) / 1.055) ** 2.4)


def test_size_of_the_result(tree):
    """Like the largest image that covers the UV map. A small decal says nothing about that."""
    def size():
        found, = result.read(active_channel(tree))
        return found.size

    decal = edit.add_layer(tree, IMAGE, "Decal", image=images.new("Decal", 64, 64), coordinates='Decal')
    layer = add_filter(tree)
    assert size() == result.DEFAULT_SIZE
    decal.image.scale(4096, 4096)
    assert size() == (4096, 4096)
    select(tree, decal)
    edit.add_layer(tree, IMAGE, "Small", image=images.new("Small", 256, 128), uv_map="UVMap")
    edit.add_layer(tree, IMAGE, "Large", image=images.new("Large", 512, 512), uv_map="UVMap")
    assert size() == (512, 512)
    layer.size = '1024'
    assert size() == (1024, 1024)


@pytest.mark.parametrize("settings", [
    {"node_group": "DISTANCE"}, {"coordinates": 'Camera'}, {"coordinates": 'Window'}, {"coordinates": 'Reflection'}])
def test_layers_that_follow_the_camera(tree, settings):
    layer = edit.add_layer(tree, GROUP, "Noise", node_group=presets.texture('NOISE'), uv_map="UVMap")
    add_filter(tree)
    found, = result.read(active_channel(tree))
    assert not result.follows_camera(found)
    for name, value in settings.items():
        setattr(layer, name, presets.gradient(value) if name == "node_group" else value)
    found, = result.read(active_channel(tree))
    assert result.follows_camera(found)
