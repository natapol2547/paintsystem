from math import pi

import bpy
import numpy as np
import pytest

from paint_system.compiler import presets
from paint_system.compiler.build import plan_filters
from paint_system.live import flatten, passes
from paint_system.material import find
from paint_system.nodes.common import blend_modes
from paint_system.stack import edit
from paint_system.stack.active import active_channel, select
from paint_system.stack.read import layers, top_slot
from pictures import SIZE, bake, largest_difference, paint, to_screen

IMAGE = "PaintSystemImageLayerNode"
MASK = "PaintSystemImageMaskNode"
SOLID = "PaintSystemSolidColorLayerNode"
ADJUSTMENT = "PaintSystemAdjustmentLayerNode"
GROUP = "PaintSystemNodeGroupLayerNode"
FOLDER = "PaintSystemFolderNode"
FILTER = "PaintSystemFilterLayerNode"

pytestmark = pytest.mark.usefixtures("graphics")


@pytest.fixture
def tree(plane):
    return find.paint_system_tree(plane.active_material)


def below_filter(tree, base):
    """What a filter on top of the layers is made from, as straight colors."""
    material = find.materials_using(tree)[0]
    layer = edit.add_layer(tree, FILTER, "Filter")
    layer.mute = False
    channel = active_channel(tree)
    found = plan_filters(channel, lambda plan: flatten.LayerColor(base, 1.0))
    color = found.below[layer.name]
    uv_maps = {"UVMap", ""}
    assert flatten.missing_pictures(found.plan, color, found.contents, uv_maps) == []
    made = passes.read(flatten.flatten(found.plan, color, uv_maps, (SIZE, SIZE), {})).reshape(SIZE, SIZE, 4).copy()
    edit.remove_layer(tree, layer)
    return straight(made), material, channel


def straight(pixels):
    alpha = pixels[..., 3:]
    pixels[..., :3] = np.divide(pixels[..., :3], alpha, out=np.zeros_like(pixels[..., :3]), where=alpha > 0)
    return pixels


def check(tree, base=(0.2, 0.5, 0.8, 1.0), limit=1.5):
    """Compare with a bake, in steps of 255."""
    made, material, channel = below_filter(tree, base)
    find.group_node(material).inputs["Color"].default_value = base
    made[..., :3] = to_screen(made[..., :3])
    assert largest_difference(made, bake(material, channel)) < limit


@pytest.mark.parametrize("mode", [mode[0] for mode in blend_modes()])
def test_blend_modes(tree, mode):
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), blend_mode=mode, opacity=0.7)
    check(tree)


@pytest.mark.parametrize("adjustment, settings", [
    ('HUE_SATURATION', {"hue": 0.6, "saturation": 1.5, "value": 0.8}),
    ('BRIGHTNESS_CONTRAST', {"brightness": 0.1, "contrast": 0.4}),
    ('GAMMA', {"gamma": 1.7}),
    ('INVERT', {}),
    ('BLACK_AND_WHITE', {}),
    ('MAP_RANGE', {"from_min": 0.2, "from_max": 0.7, "to_min": 0.9, "to_max": 0.1}),
])
def test_adjustments(tree, adjustment, settings):
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    edit.add_layer(tree, ADJUSTMENT, "Change", adjustment=adjustment, opacity=0.9, **settings)
    check(tree)


def test_byte_images(tree):
    """Cycles rounds the colors of see-through paint, so the bake is a few steps off here."""
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1, is_float=False))
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2, is_float=False), opacity=0.7)
    check(tree, limit=3.0)


def test_see_through(tree):
    """Without a Base, colors count only as much as their alpha."""
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), blend_mode='SCREEN')
    layers(top_slot(active_channel(tree)))[-1].mute = True
    check(tree)


def test_without_an_image(tree):
    edit.add_layer(tree, SOLID, "Solid", color=(0.9, 0.4, 0.1, 0.6))
    check(tree)


