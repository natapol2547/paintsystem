import random

import bpy
import pytest

from paint_system.material import find
from paint_system.nodes import changes
from paint_system.paint.canvas import canvas_of
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, active_layer, select
from paint_system.stack.read import is_linked, mask_of, rows, source_of

ops = bpy.ops.paint_system
IMAGE = "PaintSystemImageLayerNode"
SOLID = "PaintSystemSolidColorLayerNode"
LINKED = "PaintSystemLinkedLayerNode"
FOLDER = "PaintSystemFolderNode"
MASK = "PaintSystemImageMaskNode"
RED = (1.0, 0.0, 0.0, 1.0)


@pytest.fixture
def painting(plane):
    """The tree of the active object, with a red image layer."""
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 4, 4, color=RED), uv_map="UVMap")
    return tree


def listed(tree):
    """The layers of the active channel, top first."""
    return [row.layer for row in rows(active_channel(tree))]


def paste_linked(tree, *layers):
    return edit.paste_layers(tree, layers or [active_layer(tree)], linked=True)


def textures(tree):
    changes.flush()
    return [node.image for node in tree.shader_group.nodes if node.bl_idname == "ShaderNodeTexImage"]


def test_a_linked_layer_shares_the_paint_but_not_the_blending(painting):
    image = active_layer(painting).image
    linked, = paste_linked(painting)
    linked.opacity = 0.25
    assert [node.label for node in listed(painting)] == ["Paint", "Paint", "Base"]
    assert [node.opacity for node in listed(painting)[:2]] == [0.25, 1.0]
    assert all(map(is_linked, listed(painting)[:2]))
    assert textures(painting) == [image]


def test_the_original_keeps_its_place_settings_and_name(painting):
    layer = active_layer(painting)
    layer.blend_mode, layer.clip, name = 'MULTIPLY', True, layer.name
    paste_linked(painting)
    original = listed(painting)[1]
    assert (original.name, original.blend_mode, original.clip) == (name, 'MULTIPLY', True)


def test_the_brush_paints_the_shared_image(painting):
    material = bpy.context.object.active_material
    layer = active_layer(painting)
    linked, = paste_linked(painting)
    assert canvas_of(material) == (layer.image, "UVMap", False)
    layer.lock_alpha = True
    assert canvas_of(material).lock_alpha
    linked.lock = True
    assert canvas_of(material).image is None


def test_a_linked_layer_in_another_channel(painting):
    ops.copy_layer()
    ops.add_channel(name="Roughness")
    ops.paste_linked_layers()
    ops.paste_linked_layers()
    assert [node.label for node in listed(painting)] == ["Paint", "Paint", "Base"]
    assert len(textures(painting)) == 1


def test_a_linked_adjustment_changes_what_is_below_it(painting):
    adjustment = edit.add_layer(painting, "PaintSystemAdjustmentLayerNode", "Gamma", adjustment='GAMMA')
    paste_linked(painting)
    changes.flush()
    adjustment.gamma = 2.0
    changes.flush()
    gammas = [node for node in painting.shader_group.nodes if node.bl_idname == "ShaderNodeGamma"]
    assert [node.inputs["Gamma"].default_value for node in gammas] == [2.0, 2.0]


def test_a_linked_solid_color(painting):
    solid = edit.add_layer(painting, SOLID, "Solid", color=(0.0, 1.0, 0.0, 1.0))
    linked, = paste_linked(painting)
    assert tuple(edit.duplicate_layer(painting, linked).color) == tuple(solid.color)


def test_a_linked_folder_has_linked_layers(painting):
    folder = edit.group_layer(painting, active_layer(painting), "F")
    linked, = paste_linked(painting, folder)
    inside = [row.layer for row in rows(active_channel(painting)) if row.folder == linked]
    assert linked.bl_idname == FOLDER
    assert [source_of(layer).image.name for layer in inside] == ["Paint"]


def test_the_mask_is_shared_until_it_is_removed_from_one_layer(painting):
    layer = active_layer(painting)
    mask = edit.add_mask(painting, layer, MASK, "Mask", image=images.new("Mask", 4, 4))
    linked, = paste_linked(painting, layer)
    assert [mask_of(node) for node in listed(painting)] == [mask, mask, None]
    edit.remove_mask(painting, linked)
    assert [mask_of(node) for node in listed(painting)] == [None, mask, None]


def test_the_paint_stays_until_the_last_linked_layer_is_removed(painting):
    image = active_layer(painting).image
    linked, = paste_linked(painting)
    edit.remove_layer(painting, listed(painting)[1])
    assert listed(painting)[0] == linked
    assert textures(painting) == [image]
    assert not is_linked(linked)
    edit.remove_layer(painting, linked)
    assert len(painting.nodes) == 2


