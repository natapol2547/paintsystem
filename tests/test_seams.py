"""Filters on meshes whose UV maps have seams."""
import numpy as np
import pytest

from paint_system.live import result
from paint_system.material import find
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel
from uv_meshes import add_cube, add_mesh, add_strip, both_sides, cube_places, positions, square

SIZE = 256

pytestmark = pytest.mark.usefixtures("graphics")


def add_paint(obj, colors, gaps=(1.0, 0.0, 1.0)):
    """A layer with the colors on the islands, and another color between them."""
    tree = find.paint_system_tree(obj.active_material)
    pixels = np.ones((SIZE, SIZE, 4), np.float32)
    pixels[..., :3] = np.where(positions(obj, SIZE)[1][..., None], colors, gaps)
    image = images.new("Paint", SIZE, SIZE)
    image.pixels.foreach_set(pixels.ravel())
    edit.add_layer(tree, "PaintSystemImageLayerNode", "Paint", image=image, uv_map="UVMap")
    return tree


def filtered(tree, size=SIZE, **settings):
    layer = edit.add_layer(tree, "PaintSystemFilterLayerNode", "Filter", **settings)
    layer.result.uv_map = "UVMap"
    for found in result.read(active_channel(tree)):
        assert result.make(found, (size, size), bakes=True)
    return images.read(layer.result.image)[..., :3]


def stripes(obj):
    points, _is_shown = positions(obj, SIZE)
    return (np.sin(points @ np.array([(2.0, 3.0, 1.0), (4.0, -1.0, 2.0), (1.0, 2.0, -4.0)]).T) > 0.0).astype(float)


def colors_at(pixels, places):
    size = len(pixels)
    places = np.clip(places * size / SIZE - 0.5, 0.0, size - 1.001)
    corner, part = places.astype(int), places % 1.0
    return sum(
        pixels[corner[..., 1] + y, corner[..., 0] + x]
        * (abs(1 - x - part[..., :1]) * abs(1 - y - part[..., 1:]))
        for x in (0, 1) for y in (0, 1))


def steps_at_seams(obj, pixels, step=1.0):
    """How much the color jumps at each seam, in steps of 255."""
    sides = zip(both_sides(obj, SIZE, step), both_sides(obj, SIZE, 3.0 * step))
    here, beyond = (1.5 * colors_at(pixels, near) - 0.5 * colors_at(pixels, far) for near, far in sides)
    return np.abs(here - beyond).max(axis=-1) * 255.0


@pytest.mark.parametrize("gap", [0.0, 0.02])
@pytest.mark.parametrize("radius", [5.0, 12.0])
@pytest.mark.parametrize("size", [SIZE, SIZE // 2])
def test_blur_has_no_steps_at_seams(gap, radius, size):
    cube = add_cube(cube_places(gap))
    made = filtered(add_paint(cube, stripes(cube)), size, filter='BLUR', radius=radius)
    steps = steps_at_seams(cube, made, SIZE / size)
    assert steps.mean() < 8.0 and np.percentile(steps, 95) < 20.0


@pytest.mark.parametrize("settings", [
    {"filter": 'BLUR', "radius": 9.0}, {"filter": 'SHARPEN', "amount": 2.0, "sharpen_radius": 9.0}])
def test_colors_in_the_gaps_do_not_mix_in(settings):
    strip = add_strip([(0.3, 0.3, 0.301), (0.7, 0.62, 0.301, 1)])
    made = filtered(add_paint(strip, (0.2, 0.6, 0.4)), **settings)
    assert np.abs(made[positions(strip, SIZE)[1]] - (0.2, 0.6, 0.4)).max() * 255.0 < 1.5


def test_colors_next_to_an_island_do_not_mix_in():
    """Its edge goes through the middle of pixels."""
    strip = add_strip([(0.3, 0.5, 0.4)])
    made = filtered(add_paint(strip, (0.2, 0.6, 0.4)), filter='BLUR', radius=4.0)
    assert np.abs(made[positions(strip, SIZE)[1]] - (0.2, 0.6, 0.4)).max() * 255.0 < 1.5


def test_an_island_on_top_of_a_larger_one():
    """The large one doesn't notice."""
    points = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
    faces = [(0, 1, 2, 3), (4, 5, 6, 7)]
    obj = add_mesh(points, faces, [square(0.5, 0.5, 0.9), square(0.5, 0.5, 0.2, 1)])
    ramp = np.broadcast_to(np.linspace(0.2, 0.8, SIZE)[:, None], (SIZE, SIZE, 3))
    made = filtered(add_paint(obj, ramp), filter='BLUR', radius=6.0)
    inner = slice(SIZE // 5, -SIZE // 5)
    assert np.abs(made - ramp)[inner, inner].max() * 255.0 < 3.0


PAINTERLY = [
    {"filter": 'STROKES', "stroke_size": 30.0, "stroke_lightness": 0.5},
    {"filter": 'STROKES', "stroke_size": 15.0, "brush": 'MIXED'},
    {"filter": 'OIL', "oil_radius": 10.0},
]


@pytest.mark.parametrize("gap", [0.0, 0.02])
@pytest.mark.parametrize("settings", PAINTERLY)
def test_dabs_of_paint_cross_seams(gap, settings):
    """The color changes no more at a seam than beside it."""
    cube = add_cube(cube_places(gap))
    made = filtered(add_paint(cube, stripes(cube)), **settings)

    def change(here, there):
        return np.abs(colors_at(made, here) - colors_at(made, there)).max(axis=-1).mean()

    at_seams = change(*both_sides(cube, SIZE, 1.0))
    beside = change(both_sides(cube, SIZE, 5.0)[0], both_sides(cube, SIZE, 7.0)[0])
    assert at_seams < 1.2 * beside


@pytest.mark.parametrize("settings", PAINTERLY)
def test_dabs_of_paint_stay_on_their_island(settings):
    """Two islands touch on the texture, but not on the mesh."""
    points = [(x, y, 0) for x in range(4) for y in range(2)]
    obj = add_mesh(points, [(0, 2, 3, 1), (4, 6, 7, 5)], [square(0.3, 0.5, 0.4), square(0.7, 0.5, 0.4)])
    is_left = np.arange(SIZE) < SIZE // 2
    made = filtered(add_paint(obj, np.where(is_left[:, None], (1.0, 0.0, 0.0), (0.0, 0.0, 1.0))), **settings)
    is_shown = positions(obj, SIZE)[1]
    wrong = np.where(is_left, made[..., 2], made[..., 0])[is_shown]
    assert (wrong > 0.05).mean() < 0.001


@pytest.mark.parametrize("overlap", [0.6, 3.0, 20.0])
def test_islands_that_overlap_keep_their_colors(overlap):
    points = [(x, y, 0) for x in range(4) for y in range(2)]
    half = overlap / SIZE / 2.0
    obj = add_mesh(
        points, [(0, 2, 3, 1), (4, 6, 7, 5)], [square(0.3 + half, 0.5, 0.4), square(0.7 - half, 0.5, 0.4)])
    colors = stripes(obj)
    made = filtered(add_paint(obj, colors), filter='SHARPEN', amount=0.0)
    is_shown = positions(obj, SIZE)[1]
    assert np.abs(made - colors)[is_shown].max() * 255.0 < 1.5
