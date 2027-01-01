import bpy
import pytest

from paint_system import bake
from paint_system.compiler import presets
from paint_system.material import find, setup
from paint_system.nodes.node_group_layer import shown_nodes
from paint_system.stack import edit
from paint_system.stack.active import active_channel, active_layer
from paint_system.stack.read import is_adjustment, rows

ops = bpy.ops.paint_system
SIZE = 32


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def baked():
    """The colors of the active channel, as (x, y) -> linear value of the red channel."""
    obj = bpy.context.object
    channel = active_channel(tree())
    bake.bake_channel(obj.active_material, channel, (SIZE, SIZE), obj.data.uv_layers.active.name)
    pixels = list(channel.bake.image.pixels)
    bake.remove_bake(channel)

    def value(x, y):
        stored = pixels[(int(y * SIZE) * SIZE + int(x * SIZE)) * 4]
        return stored / 12.92 if stored <= 0.04045 else ((stored + 0.055) / 1.055) ** 2.4

    return value


def test_linear_gradient_follows_its_guide(plane):
    ops.new_gradient_layer(gradient='LINEAR')
    layer = active_layer(tree())
    assert layer.label == "Gradient 1"
    assert layer.object.parent == plane
    value = baked()
    assert value(0.5, 0.25) == pytest.approx(0.25, abs=0.03)
    assert value(0.1, 0.75) == pytest.approx(0.75, abs=0.03)

    layer.object.location.y += 1.0  # half of the plane
    bpy.context.view_layer.update()
    value = baked()
    assert value(0.5, 0.25) == pytest.approx(0.0, abs=0.01)
    assert value(0.5, 0.75) == pytest.approx(0.25, abs=0.03)


def test_radial_gradient_starts_in_the_center(plane):
    plane.scale = (3.0, 3.0, 3.0)
    plane.location = (5.0, 0.0, 0.0)
    bpy.context.view_layer.update()
    ops.new_gradient_layer(gradient='RADIAL')
    value = baked()
    assert value(0.5, 0.5) == pytest.approx(0.0, abs=0.05)
    assert value(0.75, 0.5) == pytest.approx(0.5, abs=0.05)
    assert value(0.02, 0.02) == pytest.approx(1.0, abs=0.01)


def test_gradient_goes_up_a_tall_mesh(cube):
    ops.new_gradient_layer(gradient='LINEAR')
    guide = active_layer(tree()).object
    assert tuple(guide.matrix_world.translation) == pytest.approx((0.0, 0.0, -1.0))
    assert tuple(guide.scale) == pytest.approx((2.0, 2.0, 2.0))


def guides():
    return [obj for obj in bpy.data.objects if obj.type == 'EMPTY']


def test_each_copy_has_a_guide_of_its_own(cube):
    ops.new_gradient_layer(gradient='LINEAR')
    guide = active_layer(tree()).object
    guide.location.z = 0.5
    ops.duplicate_layer()
    copy = active_layer(tree()).object
    assert copy != guide
    assert (copy.parent, copy.matrix_world) == (guide.parent, guide.matrix_world)
    assert copy.users_collection == guide.users_collection
    ops.remove_layer()
    assert guides() == [guide]
    active_layer(tree()).object = cube
    ops.duplicate_layer()
    assert active_layer(tree()).object == cube


def test_guide_is_removed_with_the_last_layer_that_uses_it(cube):
    ops.new_gradient_layer(gradient='LINEAR')
    guide = active_layer(tree()).object
    ops.copy_layer()
    ops.paste_linked_layers()
    ops.remove_layer()
    assert guides() == [guide]
    ops.remove_layer()
    assert guides() == []

    ops.new_gradient_layer(gradient='LINEAR')
    active_layer(tree()).object = cube
    ops.remove_layer()
    assert cube.name in bpy.data.objects


def test_removing_paint_system_removes_its_guides(cube):
    ops.new_gradient_layer(gradient='LINEAR')
    first = cube.active_material
    cube.active_material = second = first.copy()
    ops.make_single_user()
    assert len(guides()) == 2
    setup.remove(second)
    assert len(guides()) == 1
    setup.remove(first)
    assert guides() == []


def test_guide_follows_the_object_that_the_layer_is_pasted_on(cube):
    ops.new_gradient_layer(gradient='LINEAR')
    ops.copy_layer()
    bpy.ops.mesh.primitive_cube_add(location=(5.0, 0.0, 0.0))
    ops.paste_layers()
    bpy.context.view_layer.update()
    guide = active_layer(tree()).object
    assert guide.parent == bpy.context.object
    assert tuple(guide.matrix_world.translation) == pytest.approx((5.0, 0.0, -1.0))


def test_select_guide(cube):
    ops.new_gradient_layer()
    ops.toggle_paint_mode()
    guide = active_layer(tree()).object
    assert ops.select_guide() == {'FINISHED'}
    assert bpy.context.mode == 'OBJECT'
    assert bpy.context.object == cube
    assert [obj for obj in bpy.data.objects if obj.select_get()] == [guide]


