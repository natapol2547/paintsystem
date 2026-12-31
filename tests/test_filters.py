from types import SimpleNamespace

import bpy
import numpy as np
import pytest

from paint_system.material import find
from paint_system.paint import brush, filters
from paint_system.stack import edit, images
from paint_system.stack.active import active_layer, select
from paint_system.stack.read import mask_of

ops = bpy.ops.paint_system
IMAGE = "PaintSystemImageLayerNode"
MASK = "PaintSystemImageMaskNode"
RED = (1.0, 0.0, 0.0, 1.0)
CLEAR = (0.0, 0.0, 0.0, 0.0)


@pytest.fixture
def layer(plane):
    tree = find.paint_system_tree(plane.active_material)
    return edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 8, 8, color=RED), uv_map="UVMap")


def corner(image):
    return pytest.approx(tuple(image.pixels[:4]), abs=0.005)


def square(size=32):
    """A red square with nothing around it."""
    pixels = np.zeros((size, size, 4), dtype=np.float32)
    pixels[8:24, 8:24] = RED
    return pixels


def test_blur_keeps_the_color_of_the_paint():
    blurred = filters.blur(square(), 2.0)
    visible = blurred[..., 3] > 0.01
    assert visible.sum() > 16 * 16
    np.testing.assert_allclose(blurred[visible][:, :3], np.broadcast_to(RED[:3], (visible.sum(), 3)), atol=1e-4)
    assert blurred[..., 3].sum() == pytest.approx(16 * 16, rel=0.001)


def test_blur_goes_the_same_way_in_every_direction():
    alpha = filters.blur(square(), 3.0)[..., 3]
    for other in (alpha.T, alpha[::-1], alpha[:, ::-1]):
        np.testing.assert_allclose(alpha, other, atol=1e-6)


def test_blur_leaves_an_even_image_as_it_is():
    even = filters.fill(square(100), (0.25, 0.5, 0.75, 1.0))
    np.testing.assert_allclose(filters.blur(even, 10.0), even, atol=1e-5)


def test_sharpen_pushes_the_edge_apart():
    step = filters.fill(square(), (0.25, 0.25, 0.25, 1.0))
    step[:, 16:, :3] = 0.75
    sharpened = filters.sharpen(step, 1.0)
    assert sharpened[16, 15, 0] < 0.25 and sharpened[16, 16, 0] > 0.75
    np.testing.assert_allclose(sharpened[16, [0, 31]], step[16, [0, 31]], atol=1e-4)


def test_fill_with_the_brush_color(layer):
    ops.fill_image(color=(0.0, 0.5, 1.0, 1.0))
    assert corner(layer.image) == (0.0, 0.5, 1.0, 1.0)


@pytest.mark.parametrize("unified", [True, False])
def test_the_brush_color_is_the_one_on_screen(unified):
    tool = bpy.data.brushes.new("Brush", mode='TEXTURE_PAINT')
    context = painting_with(tool)
    shared = context.tool_settings.image_paint.unified_paint_settings
    for switch in (tool, shared):
        if "use_unified_color" in switch.bl_rna.properties:
            switch.use_unified_color = unified
            break
    tool.color, shared.color = (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)
    gray = 0.735 if bpy.app.version >= (5, 0, 0) else 0.5
    assert tuple(brush.color(context)) == pytest.approx([1.0 if unified else gray] * 3, abs=0.001)


def painting_with(tool):
    """A context with a brush, which bpy cannot choose without the brush assets of the full app."""
    settings = bpy.context.tool_settings
    shared = getattr(settings, "unified_paint_settings", None) or settings.image_paint.unified_paint_settings
    return SimpleNamespace(tool_settings=SimpleNamespace(
        image_paint=SimpleNamespace(brush=tool, unified_paint_settings=shared)))


def test_locked_alpha_is_kept(layer):
    layer.image.pixels = [1.0, 0.0, 0.0, 0.5] * 64
    layer.lock_alpha = True
    ops.fill_image(color=(0.0, 1.0, 0.0, 1.0))
    assert corner(layer.image) == (0.0, 1.0, 0.0, 0.5)
    assert not ops.clear_image.poll()


