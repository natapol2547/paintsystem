import bpy
import pytest

from paint_system import bake
from paint_system.material import find, setup
from paint_system.nodes import changes
from paint_system.paint.canvas import canvas_of
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel
from paint_system.stack.read import rows

ops = bpy.ops.paint_system

SOLID = "PaintSystemSolidColorLayerNode"
IMAGE = "PaintSystemImageLayerNode"
RED = (1.0, 0.0, 0.0, 1.0)
GREEN = (0.0, 1.0, 0.0, 1.0)


def pixel(image, x=0.5, y=0.5):
    """The color at a point of the image, as stored."""
    width, height = image.size
    start = (int(y * height) * width + int(x * width)) * 4
    return pytest.approx(tuple(image.pixels[start:start + 4]), abs=0.01)


def start_bake(obj, size=32):
    material = obj.active_material
    channel = active_channel(find.paint_system_tree(material))
    bake.bake_channel(material, channel, (size, size), obj.data.uv_layers.active.name)
    return channel


def test_bake_shows_the_result_of_the_layers(plane):
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, SOLID, "Red", color=RED)
    edit.add_layer(tree, SOLID, "Green", color=GREEN, opacity=0.5)
    channel = start_bake(plane)
    # Half red and half green in linear color, stored as sRGB.
    assert pixel(channel.bake.image) == (0.735, 0.735, 0.0, 1.0)
    assert channel.use_bake
    assert [node.image for node in tree.shader_group.nodes if node.type == 'TEX_IMAGE'] == [channel.bake.image]


def test_bake_keeps_what_is_painted_where(plane):
    paint = images.new("Paint", 8, 8)
    bottom, top = [*RED * 4, *GREEN * 4], [*(0, 0, 0, 0) * 4, *RED * 4]
    paint.pixels = bottom * 4 + top * 4
    paint.pack()
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, IMAGE, "Paint", image=paint)
    find.group_node(plane.active_material).inputs["Color Alpha"].default_value = 0.0
    image = start_bake(plane, 64).bake.image
    assert pixel(image, 0.25, 0.25) == RED
    assert pixel(image, 0.75, 0.25) == GREEN
    assert pixel(image, 0.75, 0.75) == RED
    assert image.pixels[(48 * 64 + 16) * 4 + 3] == pytest.approx(0.0, abs=0.01)


@pytest.mark.parametrize("change", [
    lambda layer: setattr(layer, "opacity", 0.5),
    lambda layer: setattr(layer, "mute", True),
    lambda layer: edit.add_layer(layer.id_data, SOLID, "New"),
    lambda layer: edit.remove_layer(layer.id_data, layer),
    lambda layer: setattr(bpy.context.object.active_material, "paint_system_base_color", (0.0, 1.0, 0.0, 1.0)),
    lambda layer: paint(layer.image),
    lambda layer: ops.invert_image(),
], ids=["opacity", "hide", "add", "remove", "base", "paint", "filter"])
def test_a_bake_is_outdated_after_a_change(plane, change):
    layer = edit.add_layer(
        find.paint_system_tree(plane.active_material), IMAGE, "Paint", image=images.new("Paint", 4, 4, color=RED))
    layer.image.pack()
    channel = start_bake(plane, 4)
    bpy.context.view_layer.update()
    layer.label = "Renamed"
    channel.use_bake = False
    assert not bake.outdated.is_outdated(plane.active_material, channel)
    change(layer)
    bpy.context.view_layer.update()
    assert bake.outdated.is_outdated(plane.active_material, channel)
    start_bake(plane, 4)
    bpy.context.view_layer.update()
    assert not bake.outdated.is_outdated(plane.active_material, channel)


def paint(image):
    bpy.ops.ed.undo_push(message="Before")
    with bpy.context.temp_override(edit_image=image):
        bpy.ops.image.invert('EXEC_DEFAULT', True, invert_r=True)


