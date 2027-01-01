"""Filter layers in the node tree, with a made-up result. Nothing here needs the graphics card."""
import bpy
import pytest

from paint_system import bake
from paint_system.compiler.build import plan_filters
from paint_system.material import find, setup
from paint_system.nodes import changes
from paint_system.nodes.common import RESULT
from paint_system.nodes.folder import CONTENTS
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, active_layer, select

ops = bpy.ops.paint_system
SOLID = "PaintSystemSolidColorLayerNode"
IMAGE = "PaintSystemImageLayerNode"
FOLDER = "PaintSystemFolderNode"
FILTER = "PaintSystemFilterLayerNode"
MASK = "PaintSystemImageMaskNode"
RED = (1.0, 0.0, 0.0, 1.0)
GREEN = (0.0, 1.0, 0.0, 1.0)
BLUE = (0.0, 0.0, 1.0, 1.0)


@pytest.fixture
def tree(plane):
    return find.paint_system_tree(plane.active_material)


def add_filter(tree, color=GREEN, **settings):
    """A filter that was made already, with one color as its result."""
    layer = edit.add_layer(tree, FILTER, "Filter", **settings)
    layer.result.uv_map = "UVMap"
    layer.result.image = images.new("Result", 4, 4, color)
    layer.result.fingerprint = "made"
    changes.notify(tree)
    return layer


def look():
    """The color and alpha that the material shows in the middle."""
    material = bpy.context.object.active_material
    channel = active_channel(find.paint_system_tree(material))
    bake.bake_channel(material, channel, (4, 4), "UVMap")
    pixel = images.read(channel.bake.image)[2, 2]
    bake.remove_bake(channel)
    return tuple(pixel)


def near(color):
    return pytest.approx(color, abs=0.01)


def test_shows_the_layers_below_until_it_is_made(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    layer = add_filter(tree)
    layer.result.fingerprint = ""
    changes.notify(tree)
    assert look() == near(RED)
    layer.result.fingerprint = "made"
    changes.notify(tree)
    assert look() == near(GREEN)


def test_takes_the_place_of_the_layers_below(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    layer = add_filter(tree, (0.0, 1.0, 0.0, 0.25))
    assert look()[3] == near(0.25)
    layer.mute = True
    assert look() == near(RED)
    layer.mute = False
    edit.add_layer(tree, SOLID, "Blue", color=BLUE)
    assert look() == near(BLUE)


def test_opacity_and_mask_show_the_layers_below(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    layer = add_filter(tree, opacity=0.5)
    linear = 0.735  # half of the light on a screen
    assert look() == near((linear, linear, 0.0, 1.0))
    layer.opacity = 1.0
    edit.add_mask(tree, layer, MASK, "Mask", image=images.new("Mask", 4, 4, (0.0, 0.0, 0.0, 1.0), is_data=True))
    assert look() == near(RED)


def test_blend_mode_mixes_with_the_layers_below(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    add_filter(tree, blend_mode='ADD')
    assert look() == near((1.0, 1.0, 0.0, 1.0))


def test_clipped_filter_changes_only_the_layer_below(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    edit.add_layer(tree, SOLID, "Blue", color=BLUE, opacity=0.5)
    layer = add_filter(tree, clip=True)
    assert look() == near((0.735, 0.735, 0.0, 1.0))
    below = plan_filters(active_channel(tree)).below[layer.name]
    assert tuple(below.color) == near(BLUE) and below.alpha == 1.0


def test_filter_in_a_folder_changes_only_the_folder(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    folder = edit.add_layer(tree, FOLDER, "Folder")
    solid = tree.nodes.new(SOLID)
    solid.color = BLUE
    tree.links.new(solid.outputs[RESULT], folder.inputs[CONTENTS])
    select(tree, solid)
    layer = add_filter(tree, (0.0, 1.0, 0.0, 0.0))
    assert look() == near(RED)
    plan, _color, below, *_ = plan_filters(active_channel(tree))
    assert all("Red" not in node.label for node in plan.part(below[layer.name].color.node).nodes.values())


def test_blender_reports_changes_of_hidden_images(tree):
    """It does so only for what the material uses."""
    paint = edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 4, 4))
    add_filter(tree)
    group = tree.shader_group
    texture = next(node for node in group.nodes if getattr(node, "image", None) == paint.image)
    shown, waiting = set(), [node for node in group.nodes if node.type == 'GROUP_OUTPUT']
    while waiting:
        node = waiting.pop()
        shown.add(node.name)
        waiting += [link.from_node for link in group.links if link.to_node == node]
    assert texture.name not in shown


def test_copies_have_their_own_result(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    layer = add_filter(tree, radius=3.0)
    assert ops.duplicate_layer() == {'FINISHED'}
    copy = active_layer(tree)
    assert copy != layer and copy.radius == 3.0 and copy.result.uv_map == "UVMap" and copy.result.auto_update
    assert copy.result.image not in {None, layer.result.image}
    ops.copy_layer()
    ops.paste_layers()
    assert len({node.result.image for node in tree.nodes if node.bl_idname == FILTER}) == 3


def test_single_user_copy_has_its_own_result(tree):
    layer = add_filter(tree)
    material = bpy.context.object.active_material
    other = material.copy()
    setup.make_single_user(material)
    copy = next(node for node in find.paint_system_tree(material).nodes if node.bl_idname == FILTER)
    assert find.paint_system_tree(other) == tree
    assert copy.result.image not in {None, layer.result.image}


def test_convert_keeps_the_result(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    image = add_filter(tree, opacity=0.5).result.image
    before = look()
    assert ops.convert_to_image() == {'FINISHED'}
    layer = active_layer(tree)
    assert layer.bl_idname == IMAGE and layer.opacity == 0.5 and tuple(layer.image.size) == tuple(image.size)
    assert look() == near(before)


def test_merging_is_refused(tree):
    edit.add_layer(tree, SOLID, "Red", color=RED)
    layer = add_filter(tree)
    for direction, active in (('DOWN', layer), ('UP', layer.inputs["Below"].links[0].from_node)):
        select(tree, active)
        with pytest.raises(RuntimeError, match="A filter changes all the layers below it"):
            ops.merge_layer(direction=direction)


def test_new_filter_layer(tree):
    edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 4, 4), uv_map="UVMap")
    assert ops.new_filter_layer(filter='SHARPEN') == {'FINISHED'}
    layer = active_layer(tree)
    assert (layer.label, layer.filter, layer.result.uv_map) == ("Sharpen 1", 'SHARPEN', "UVMap")
    assert layer.result.auto_update and not layer.result.fingerprint


def test_result_is_kept_in_the_file(tree, tmp_path):
    layer = add_filter(tree)
    layer.result.image.pixels[0] = 1.0
    path = str(tmp_path / "filter.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    tree = find.paint_system_tree(bpy.context.object.active_material)
    result = next(node for node in tree.nodes if node.bl_idname == FILTER).result
    assert result.fingerprint == "made" and not result.image.is_dirty
    assert tuple(images.read(result.image)[0, 0]) == near((1.0, 1.0, 0.0, 1.0))
