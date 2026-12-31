import itertools

import bpy
import numpy as np
import pytest

from paint_system.material import find
from paint_system.paint import brush, history
from paint_system.stack.active import active_layer
from paint_system.ui.color_window import draw, models, picker

ops = bpy.ops.paint_system
RED, GREEN, BLUE = (0.8, 0.1, 0.05), (0.1, 0.7, 0.2), (0.0, 0.2, 0.9)
PICKERS = [picker.make(name, okhsl) for name in (
    'CIRCLE_HSV', 'CIRCLE_HSL', 'SQUARE_SV', 'SQUARE_HS', 'SQUARE_HV') for okhsl in (False, True)]
START = (0.0, 0.0, 0.0)


def about(color, tolerance=0.002):
    return pytest.approx(tuple(color), abs=tolerance)


def brush_color(name="color"):
    return tuple(brush.color(bpy.context, name))


@pytest.fixture(params=[True, False], ids=["shared", "own"])
def painting(cube, request):
    """Texture Paint on an image layer, with a color that brushes share or that this brush has for itself."""
    ops.new_image_layer(size='CUSTOM', width=4, height=4)
    ops.toggle_paint_mode()
    settings = bpy.context.scene.tool_settings
    if settings.image_paint.brush is None:
        settings.image_paint.brush = bpy.data.brushes.new("Draw", mode='TEXTURE_PAINT')
    shared = getattr(settings.image_paint, "unified_paint_settings", None) or settings.unified_paint_settings
    own = settings.image_paint.brush
    (own if "use_unified_color" in own.bl_rna.properties else shared).use_unified_color = request.param
    return shared if request.param else own


@pytest.mark.parametrize("model", [models.HSV, models.HSL, models.OKHSL], ids=["HSV", "HSL", "Okhsl"])
def test_colors_survive_the_way_to_a_model_and_back(model):
    colors = np.array(list(itertools.product((0.0, 0.2, 0.5, 0.8, 1.0), repeat=3)))
    values = np.array([model.from_rgb(color) for color in colors])
    assert values.min() >= 0.0 and values.max() <= 1.0
    assert np.abs(model.to_rgb(*values.T) - colors).max() < 0.004


def test_okhsl_matches_its_reference():
    assert models.OKHSL.from_rgb((1.0, 0.0, 0.0)) == about((0.0812052, 1.0, 0.5680847), 1e-4)
    assert models.OKHSL.from_rgb((0.5, 0.5, 0.5)) == about((0.0, 0.0, 0.5337598), 1e-4)


def test_full_saturation_in_okhsl_reaches_the_end_of_srgb():
    hue, lightness = np.meshgrid(np.linspace(0.0, 1.0, 60), np.linspace(0.05, 0.95, 20))
    colors = models.OKHSL.to_rgb(hue, 1.0, lightness)
    assert np.minimum(colors.min(axis=-1), 1.0 - colors.max(axis=-1)).max() < 0.02


@pytest.mark.parametrize("okhsl", [False, True])
def test_red_is_at_the_bottom_of_a_circle_as_in_blender(okhsl):
    circle = picker.make('CIRCLE_HSV', okhsl)
    assert circle.model.to_rgb(*picker.field_to_values(circle, (0.0, 0.0, 1.0), 0.5, 0.0)) == about(
        circle.model.to_rgb(0.0, 1.0, 1.0))


@pytest.mark.parametrize("each", PICKERS)
def test_a_color_is_picked_where_it_is_shown(each):
    for color in (RED, GREEN, BLUE):
        values = picker.values_of(each, color, START)
        x, y = picker.values_to_field(each, values)
        assert each.model.to_rgb(*picker.field_to_values(each, values, x, y)) == about(color)
        assert each.model.to_rgb(*picker.bar_to_values(each, values, values[each.bar])) == about(color)

        size = 200
        shown = picker.draw_field(each, values, size)[min(int(y * size), size - 1), min(int(x * size), size - 1)]
        assert shown == about(color, 0.05)


@pytest.mark.parametrize("each", PICKERS)
def test_black_and_gray_keep_the_hue(each):
    values = picker.values_of(each, RED, START)
    hue, saturation, _lightness = values
    assert picker.values_of(each, (0.0, 0.0, 0.0), values) == about((hue, saturation, 0.0))
    assert picker.values_of(each, (0.5, 0.5, 0.5), values)[:2] == about((hue, 0.0))


def test_parts_of_the_window():
    assert draw.part_at(-1, 5) is None
    assert draw.part_at(20, 15) == "title"
    assert draw.part_at(100, 15) == "rgb"
    assert draw.part_at(100, 100) == "field"
    assert draw.part_at(1, 200) == "body"
    left, top, right, bottom = draw.PARTS["bar"]
    assert draw.position_in("bar", left, bottom) == (0.0, 0.0)
    assert draw.position_in("bar", right, top) == (1.0, 1.0)


def test_brush_colors(painting):
    brush.set_color(bpy.context, RED)
    brush.set_color(bpy.context, BLUE, "secondary_color")
    assert brush_color() == about(RED)
    assert brush_color("secondary_color") == about(BLUE)
    assert brush.color_owner(bpy.context) == painting


def paint(color):
    """What Blender does at the end of a stroke."""
    brush.set_color(bpy.context, color)
    image = active_layer(find.paint_system_tree(bpy.context.object.active_material)).image
    image.pixels[0] = 1.0 - image.pixels[0]
    image.update_tag()
    bpy.context.view_layer.update()


def shown_history():
    return [tuple(color) for color in history.read(bpy.context.scene)]


def test_history_has_the_last_color_first(painting):
    assert shown_history() == []
    for color in (RED, GREEN, GREEN, BLUE, RED):
        paint(color)
    assert shown_history() == [about(RED), about(BLUE), about(GREEN)]


def test_history_skips_the_eraser_and_new_layers(painting):
    paint(RED)
    brush.set_color(bpy.context, GREEN)
    ops.new_image_layer(size='CUSTOM', width=4, height=4)
    bpy.context.view_layer.update()
    ops.toggle_eraser()
    paint(BLUE)
    assert shown_history() == [about(RED)]


def test_history_has_a_limit(painting):
    for i in range(history.LENGTH + 5):
        history.add(bpy.context.scene, (i / 50, 0.0, 0.0))
    assert len(shown_history()) == history.LENGTH
    assert shown_history()[0] == about(((history.LENGTH + 4) / 50, 0.0, 0.0))