def test_see_through_base_shows_in_the_bake(plane):
    plane.active_material.paint_system_base_color = (0.0, 1.0, 0.0, 0.5)
    tree = find.paint_system_tree(plane.active_material)
    image = start_bake(plane).bake.image
    assert pixel(image) == (0.0, 1.0, 0.0, 0.5)
    edit.add_layer(tree, SOLID, "Red", color=(1.0, 0.0, 0.0, 0.5))
    rows(active_channel(tree))[-1].layer.mute = True
    assert pixel(start_bake(plane).bake.image) == (1.0, 0.0, 0.0, 0.5)


def test_bake_leaves_the_scene_alone(plane):
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 4, 4))
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    scene = bpy.context.scene

    def state():
        return (
            plane.mode, scene.render.engine, bpy.context.view_layer.objects.active, plane.select_get(),
            [len(data) for data in (bpy.data.scenes, bpy.data.objects, bpy.data.materials, bpy.data.meshes)],
            [node.name for node in plane.active_material.node_tree.nodes])

    before = state()
    start_bake(plane)
    assert state() == before
    assert {image.name for image in bpy.data.images} == {"Paint", f"{plane.active_material.name} Color"}
    bpy.ops.object.mode_set(mode='OBJECT')


def test_baking_again_replaces_the_image_everywhere(plane):
    tree = find.paint_system_tree(plane.active_material)
    layer = edit.add_layer(tree, SOLID, "Red", color=RED)
    image = start_bake(plane).bake.image
    assert pixel(image) == RED
    name = image.name
    elsewhere = bpy.data.materials.new("Other")
    elsewhere.use_nodes = True
    user = elsewhere.node_tree.nodes.new("ShaderNodeTexImage")
    user.image = image
    layer.color = GREEN
    image = start_bake(plane, 64).bake.image
    assert user.image == image
    assert [other.name for other in bpy.data.images] == [name]
    assert tuple(image.size) == (64, 64)
    assert pixel(image) == GREEN


def test_remove_bake_brings_the_layers_back(plane):
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, SOLID, "Red", color=RED)
    channel = start_bake(plane)
    bake.remove_bake(channel)
    assert channel.bake.image is None
    assert len(bpy.data.images) == 0
    assert not any(node.type == 'TEX_IMAGE' for node in tree.shader_group.nodes)


def test_data_channels_bake_without_color_conversion(plane):
    tree = find.paint_system_tree(plane.active_material)
    setup.add_channel(tree, "Roughness")
    edit.add_layer(tree, SOLID, "Rough", color=(0.25, 0.25, 0.25, 1.0))
    assert pixel(start_bake(plane).bake.image) == (0.25, 0.25, 0.25, 1.0)


@pytest.mark.parametrize("type, shown", [
    ('COLOR', (0.25, 0.5, 0.75)), ('VECTOR', (0.25, 0.5, 0.75)), ('VALUE', (0.4649,) * 3)])
def test_custom_channels_bake(plane, type, shown):
    """A Value channel holds how light the paint is."""
    tree = find.paint_system_tree(plane.active_material)
    setup.add_custom_channel(tree, "Mask", type, 'NON_COLOR')
    layer = edit.add_layer(tree, SOLID, "Paint", color=(0.25, 0.5, 0.75, 1.0))
    assert pixel(start_bake(plane).bake.image) == (*shown, 1.0)
    bake.remove_bake(active_channel(tree))
    for hidden in (layer, rows(active_channel(tree))[-1].layer):
        hidden.mute = True
    changes.notify(tree)
    assert pixel(start_bake(plane).bake.image) == (0.0, 0.0, 0.0, 1.0)


def test_bake_every_object_that_uses_the_material(plane):
    """Two planes side by side in UV space fill one image."""
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, SOLID, "Red", color=RED)
    other = plane.copy()
    other.data = plane.data.copy()
    bpy.context.collection.objects.link(other)
    for obj, offset in ((plane, 0.0), (other, 0.5)):
        for loop in obj.data.uv_layers.active.data:
            loop.uv.x = loop.uv.x * 0.4 + offset
    image = start_bake(plane, 64).bake.image
    assert pixel(image, 0.2) == RED
    assert pixel(image, 0.7) == RED


