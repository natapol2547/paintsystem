import bpy
import pytest

from paint_system.material import find
from paint_system.stack import images
from paint_system.stack.active import active_channel, active_layer
from paint_system.stack.read import mask_of, rows

ops = bpy.ops.paint_system


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def labels():
    return [row.layer.label for row in rows(active_channel(tree()))]


def test_first_layer_sets_up_the_material(cube):
    assert ops.new_image_layer(size='1024') == {'FINISHED'}
    assert labels() == ["Image 1", "Base"]
    layer = active_layer(tree())
    assert tuple(layer.image.size) == (1024, 1024)
    assert layer.image.name == "Paint Me Image 1"
    assert layer.uv_map == cube.data.uv_layers.active.name


def test_custom_size(cube):
    ops.new_image_layer(name="Small", size='CUSTOM', width=32, height=16)
    assert tuple(active_layer(tree()).image.size) == (32, 16)


def test_layer_buttons(cube):
    ops.new_solid_color_layer()
    ops.new_solid_color_layer()
    ops.new_folder()
    assert labels() == ["Folder 1", "Solid Color 2", "Solid Color 1", "Base"]
    ops.remove_layer()
    ops.move_layer(direction='DOWN')
    assert labels() == ["Solid Color 1", "Solid Color 2", "Base"]
    ops.duplicate_layer()
    assert labels() == ["Solid Color 1", "Solid Color 2 Copy", "Solid Color 2", "Base"]
    ops.group_layer()
    assert labels() == ["Solid Color 1", "Folder 1", "Solid Color 2 Copy", "Solid Color 2", "Base"]
    ops.ungroup()
    assert labels() == ["Solid Color 1", "Solid Color 2 Copy", "Solid Color 2", "Base"]


def test_adjustment_is_named_after_its_type(cube):
    ops.new_adjustment_layer(adjustment='BRIGHTNESS_CONTRAST')
    assert labels() == ["Brightness/Contrast 1", "Base"]


def test_open_image(cube, tmp_path):
    image = bpy.data.images.new("Picture", 8, 8)
    image.filepath_raw = str(tmp_path / "picture.png")
    image.file_format = 'PNG'
    image.save()
    ops.open_image_layer(filepath=image.filepath_raw)
    assert labels() == ["picture", "Base"]
    assert not active_layer(tree()).image.colorspace_settings.is_data
    with pytest.raises(RuntimeError):
        ops.open_image_layer(filepath=str(tmp_path / "missing.png"))
    assert labels() == ["picture", "Base"]


def test_open_an_image_that_holds_numbers(cube, tmp_path):
    ops.new_solid_color_layer()
    ops.add_channel(name="Roughness")
    path = tmp_path / "roughness.png"
    images.export(images.new("Roughness", 8, 8), path)
    ops.open_image_layer(filepath=str(path))
    assert active_layer(tree()).image.colorspace_settings.is_data


def test_locked_and_base_layers_are_protected(cube):
    ops.new_solid_color_layer()
    active_layer(tree()).lock = True
    assert not ops.remove_layer.poll()
    assert not ops.move_layer.poll()
    active_layer(tree()).lock = False
    ops.remove_layer()
    assert active_layer(tree()).label == "Base"
    assert not ops.remove_layer.poll()


def test_masks(cube):
    ops.new_solid_color_layer()
    layer = active_layer(tree())
    ops.add_mask(fill='BLACK', size='CUSTOM', width=8, height=8)
    mask = mask_of(layer)
    assert tree().nodes.active == mask
    assert tuple(mask.image.pixels[:4]) == (0.0, 0.0, 0.0, 1.0)
    assert mask.image.colorspace_settings.is_data
    assert not ops.add_mask.poll()
    ops.paint_target(target='LAYER')
    assert tree().nodes.active == layer
    ops.paint_target(target='MASK')
    assert tree().nodes.active == mask
    ops.remove_mask()
    assert mask_of(layer) is None


def test_channels(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert not ops.remove_channel.poll()
    ops.add_channel(name="Roughness")
    assert labels() == ["Base"]
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert active_layer(tree()).image.colorspace_settings.is_data
    tree().active_channel_index = 0
    assert labels() == ["Image 1", "Base"]
    tree().active_channel_index = 1
    ops.move_channel(direction='UP')
    assert [channel.name for channel in tree().channels] == ["Roughness", "Color"]
    assert active_channel(tree()).name == "Roughness"
    ops.remove_channel()
    assert active_channel(tree()).name == "Color"
    with pytest.raises(RuntimeError):
        ops.add_channel(name="Color")
    ops.add_custom_channel(name="Mask", type='VALUE')
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert active_channel(tree()).name == "Mask"
    assert active_layer(tree()).image.colorspace_settings.is_data


def test_material_without_a_surface(cube):
    cube.active_material.node_tree.nodes.clear()
    with pytest.raises(RuntimeError):
        ops.new_solid_color_layer()
    ops.add_surface()
    ops.new_solid_color_layer()
    assert labels() == ["Solid Color 1", "Base"]


def test_remove(cube):
    ops.new_solid_color_layer()
    ops.remove()
    assert tree() is None
    assert not ops.remove.poll()


def test_toggle_paint_mode(cube):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    ops.toggle_paint_mode()
    assert cube.mode == 'TEXTURE_PAINT'
    assert bpy.context.scene.tool_settings.image_paint.canvas == active_layer(tree()).image
    ops.toggle_paint_mode()
    assert cube.mode == 'OBJECT'


def test_undo_takes_back_the_whole_setup(cube):
    bpy.ops.ed.undo_push(message="Start")
    name = cube.name
    ops.new_image_layer('EXEC_DEFAULT', True, size='CUSTOM', width=8, height=8)
    bpy.ops.ed.undo()
    material = bpy.data.objects[name].active_material
    assert find.paint_system_tree(material) is None
    assert not find.surface(material).inputs["Base Color"].is_linked
    bpy.ops.ed.redo()
    assert find.paint_system_tree(bpy.data.objects[name].active_material) is not None
