import bpy
import numpy as np
import pytest

from paint_system import bake
from paint_system.material import find
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, active_layer, select
from paint_system.stack.read import mask_of, rows, source_of

ops = bpy.ops.paint_system
SOLID = "PaintSystemSolidColorLayerNode"
IMAGE = "PaintSystemImageLayerNode"
MASK = "PaintSystemImageMaskNode"
ADJUSTMENT = "PaintSystemAdjustmentLayerNode"
SIZE = 16
PIXELS = {"size": 'CUSTOM', "width": SIZE, "height": SIZE}


@pytest.fixture
def tree(plane):
    return find.paint_system_tree(plane.active_material)


def noise(name, seed, is_data=False):
    """An image with a different color and alpha in every pixel."""
    image = images.new(name, SIZE, SIZE, is_data=is_data)
    image.pixels.foreach_set(np.random.default_rng(seed).random(SIZE * SIZE * 4, dtype=np.float32))
    image.pack()
    return image


def look():
    """What the material shows, as pixels."""
    material = bpy.context.object.active_material
    channel = active_channel(find.paint_system_tree(material))
    bake.bake_channel(material, channel, (SIZE, SIZE), "UVMap")
    pixels = np.empty(SIZE * SIZE * 4, dtype=np.float32)
    channel.bake_image.pixels.foreach_get(pixels)
    bake.remove_bake(channel)
    return pixels


def names(tree):
    return [row.layer.label for row in rows(active_channel(tree))]


def merge_keeps_the_look(operator, **options):
    before = look()
    counts = datablocks()
    assert operator(**options) == {'FINISHED'}
    # An image stores 256 steps, so merging can round a color to the next one.
    assert look() == pytest.approx(before, abs=0.02)
    assert all(now <= then for now, then in zip(datablocks(), counts, strict=True))


def datablocks():
    return [len(data) for data in (bpy.data.materials, bpy.data.node_groups, bpy.data.scenes, bpy.data.objects)]


def test_merge_down(tree):
    edit.add_layer(tree, SOLID, "Under", color=(0.1, 0.4, 0.2, 1.0))
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 1), opacity=0.8)
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2), opacity=0.6)
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert names(tree) == ["Bottom", "Under", "Base"]
    merged = active_layer(tree)
    assert merged.label == "Bottom" and merged.opacity == 1.0
    assert tuple(merged.image.size) == (SIZE, SIZE)
    assert merged.image.packed_file is not None


def test_merge_in_a_channel_without_an_alpha(tree):
    ops.add_channel(name="Roughness")
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 1, is_data=True), opacity=0.8)
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2, is_data=True), opacity=0.6)
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert min(list(active_layer(tree).image.pixels)[3::4]) < 0.9


def test_merge_up(tree):
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 1))
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2))
    select(tree, next(node for node in tree.nodes if node.label == "Bottom"))
    merge_keeps_the_look(ops.merge_layer, direction='UP')
    assert names(tree) == ["Bottom", "Base"]


def test_lowest_layer_keeps_its_blend_mode(tree):
    """The merged layer blends like the bottom one did, so a clipped layer on top looks the same."""
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 1), blend_mode='MULTIPLY', opacity=0.7)
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2), clip=True, blend_mode='SCREEN')
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert active_layer(tree).blend_mode == 'MULTIPLY'


def test_merge_with_a_mask(tree):
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 1))
    top = edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2))
    edit.add_mask(tree, top, MASK, "Mask", image=noise("Mask", 3, is_data=True))
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert not any(node.bl_idname == MASK for node in tree.nodes)


def test_merge_an_adjustment(tree):
    edit.add_layer(tree, SOLID, "Bottom", color=(0.7, 0.3, 0.2, 1.0))
    edit.add_layer(tree, ADJUSTMENT, "Invert", adjustment='INVERT')
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert names(tree) == ["Bottom", "Base"]


def test_merge_layers_clipped_to_the_same_layer(tree):
    edit.add_layer(tree, IMAGE, "Under", image=noise("Under", 1))
    edit.add_layer(tree, IMAGE, "Bottom", image=noise("Bottom", 2), clip=True)
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 3), clip=True)
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert active_layer(tree).clip


def test_convert_a_folder(tree):
    folder = edit.add_layer(tree, "PaintSystemFolderNode", "Face", opacity=0.5)
    edit.add_layer(tree, IMAGE, "One", image=noise("One", 1))
    edit.add_layer(tree, IMAGE, "Two", image=noise("Two", 2))
    folder.blend_mode = 'MULTIPLY'
    edit.add_mask(tree, folder, MASK, "Mask", image=noise("Mask", 3, is_data=True))
    merge_keeps_the_look(ops.convert_to_image, **PIXELS)
    assert names(tree) == ["Face", "Base"]
    converted = active_layer(tree)
    assert (converted.blend_mode, converted.opacity) == ('MULTIPLY', 0.5)
    assert mask_of(converted).label == "Mask"