@pytest.mark.parametrize("texture", [identifier for identifier, _name, _description in presets.TEXTURES])
def test_textures(plane, texture):
    assert ops.new_texture_layer(texture=texture) == {'FINISHED'}
    layer = active_layer(tree())
    assert layer.coordinates == 'UV'
    value = baked()
    assert len({round(value(x / 16, y / 16), 2) for x in range(16) for y in range(16)}) > 1
    shown = [node.bl_idname for node in shown_nodes(layer.node_group)]
    assert (shown[-1] == "ShaderNodeValToRGB") == (texture not in {'CHECKER', 'BRICK'})


def test_layers_are_numbered(cube):
    for _ in range(2):
        ops.new_texture_layer(texture='NOISE')
        ops.new_adjustment_layer(adjustment='CURVES')
    assert [row.layer.label for row in rows(active_channel(tree()))] == [
        "Curves 2", "Noise 2", "Curves 1", "Noise 1", "Base"]


def test_curves_and_gradient_map_change_what_is_below(plane):
    edit.add_layer(tree(), "PaintSystemSolidColorLayerNode", "Gray", color=(0.25, 0.25, 0.25, 1.0))
    ops.new_adjustment_layer(adjustment='CURVES')
    layer = active_layer(tree())
    assert is_adjustment(layer)
    assert layer.label == "Curves 1"
    assert baked()(0.5, 0.5) == pytest.approx(0.25, abs=0.01)
    curves = shown_nodes(layer.node_group)[0]
    for point, height in zip(curves.mapping.curves[3].points, (1.0, 0.0)):
        point.location.y = height
    curves.mapping.update()
    curves.id_data.update_tag()
    assert baked()(0.5, 0.5) == pytest.approx(0.75, abs=0.01)
    ops.remove_layer()

    ops.new_adjustment_layer(adjustment='GRADIENT_MAP')
    ramp = shown_nodes(active_layer(tree()).node_group)[0].color_ramp
    ramp.elements[0].color = (1.0, 0.0, 0.0, 1.0)
    ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    assert baked()(0.5, 0.5) == pytest.approx(0.75, abs=0.02)


def test_a_group_the_artist_made(plane):
    group = bpy.data.node_groups.new("Mine", "ShaderNodeTree")
    ops.new_node_group_layer(node_group="Mine")
    assert baked()(0.5, 0.5) == pytest.approx(0.8, abs=0.01)  # it shows nothing yet

    group.interface.new_socket("Result", in_out='OUTPUT', socket_type="NodeSocketColor")
    color = group.nodes.new("ShaderNodeRGB")
    color.outputs[0].default_value = (0.5, 0.0, 0.0, 1.0)
    group.links.new(color.outputs[0], group.nodes.new("NodeGroupOutput").inputs[0])
    active_layer(tree()).node_group = group
    assert baked()(0.5, 0.5) == pytest.approx(0.5, abs=0.01)


def test_alpha_of_a_group_fades_the_adjustment(plane):
    group = bpy.data.node_groups.new("Mine", "ShaderNodeTree")
    group.interface.new_socket("Color", in_out='INPUT', socket_type="NodeSocketColor")
    group.interface.new_socket("New", in_out='OUTPUT', socket_type="NodeSocketColor")
    group.interface.new_socket("Alpha", in_out='OUTPUT', socket_type="NodeSocketFloat")
    output = group.nodes.new("NodeGroupOutput")
    output.inputs["New"].default_value = (0.0, 0.0, 0.0, 1.0)
    output.inputs["Alpha"].default_value = 0.25
    ops.new_node_group_layer(node_group="Mine")
    assert baked()(0.5, 0.5) == pytest.approx(0.6, abs=0.01)


def test_wrong_node_group_is_refused(cube):
    with pytest.raises(RuntimeError, match="Choose a shader node group"):
        ops.new_node_group_layer(node_group="Missing")
    assert tree() is None


def test_copies_have_their_own_group(cube):
    ops.new_texture_layer(texture='NOISE')
    original = active_layer(tree()).node_group
    ops.duplicate_layer()
    assert active_layer(tree()).node_group not in {None, original}

    material = cube.active_material.copy()
    setup.make_single_user(material)
    groups = {row.layer.node_group for row in rows(active_channel(find.paint_system_tree(material)))[:-1]}
    assert len(groups) == 2
    assert not groups & {row.layer.node_group for row in rows(active_channel(tree()))[:-1]}


def test_merging_a_gradient_with_a_texture(plane):
    ops.new_texture_layer(texture='CHECKER')
    ops.new_gradient_layer(gradient='LINEAR')
    active_layer(tree()).opacity = 0.5
    before = baked()
    assert ops.merge_layer(direction='DOWN') == {'FINISHED'}
    after = baked()
    assert len(rows(active_channel(tree()))) == 2
    assert [obj for obj in bpy.data.objects if obj.type == 'EMPTY'] == []
    for x, y in ((0.35, 0.35), (0.55, 0.75), (0.85, 0.15)):
        assert after(x, y) == pytest.approx(before(x, y), abs=0.05)


def test_distance_gradient(cube):
    ops.new_gradient_layer(gradient='DISTANCE')
    layer = active_layer(tree())
    assert guides() == []
    start, end, ramp = shown_nodes(layer.node_group)
    assert [(node.label, node.outputs[0].default_value) for node in (start, end)] == [("Start", 0.0), ("End", 10.0)]
    assert ramp.type == 'VALTORGB'