@pytest.mark.parametrize("below", [True, False])
def test_removing_a_folder_with_linked_layers(painting, below):
    layer = active_layer(painting)
    edit.add_mask(painting, layer, MASK, "Mask", image=images.new("Mask", 4, 4))
    linked, = paste_linked(painting, layer)
    edit.move_layer(painting, linked, 'DOWN' if below else 'UP')
    folder = edit.group_layer(painting, listed(painting)[0], "F")
    edit.move_layer(painting, listed(painting)[2], 'UP')
    assert len({row.folder for row in rows(active_channel(painting))}) == 2
    edit.remove_layer(painting, folder)
    assert len(painting.nodes) == 2


@pytest.mark.parametrize("index", [0, 1])
def test_unlink_either_layer(painting, index):
    image = active_layer(painting).image
    paste_linked(painting)
    select(painting, listed(painting)[index])
    ops.unlink_layer()
    own = active_layer(painting)
    assert own.bl_idname == IMAGE
    assert own.image != image
    assert source_of(listed(painting)[1 - index]).image == image
    assert not any(map(is_linked, listed(painting)))
    assert not ops.unlink_layer.poll()


def test_a_copy_of_a_linked_layer_is_not_linked(painting):
    linked, = paste_linked(painting)
    linked.blend_mode = 'MULTIPLY'
    copy = edit.duplicate_layer(painting, linked)
    assert (copy.bl_idname, copy.blend_mode, copy.uv_map) == (IMAGE, 'MULTIPLY', "UVMap")
    assert copy.image != source_of(linked).image


def test_merge_keeps_what_other_layers_show(painting):
    layer = active_layer(painting)
    paste_linked(painting)
    edit.add_layer(painting, SOLID, "Solid", color=(0.0, 1.0, 0.0, 1.0), opacity=0.5)
    ops.merge_layer(direction='DOWN')
    merged = active_layer(painting)
    assert tuple(merged.image.size) == (4, 4)
    assert merged.image.pixels[1] > 0.5
    assert textures(painting) == [layer.image, merged.image]


def test_linked_layers_stay_in_one_material(painting):
    ops.copy_layer()
    assert ops.paste_linked_layers.poll()
    bpy.ops.mesh.primitive_cube_add()
    assert not ops.paste_linked_layers.poll()


def test_a_layer_saved_without_the_output_for_linked_ones(painting):
    layer = active_layer(painting)
    layer.outputs.remove(layer.outputs["Layer"])
    assert not is_linked(layer)
    linked, = paste_linked(painting)
    assert source_of(linked) == layer


def test_a_linked_layer_whose_source_was_deleted_in_the_node_editor(painting):
    linked, = paste_linked(painting)
    painting.nodes.remove(source_of(linked))
    assert textures(painting) == []
    edit.duplicate_layer(painting, linked)
    paste_linked(painting, linked)
    edit.remove_layer(painting, linked)
    assert canvas_of(bpy.context.object.active_material).image is None


def test_a_link_made_in_the_node_editor(painting):
    """Blender ignores links in a loop, which a linked layer below its source would make."""
    layer = active_layer(painting)
    linked = edit.add_layer(painting, LINKED, "Linked")
    painting.links.new(layer.outputs["Layer"], linked.inputs["Layer"])
    assert is_linked(layer) and is_linked(linked)
    edit.move_layer(painting, linked, 'DOWN')
    assert [node.label for node in listed(painting)] == ["Paint", "Linked", "Base"]
    assert len({source_of(node).name for node in listed(painting)}) == 2
    assert textures(painting) == [layer.image]


def test_random_edits_leave_nothing_behind(painting):
    choose = random.Random(5)
    for step in range(200):
        layer = choose.choice(listed(painting))
        select(painting, layer)
        action = choose.choice(["add", "folder", "link", "link", "move", "move", "remove", "remove", "unlink", "copy"])
        if action == "add" or layer.label == "Base":
            edit.add_layer(painting, SOLID, str(step))
        elif action == "folder":
            edit.group_layer(painting, layer, f"F{step}")
        elif action == "move":
            edit.move_layer(painting, layer, choose.choice(['UP', 'DOWN']))
        elif action == "remove":
            edit.remove_layer(painting, layer)
        elif action == "unlink" and is_linked(layer):
            edit.unlink_layer(painting, layer)
        elif action in {"link", "copy"} and len(painting.nodes) < 40:
            edit.paste_layers(painting, [layer], linked=action == "link")
        assert all(link.is_valid for link in painting.links)
        used = {node.name for layer in listed(painting) for node in (layer, source_of(layer))}
        assert {node.name for node in painting.nodes} == used | {"Channel Output"}