def test_clear(layer):
    ops.clear_image()
    assert corner(layer.image) == CLEAR


def test_invert_chosen_channels(layer):
    ops.invert_image(blue=False)
    assert corner(layer.image) == (0.0, 1.0, 0.0, 1.0)


def test_filters_change_the_mask_while_it_is_active(layer):
    tree = layer.id_data
    edit.add_mask(tree, layer, MASK, "Mask", image=images.new("Mask", 8, 8, color=(1.0, 1.0, 1.0, 1.0), is_data=True))
    ops.invert_image()
    assert corner(mask_of(layer).image) == (0.0, 0.0, 0.0, 1.0)
    assert mask_of(layer).image.colorspace_settings.is_data
    assert corner(layer.image) == RED
    assert not ops.clear_image.poll()


def test_every_user_of_the_image_gets_the_result(layer):
    other = edit.add_layer(layer.id_data, IMAGE, "Other", image=layer.image)
    select(layer.id_data, layer)
    ops.clear_image()
    assert other.image == layer.image


def test_resize(layer):
    layer.image.pixels = [0.0, 1.0, 0.0, 1.0] * 64
    ops.resize_image(scale='2')
    assert tuple(layer.image.size) == (16, 16)
    assert corner(layer.image) == (0.0, 1.0, 0.0, 1.0)
    ops.resize_image(scale='CUSTOM', width=4, height=6)
    assert tuple(layer.image.size) == (4, 6)
    ops.invert_image()
    assert tuple(layer.image.size) == (4, 6)
    assert corner(layer.image) == (1.0, 0.0, 1.0, 1.0)


def test_images_with_more_than_8_bits(layer):
    layer.image = bpy.data.images.new("Float", 4, 4, alpha=True, float_buffer=True)
    layer.image.pixels = [1.0, 0.0, 0.0, 0.5] * 16  # half transparent (2, 0, 0)
    ops.blur_image()
    assert layer.image.is_float
    assert corner(layer.image) == (1.0, 0.0, 0.0, 0.5)
    ops.fill_image(color=(0.735, 0.0, 0.0, 0.5))
    assert corner(layer.image) == (0.25, 0.0, 0.0, 0.5)


def test_undo_and_redo(layer):
    bpy.ops.ed.undo_push()
    ops.invert_image('EXEC_DEFAULT', True)
    bpy.ops.ed.undo()
    tree = find.paint_system_tree(bpy.context.object.active_material)
    assert corner(active_layer(tree).image) == RED
    bpy.ops.ed.redo()
    tree = find.paint_system_tree(bpy.context.object.active_material)
    assert corner(active_layer(tree).image) == (0.0, 1.0, 1.0, 1.0)


def test_the_file_of_an_image_is_left_alone(layer, tmp_path):
    path = tmp_path / "paint.png"
    images.export(layer.image, path)
    before = path.read_bytes()
    layer.image = bpy.data.images.load(str(path))
    ops.clear_image()
    assert corner(layer.image) == CLEAR
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "file.blend"))
    assert path.read_bytes() == before


def test_a_missing_file(layer):
    layer.image = bpy.data.images.new("Gone", 4, 4)
    layer.image.source = 'FILE'
    layer.image.filepath = "/nowhere/gone.png"
    with pytest.raises(RuntimeError, match="Its file may be missing"):
        ops.clear_image()


def test_only_images_have_filters(layer):
    ops.new_solid_color_layer()
    assert not ops.invert_image.poll()
    select(layer.id_data, layer)
    assert ops.invert_image.poll()
    layer.lock = True
    assert not ops.invert_image.poll()


def test_filters_change_what_linked_layers_share(layer):
    ops.copy_layer()
    ops.paste_linked_layers()
    ops.clear_image()
    assert corner(layer.image) == CLEAR
    assert active_layer(layer.id_data) != layer