def test_convert_a_gradient_below_a_clipped_layer(tree):
    ops.new_gradient_layer(gradient='LINEAR')
    gradient = active_layer(tree)
    gradient.opacity = 0.25
    edit.add_layer(tree, IMAGE, "Top", image=noise("Top", 2), clip=True)
    select(tree, gradient)
    merge_keeps_the_look(ops.convert_to_image, **PIXELS)
    assert names(tree) == ["Top", "Gradient 1", "Base"]
    assert active_layer(tree).opacity == 0.25
    assert not ops.convert_to_image.poll()


def test_convert_a_hidden_layer(tree):
    edit.add_layer(tree, SOLID, "Red", color=(1.0, 0.0, 0.0, 1.0), mute=True)
    ops.convert_to_image(**PIXELS)
    assert active_layer(tree).mute
    assert tuple(active_layer(tree).image.pixels[:4]) == (1.0, 0.0, 0.0, 1.0)


def test_convert_a_linked_layer(tree):
    edit.add_layer(tree, SOLID, "Red", color=(1.0, 0.0, 0.0, 1.0))
    ops.copy_layer()
    ops.paste_linked_layers()
    merge_keeps_the_look(ops.convert_to_image, **PIXELS)
    assert [source_of(row.layer).bl_idname for row in rows(active_channel(tree))][:2] == [IMAGE, SOLID]
    ops.new_adjustment_layer(adjustment='INVERT')
    assert not ops.convert_to_image.poll()


def test_merge_inside_a_folder(tree):
    edit.add_layer(tree, "PaintSystemFolderNode", "Face")
    edit.add_layer(tree, IMAGE, "One", image=noise("One", 1))
    edit.add_layer(tree, IMAGE, "Two", image=noise("Two", 2))
    merge_keeps_the_look(ops.merge_layer, direction='DOWN')
    assert names(tree) == ["Face", "One", "Base"]


def test_largest_image_sets_the_size(tree):
    edit.add_layer(tree, IMAGE, "Bottom", image=images.new("Small", 4, 4))
    edit.add_layer(tree, IMAGE, "Top", image=images.new("Large", 32, 8))
    ops.merge_layer(direction='DOWN')
    assert tuple(active_layer(tree).image.size) == (32, 8)


def test_paint_for_other_objects_is_kept(plane, tree):
    """Another material shares the layers, and its object uses the other half of the image."""
    other = plane.copy()
    other.data = plane.data.copy()
    other.data.materials[0] = plane.active_material.copy()
    bpy.context.collection.objects.link(other)
    for obj, offset in ((plane, 0.0), (other, 0.5)):
        for loop in obj.data.uv_layers.active.data:
            loop.uv.x = loop.uv.x * 0.4 + offset
    edit.add_layer(tree, SOLID, "Bottom", color=(1.0, 0.0, 0.0, 1.0))
    edit.add_layer(tree, IMAGE, "Top", image=images.new("Top", 64, 64))
    ops.merge_layer(direction='DOWN')
    image = active_layer(tree).image
    for x in (12, 45):
        assert image.pixels[(32 * 64 + x) * 4 + 3] == 1.0


@pytest.mark.parametrize("change, message", [
    (lambda bottom, top: setattr(bottom, "mute", True), "hidden"),
    (lambda bottom, top: setattr(bottom, "lock", True), "locked"),
    (lambda bottom, top: setattr(bottom, "clip", True), "clipped"),
])
def test_merges_that_would_change_the_look(tree, change, message):
    edit.add_layer(tree, SOLID, "Under")
    bottom = edit.add_layer(tree, SOLID, "Bottom")
    top = edit.add_layer(tree, SOLID, "Top")
    change(bottom, top)
    with pytest.raises(RuntimeError, match=message):
        ops.merge_layer(direction='DOWN')
    assert names(tree) == ["Top", "Bottom", "Under", "Base"]


def test_nothing_to_merge_with(tree):
    edit.add_layer(tree, SOLID, "Only")
    for direction, message in (('UP', "no layer above"), ('DOWN', "Base layer")):
        with pytest.raises(RuntimeError, match=message):
            ops.merge_layer(direction=direction)


def test_undo_a_merge(tree):
    edit.add_layer(tree, SOLID, "Bottom")
    edit.add_layer(tree, SOLID, "Top")
    bpy.ops.ed.undo_push(message="Layers")
    ops.merge_layer('EXEC_DEFAULT', True, direction='DOWN')
    bpy.ops.ed.undo()
    tree = find.paint_system_tree(bpy.context.object.active_material)
    assert names(tree) == ["Top", "Bottom", "Base"]
    bpy.ops.ed.redo()
    tree = find.paint_system_tree(bpy.context.object.active_material)
    assert names(tree) == ["Bottom", "Base"]