def test_bake_ignores_other_materials_of_the_object(plane):
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, SOLID, "Red", color=RED)
    plane.data.materials.append(bpy.data.materials.new("Other"))
    plane.data.materials.append(None)
    assert pixel(start_bake(plane).bake.image) == RED


def test_bake_leaves_the_images_of_other_materials_alone(plane):
    first = plane.active_material
    painted = edit.add_layer(
        find.paint_system_tree(first), IMAGE, "Painted", image=images.new("Painted", 4, 4, color=RED)).image
    plane.data.materials.append(first.copy())
    plane.active_material_index = 1
    ops.make_single_user()
    assert canvas_of(first).image == painted
    start_bake(plane)
    ops.new_image_layer(size='CUSTOM', width=4, height=4)
    ops.merge_layer(direction='DOWN')
    assert pixel(painted) == RED
    assert not painted.is_dirty


def test_bake_a_stack_too_big_for_eevee(plane):
    tree = find.paint_system_tree(plane.active_material)
    for number in range(40):
        edit.add_layer(tree, IMAGE, str(number), image=images.new(str(number), 4, 4))
    edit.add_layer(tree, SOLID, "Red", color=RED)
    assert pixel(start_bake(plane).bake.image) == RED


def test_buttons(plane, tmp_path):
    ops.new_solid_color_layer()
    ops.add_channel(name="Roughness")
    ops.bake_all_channels(size='CUSTOM', width=16, height=8)
    tree = find.paint_system_tree(plane.active_material)
    assert [tuple(channel.bake.image.size) for channel in tree.channels] == [(16, 8), (16, 8)]
    ops.remove_bake()
    assert [channel.is_baked() for channel in tree.channels] == [True, False]
    ops.bake_channel(size='CUSTOM', width=8, height=8)

    ops.export_all_bakes(directory=str(tmp_path))
    assert sorted(path.name for path in tmp_path.iterdir()) == ["Plane_Color.png", "Plane_Roughness.png"]
    assert all(channel.bake.image.packed_file is not None for channel in tree.channels)
    assert len(bpy.data.images) == 2
    exported = bpy.data.images.load(str(tmp_path / "Plane_Color.png"))
    assert tuple(exported.pixels) == tuple(tree.channels[0].bake.image.pixels)


@pytest.mark.parametrize("name, file_format", [("Photo.png", 'PNG'), ("Photo.jpg", 'JPEG')])
def test_unsaved_strokes_on_an_image_from_a_file(plane, tmp_path, name, file_format):
    image = bpy.data.images.new("Photo", 8, 8)
    image.filepath_raw = str(tmp_path / name)
    image.file_format = file_format
    image.save()
    saved = (tmp_path / name).read_bytes()
    bpy.data.images.remove(image)

    ops.open_image_layer(filepath=str(tmp_path / name))
    image = bpy.data.images[name]
    image.pixels = GREEN * 64
    channel = active_channel(find.paint_system_tree(plane.active_material))
    bake.bake_channel(plane.active_material, channel, (8, 8), "UVMap")
    assert tuple(channel.bake.image.pixels[:4]) == GREEN
    assert tuple(image.pixels[:4]) == GREEN
    assert (image.is_dirty, image.packed_file, image.file_format) == (True, None, file_format)
    assert (tmp_path / name).read_bytes() == saved


def test_missing_uv_map(plane):
    ops.new_solid_color_layer()
    with pytest.raises(RuntimeError, match="No mesh with this material has a UV map"):
        ops.bake_channel(size='CUSTOM', width=8, height=8, uv_map="Other")
    plane.data.uv_layers.remove(plane.data.uv_layers[0])
    ops.bake_channel(size='CUSTOM', width=8, height=8, uv_map="")
    assert active_channel(find.paint_system_tree(plane.active_material)).bake.uv_map == "UVMap"


