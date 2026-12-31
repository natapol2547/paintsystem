import bpy
import pytest

from paint_system.material import find, setup
from paint_system.paint import canvas
from paint_system.stack import edit, images
from paint_system.stack.active import select
from paint_system.stack.read import rows

IMAGE = "PaintSystemImageLayerNode"
SOLID = "PaintSystemSolidColorLayerNode"
MASK = "PaintSystemImageMaskNode"


@pytest.fixture
def painting(cube):
    tree = setup.ensure_tree(cube)
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    yield tree
    bpy.ops.object.mode_set(mode='OBJECT')


def paint_settings():
    return bpy.context.scene.tool_settings.image_paint


def test_the_brush_paints_the_active_layer(painting):
    first, second = images.new("First", 4, 4), images.new("Second", 4, 4)
    layer = edit.add_layer(painting, IMAGE, "First", image=first)
    assert paint_settings().mode == 'IMAGE'
    assert paint_settings().canvas == first
    edit.add_layer(painting, IMAGE, "Second", image=second)
    assert paint_settings().canvas == second
    select(painting, layer)
    assert paint_settings().canvas == first


def test_the_brush_paints_the_mask_while_it_is_active(painting):
    layer = edit.add_layer(painting, IMAGE, "Layer", image=images.new("Layer", 4, 4))
    mask = images.new("Mask", 4, 4, is_data=True)
    edit.add_mask(painting, layer, MASK, "Mask", image=mask)
    assert paint_settings().canvas == mask
    select(painting, layer)
    assert paint_settings().canvas == layer.image


def test_nothing_to_paint_on(painting):
    layer = edit.add_layer(painting, IMAGE, "Layer", image=images.new("Layer", 4, 4))
    layer.lock = True
    assert paint_settings().canvas is None
    layer.lock = False
    assert paint_settings().canvas == layer.image
    edit.add_layer(painting, SOLID, "Solid")
    assert paint_settings().canvas is None


def test_the_uv_map_follows_the_layer(cube, painting):
    first, second = cube.data.uv_layers[0], cube.data.uv_layers.new(name="Other")
    first_name = first.name
    edit.add_layer(painting, IMAGE, "Layer", image=images.new("Layer", 4, 4), uv_map="Other")
    assert cube.data.uv_layers.active.name == "Other"
    edit.add_layer(painting, IMAGE, "Default", image=images.new("Default", 4, 4))
    assert cube.data.uv_layers.active.name == first_name


def test_an_image_texture_under_the_layers_can_be_painted(cube):
    material = cube.active_material
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = images.new("Base", 4, 4)
    shader = find.surface(material)
    material.node_tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    setup.ensure_tree(cube)
    assert canvas.canvas_of(material).image == texture.image


def test_nothing_changes_outside_texture_paint(cube):
    tree = setup.ensure_tree(cube)
    edit.add_layer(tree, IMAGE, "Layer", image=images.new("Layer", 4, 4))
    assert paint_settings().canvas is None


def test_strokes_are_saved_with_the_file(cube, tmp_path):
    tree = setup.ensure_tree(cube)
    layer = edit.add_layer(tree, IMAGE, "Layer", image=images.new("Layer", 4, 4))
    layer.image.pixels = [0.0, 1.0, 0.0, 1.0] * 16
    path = str(tmp_path / "saved.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    tree = find.paint_system_tree(bpy.data.objects["Cube"].active_material)
    image = next(row.layer.image for row in rows(tree.nodes["Channel Output"]) if row.layer.label == "Layer")
    assert list(image.pixels[:4]) == [0.0, 1.0, 0.0, 1.0]
