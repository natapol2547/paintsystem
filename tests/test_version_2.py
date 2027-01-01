"""Converts files/version_2.blend, which was made with Paint System 2.1.19 in Blender 4.2."""
import shutil
from pathlib import Path

import bpy
import numpy as np
import pytest

from paint_system.bake.outdated import is_outdated
from paint_system.material import find, preview
from paint_system.nodes import changes
from paint_system.nodes.folder import PASS_THROUGH
from paint_system.stack import guides
from paint_system.stack.active import active_channel, active_layer
from paint_system.stack.read import is_linked, rows, source_of
from paint_system.ui.layers import PAINT_SYSTEM_PT_layers
from paint_system.version_2 import convert, data
from paint_system.version_2.parts import Parts

from layout import draw
from pictures import bake

FILE = Path(__file__).parent / "files" / "version_2.blend"


@pytest.fixture(autouse=True)
def old_file(registered, tmp_path):
    path = tmp_path / "version_2.blend"
    shutil.copy(FILE, path)
    bpy.ops.wm.open_mainfile(filepath=str(path))


def tree(name):
    return find.paint_system_tree(bpy.data.materials[name])


def stack(name, channel="Color"):
    return {row.layer.label: row.layer for row in rows(tree(name).channels[channel])}


def old_layers(name):
    return bpy.data.materials[name].ps_mat_data.groups[0].channels[0].layers


def picture(path):
    """The objects in front of the camera, which leaves out the one with a preview."""
    scene = bpy.context.scene
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(str(path))
    return np.array(image.pixels).reshape(-1, 4)


def test_looks_the_same(tmp_path):
    before = picture(tmp_path / "before.png")
    convert.convert_all()
    difference = np.abs(picture(tmp_path / "after.png") - before).max(axis=1)
    assert np.count_nonzero(before[:, 3]) > 3000
    assert np.count_nonzero(difference > 0.01) < 20  # the edges of objects


def test_channels_and_layers():
    convert.convert_all()
    painting = tree("Main")
    assert [(channel.name, channel.paints, channel.type, channel.color_space) for channel in painting.channels] == [
        ("Color", "Color", 'COLOR', 'COLOR'), ("Roughness", "Roughness", 'VALUE', 'NON_COLOR'),
        ("Normal", "Normal", 'COLOR', 'NON_COLOR')]
    assert [(row.layer.label, row.layer.bl_label, row.depth) for row in rows(painting.channels["Color"])] == [
        ("Sticker", "Image", 0), ("Hidden", "Solid Color", 0), ("Details", "Folder", 0), ("Scratches", "Image", 1),
        ("Shade", "Solid Color", 0), ("Paint", "Image", 0), ("Fill", "Solid Color", 0), ("Base", "Base", 0)]
    layers = stack("Main")
    assert layers["Hidden"].mute and layers["Hidden"].lock
    details = layers["Details"]
    assert (details.blend_mode, details.opacity, details.expanded) == ('SCREEN', 0.5, False)
    assert layers["Shade"].clip and layers["Shade"].blend_mode == 'MULTIPLY'
    assert tuple(layers["Scratches"].mapping_scale) == (2.0, 6.0, 1.0)  # the image is twice as wide as high
    assert layers["Paint"].follows_uv_map() and layers["Paint"].image.name == "Paint"
    assert layers["Sticker"].coordinates == 'Decal' and guides.MARK in layers["Sticker"].object
    assert active_channel(painting).name == "Color" and active_layer(painting) == layers["Paint"]


def test_linked_to_another_material():
    notes = convert.convert_all()
    linked, source = stack("Linked")["Paint"], stack("Main")["Paint"]
    assert linked.image == source.image and not is_linked(linked)
    assert any('"Paint" in "Linked" is no longer linked' in note for note in notes)


def test_linked_to_a_layer_that_is_gone():
    old_layers("Linked")["Link"].linked_layer_uid = "gone"
    notes = convert.convert_all()
    assert list(stack("Linked")) == ["Own", "Base"]
    assert '"Link" in "Linked" was linked to a layer that is gone' in notes


def test_linked_in_one_material():
    convert.convert_all()
    color, roughness = stack("Linked")["Own"], stack("Linked", "Roughness")["Own"]
    assert is_linked(color) and source_of(color) == source_of(roughness)
    assert color.opacity == roughness.opacity == 0.5


def test_copies_of_a_material_share_their_layers():
    convert.convert_all()
    assert tree("Main") == tree("Main Copy") and tree("Main") != tree("Linked")