def test_nothing_to_paint_on_while_the_bake_shows(plane):
    ops.new_image_layer(size='CUSTOM', width=8, height=8)
    assert canvas_of(plane.active_material).image is not None
    channel = start_bake(plane)
    assert canvas_of(plane.active_material).image is None
    channel.use_bake = False
    assert canvas_of(plane.active_material).image is not None


def test_single_user_copy_has_its_own_bake(plane):
    ops.new_solid_color_layer()
    image = start_bake(plane).bake.image
    material = plane.active_material.copy()
    setup.make_single_user(material)
    assert active_channel(find.paint_system_tree(material)).bake.image not in {None, image}


def test_bake_survives_saving(plane, tmp_path):
    edit.add_layer(find.paint_system_tree(plane.active_material), SOLID, "Red", color=RED)
    start_bake(plane)
    path = str(tmp_path / "bake.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    channel = active_channel(find.paint_system_tree(bpy.context.object.active_material))
    assert channel.is_baked()
    assert pixel(channel.bake.image) == RED


def test_hidden_objects_and_other_outputs(plane):
    """Neither an object hidden from renders nor an output made for Cycles stops the bake."""
    edit.add_layer(find.paint_system_tree(plane.active_material), SOLID, "Red", color=RED)
    plane.hide_render = True
    output = plane.active_material.node_tree.nodes.new("ShaderNodeOutputMaterial")
    output.target = 'CYCLES'
    assert pixel(start_bake(plane).bake.image) == RED


def test_space_without_faces_is_transparent(plane):
    tree = find.paint_system_tree(plane.active_material)
    edit.add_layer(tree, SOLID, "Red", color=RED)
    start_bake(plane, 64)
    for loop in plane.data.uv_layers.active.data:
        loop.uv.x *= 0.5
    image = start_bake(plane, 64).bake.image
    assert pixel(image, 0.25) == RED
    assert pixel(image, 0.9) == (0.0, 0.0, 0.0, 0.0)


def test_undo(plane):
    ops.new_solid_color_layer('EXEC_DEFAULT', True)
    bpy.ops.ed.undo_push(message="Layer")
    ops.bake_channel('EXEC_DEFAULT', True, size='CUSTOM', width=8, height=8)
    ops.bake_channel('EXEC_DEFAULT', True, size='CUSTOM', width=16, height=16)

    def channel():
        return active_channel(find.paint_system_tree(bpy.context.object.active_material))

    assert tuple(channel().bake.image.size) == (16, 16)
    bpy.ops.ed.undo()
    assert channel().is_baked()
    assert tuple(channel().bake.image.size) == (8, 8)
    bpy.ops.ed.undo()
    assert channel().bake.image is None
    assert not any(node.type == 'TEX_IMAGE' for node in channel().id_data.shader_group.nodes)
    bpy.ops.ed.redo()
    assert channel().is_baked()


def test_exported_image_is_a_png_of_its_own(tmp_path):
    """Not a renamed JPEG, and without saving unsaved strokes to the file of the image."""
    settings = bpy.context.scene.render.image_settings
    settings.file_format = 'JPEG'
    source, copy = tmp_path / "photo.jpg", tmp_path / "copy.png"
    images.new("Photo", 8, 8, color=(0.5, 0.5, 0.5, 1.0)).save_render(str(source))
    before = source.read_bytes()
    image = bpy.data.images.load(str(source))
    image.pixels.foreach_set([1.0, 0.0, 0.0, 1.0] * 64)
    image.update()
    images.export(image, copy)
    assert copy.read_bytes().startswith(b"\x89PNG") and source.read_bytes() == before and image.is_dirty
    assert tuple(bpy.data.images.load(str(copy)).pixels[:4]) == (1.0, 0.0, 0.0, 1.0)
