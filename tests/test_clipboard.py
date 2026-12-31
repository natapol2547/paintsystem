import bpy
import pytest

from paint_system.material import find
from paint_system.nodes.image_layer import PaintSystemImageLayerNode
from paint_system.nodes.image_mask import PaintSystemImageMaskNode
from paint_system.stack import clipboard, edit, images
from paint_system.stack.active import active_layer, select
from paint_system.stack.read import channel_outputs, mask_of, rows

ops = bpy.ops.paint_system
GREEN = (0.0, 1.0, 0.0, 1.0)


@pytest.fixture(autouse=True)
def empty_clipboard():
    clipboard.copy([])


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def outline(channel=0):
    """The layers of a channel, indented by folder."""
    return [" " * row.depth + row.layer.label for row in rows(channel_outputs(tree())[channel])]


def add_image_layer(name="Paint", uv_map="UVMap"):
    return edit.add_layer(
        tree(), PaintSystemImageLayerNode.bl_idname, name, image=images.new(name, 4, 4, color=GREEN), uv_map=uv_map)


def test_paste_above_the_active_layer(plane):
    layer = add_image_layer()
    layer.blend_mode = 'MULTIPLY'
    ops.copy_layer()
    ops.new_solid_color_layer()
    ops.paste_layers()
    assert outline() == ["Paint", "Solid Color 1", "Paint", "Base"]
    pasted = active_layer(tree())
    assert pasted.blend_mode == 'MULTIPLY'
    assert pasted.image != layer.image
    assert tuple(pasted.image.pixels[:4]) == GREEN


def test_paste_includes_changes_made_after_copying(plane):
    layer = add_image_layer()
    ops.copy_layer()
    layer.image.pixels = [1.0] * 64
    ops.paste_layers()
    assert tuple(active_layer(tree()).image.pixels[:4]) == (1.0, 1.0, 1.0, 1.0)


def test_paste_into_an_open_folder(plane):
    add_image_layer()
    ops.copy_layer()
    ops.new_folder()
    ops.paste_layers()
    assert outline() == ["Folder 1", " Paint", "Paint", "Base"]


def test_a_folder_is_not_pasted_into_itself(plane):
    ops.new_folder()
    folder = active_layer(tree())
    add_image_layer()
    select(tree(), folder)
    ops.copy_layer()
    ops.paste_layers()
    assert outline() == ["Folder 1", " Paint", "Folder 1", " Paint", "Base"]


def test_copy_all_layers_to_another_channel(plane):
    add_image_layer("a")
    ops.new_folder()
    add_image_layer("b")
    ops.copy_all_layers()
    ops.add_channel(name="Roughness")
    ops.paste_layers()
    assert outline(1) == ["Folder 1", " b", "a", "Base"]
    assert outline(0) == outline(1)


def test_paste_sets_up_another_material(plane):
    layer = add_image_layer()
    edit.add_mask(
        tree(), layer, PaintSystemImageMaskNode.bl_idname, "Mask", image=images.new("Mask", 4, 4), uv_map="UVMap")
    ops.copy_layer()
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.data.uv_layers[0].name = "Other"
    ops.paste_layers()
    assert outline() == ["Paint", "Base"]
    pasted = active_layer(tree())
    assert pasted.id_data != layer.id_data
    assert (pasted.uv_map, mask_of(pasted).uv_map) == ("Other", "Other")
    assert mask_of(pasted).image != mask_of(layer).image


def test_there_is_nothing_to_paste_after_the_copied_layer_is_removed(plane):
    assert not ops.paste_layers.poll()
    add_image_layer()
    ops.copy_layer()
    assert ops.paste_layers.poll()
    ops.remove_layer()
    assert not ops.paste_layers.poll()


def test_the_base_layer_is_not_copied(plane):
    assert not ops.copy_layer.poll()
    assert not ops.copy_all_layers.poll()


def test_undo_brings_the_copied_layer_back(plane):
    add_image_layer()
    ops.copy_layer()
    bpy.ops.ed.undo_push()
    ops.remove_layer('EXEC_DEFAULT', True)
    bpy.ops.ed.undo()
    assert [layer.label for layer in clipboard.copied_layers()] == ["Paint"]