def test_folders_masks_and_clipping(tree):
    below = edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    edit.add_mask(tree, below, MASK, "Mask", **paint("Mask", 3))
    folder = edit.add_layer(tree, FOLDER, "Folder", blend_mode='MULTIPLY', opacity=0.8)
    edit.add_layer(tree, SOLID, "Inside", color=(0.9, 0.4, 0.1, 0.6))
    edit.add_layer(tree, IMAGE, "Clipped", **paint("Paint", 2), clip=True)
    folder.expanded = False
    select(tree, folder)
    check(tree)


def test_image_moved_on_its_uv_map(tree):
    edit.add_layer(
        tree, IMAGE, "Paint", **paint("Paint", 2), mapping_location=(0.25, 0.5, 0.0),
        mapping_rotation=(0.0, 0.0, pi / 2), mapping_scale=(0.5, 0.5, 1.0))
    check(tree)


@pytest.mark.parametrize("extension", ['REPEAT', 'EXTEND', 'CLIP', 'MIRROR'])
@pytest.mark.parametrize("interpolation", ['Linear', 'Closest', 'Cubic', 'Smart'])
def test_image_settings(tree, interpolation, extension):
    """A corner of the image, where its pixels are as large as a block. The rest shows its extension."""
    edit.add_layer(
        tree, IMAGE, "Paint", **paint("Paint", 2, is_opaque=True), interpolation=interpolation, extension=extension,
        mapping_location=(-0.125, 0.875, 0.0), mapping_scale=(0.25, 0.25, 1.0))
    check(tree, limit=3.0)


@pytest.mark.parametrize("size", [SIZE // 4, SIZE * 4])
def test_image_of_another_size(tree, size):
    """See-through pixels are left out: between two of them, Cycles and EEVEE don't show the same color either."""
    image = paint("Paint", 2, is_opaque=True)["image"]
    image.scale(size, size)
    edit.add_layer(tree, IMAGE, "Paint", image=image)
    check(tree, limit=3.0)


def test_more_images_than_a_shader_can_read(tree):
    for index in range(40):
        edit.add_layer(tree, IMAGE, "Paint", **paint(f"Paint {index}", index % 8), opacity=0.3)
    check(tree, limit=2.0)


def test_more_layers_than_python_can_nest(tree):
    for index in range(150):
        edit.add_layer(tree, SOLID, "Solid", color=(index / 150, 0.5, 1.0 - index / 150, 1.0), opacity=0.05)
    edit.add_layer(tree, IMAGE, "Paint", **paint("Paint", 2), opacity=0.5)
    check(tree, limit=2.0)


@pytest.mark.parametrize("kind", ["CURVES", "GRADIENT_MAP"])
def test_node_groups(tree, kind):
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    group = presets.adjustment(kind)
    for node in group.nodes:
        if node.type == 'CURVE_RGB':
            node.mapping.curves[3].points.new(0.3, 0.7)
            node.mapping.curves[0].points.new(0.6, 0.2)
            node.mapping.update()
        elif node.type == 'VALTORGB':
            node.color_ramp.elements.new(0.4).color = (0.9, 0.2, 0.1, 1.0)
    edit.add_layer(tree, GROUP, kind, node_group=group, opacity=0.6)
    check(tree)


def test_alpha_of_a_node_group(tree):
    """It fades the change that the group makes."""
    edit.add_layer(tree, IMAGE, "Below", **paint("Below", 1))
    group = bpy.data.node_groups.new("Invert a Little", "ShaderNodeTree")
    for name, in_out, kind in (("Color", 'INPUT', "Color"), ("Color", 'OUTPUT', "Color"), ("Alpha", 'OUTPUT', "Float")):
        group.interface.new_socket(name, in_out=in_out, socket_type=f"NodeSocket{kind}")
    source, invert, alpha, output = (
        group.nodes.new(name) for name in ("NodeGroupInput", "ShaderNodeInvert", "ShaderNodeValue", "NodeGroupOutput"))
    alpha.outputs[0].default_value = 0.3
    group.links.new(source.outputs["Color"], invert.inputs["Color"])
    group.links.new(invert.outputs["Color"], output.inputs["Color"])
    group.links.new(alpha.outputs[0], output.inputs["Alpha"])
    edit.add_layer(tree, GROUP, "Group", node_group=group)
    check(tree)