def test_layers_that_this_version_does_not_have():
    notes = convert.convert_all()
    layers = stack("Odd")
    depth = layers["Depth"]
    assert depth.bl_label == "Node Group" and depth.node_group.name == "Depth"
    assert layers["Clipped to Nothing"].mute
    assert {
        '"Odd" had 2 groups. Only "New Group" has layers now, and the others are node groups',
        '"Depth" in "Odd" is a Node Group layer now, and can\'t be painted on',
        '"Depth" in "Odd" no longer shows or hides itself on certain frames'} <= set(notes)


def test_animated_layer():
    node = Parts(old_layers("Main")["Paint"].node_tree).nodes["pre_mix"]
    node.inputs["Opacity"].keyframe_insert("default_value", frame=1)
    assert '"Paint" in "Main" has lost the animation of its settings' in convert.convert_all()


def test_conversion_counts_as_one_change():
    """Before 5.1, Texture Paint adds an undo step for a property that changes outside of a group."""
    causes = []

    def listen(_tree):
        causes.append(changes.cause)

    changes.subscribe(listen)
    convert.convert_all()
    changes.unsubscribe(listen)
    assert set(causes) == {None}


def test_bake():
    convert.convert_all()
    channel = tree("Odd").channels["Color"]
    assert channel.bake.image.name == "Odd Bake" and channel.bake.uv_map == "UVMap" and not channel.use_bake
    assert not is_outdated(bpy.data.materials["Odd"], channel)
    stack("Odd")["Depth"].opacity = 0.3
    assert is_outdated(bpy.data.materials["Odd"], channel)


def test_preview_ends():
    material = bpy.data.materials["Preview"]
    bpy.context.scene.view_settings.view_transform = 'Standard'
    material.ps_mat_data.original_view_transform = 'AgX'
    assert find.surface(material) is None
    convert.convert_all()
    assert find.surface(material) is not None and not preview.is_on(material)
    assert find.normal_node(material, tree("Preview").channels["Normal"]) is not None
    assert bpy.context.scene.view_settings.view_transform == 'AgX'


def test_nothing_old_stays():
    before = len(bpy.data.node_groups)
    convert.convert_all()
    assert not convert.materials()
    assert not any(data.NAME in material for material in bpy.data.materials)
    assert len(bpy.data.node_groups) < before
    assert bpy.data.node_groups.get("PS Second (Odd)")  # the material still shows it


def test_gradient_map_follows_the_average_of_a_color():
    """Not its luminance, which would be 0.19 here."""
    convert.convert_all()
    material = bpy.data.materials["Preview"]
    find.group_node(material).inputs["Color"].default_value = (0.9, 0.0, 0.0, 1.0)
    bpy.context.view_layer.objects.active = bpy.data.objects["Preview"]
    color = np.median(bake(material, tree("Preview").channels["Color"]), axis=(0, 1))
    assert color == pytest.approx((0.584, 0.584, 0.584, 1.0), abs=0.01)  # 0.3, as a color for the screen


def test_pass_through_folder():
    old_layers("Main")["Details"].blend_mode = 1
    convert.convert_all()
    assert stack("Main")["Details"].blend_mode == PASS_THROUGH


def test_layer_of_an_older_version():
    nodes = Parts(old_layers("Main")["Paint"].node_tree).nodes
    nodes["pre_mix"].label = ""
    before = len(bpy.data.node_groups)
    with pytest.raises(RuntimeError, match='"Paint" in "Main" comes from an older version'):
        bpy.ops.paint_system.convert_version_2()
    assert len(convert.materials()) == 5 and len(bpy.data.node_groups) == before


def test_undo():
    bpy.ops.ed.undo_push(message="Before")
    bpy.ops.paint_system.convert_version_2()
    bpy.ops.ed.undo_push(message="Convert")
    bpy.ops.ed.undo()
    assert len(convert.materials()) == 5 and tree("Main") is None
    bpy.ops.ed.redo()
    assert not convert.materials() and len(stack("Main")) == 8


def test_save_and_open(tmp_path):
    convert.convert_all()
    path = str(tmp_path / "converted.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    assert not convert.materials() and len(stack("Main")) == 8


def test_button():
    bpy.context.view_layer.objects.active = bpy.data.objects["Main"]
    assert "Convert Materials" in draw(PAINT_SYSTEM_PT_layers)
    bpy.ops.paint_system.convert_version_2()
    assert "Convert Materials" not in draw(PAINT_SYSTEM_PT_layers)
