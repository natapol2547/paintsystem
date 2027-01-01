import bpy
import pytest

from paint_system.material import find, setup
from paint_system.material.uv import ensure_uv_map
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, active_layer, select_channel
from paint_system.stack.read import group_output, is_data, rows

ops = bpy.ops.paint_system


def snapshot(material):
    """Everything about a material that Paint System must give back."""
    tree = material.node_tree
    links = sorted(
        (link.from_node.name, link.from_socket.identifier, link.to_node.name, link.to_socket.identifier)
        for link in tree.links)
    values = {
        (node.name, socket.identifier): _rounded(socket.default_value)
        for node in tree.nodes for socket in node.inputs if hasattr(socket, "default_value")
    }
    return sorted(node.name for node in tree.nodes), links, values


def _rounded(value):
    return [round(part, 5) for part in value] if hasattr(value, "__len__") else round(value, 5)


def node_of(material, idname):
    return next(node for node in material.node_tree.nodes if node.bl_idname == idname)


def principled(material):
    return node_of(material, "ShaderNodeBsdfPrincipled")


def test_a_value_moves_to_the_group_and_back(cube):
    material = cube.active_material
    principled(material).inputs["Base Color"].default_value = (0.1, 0.2, 0.3, 1.0)
    before = snapshot(material)

    tree = setup.ensure_tree(cube)
    group = find.group_node(material)
    assert find.paint_system_tree(material) == tree
    assert tuple(group.inputs["Color"].default_value) == pytest.approx((0.1, 0.2, 0.3, 1.0))
    assert principled(material).inputs["Base Color"].links[0].from_node == group
    assert [row.layer.label for row in rows(active_channel(tree))] == ["Base"]
    assert setup.ensure_tree(cube) == tree

    setup.remove(material)
    assert snapshot(material) == before
    assert len(bpy.data.node_groups) == 0


def test_an_existing_texture_feeds_the_group(cube):
    material = cube.active_material
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    material.node_tree.links.new(texture.outputs["Color"], principled(material).inputs["Base Color"])
    before = snapshot(material)
    assert find.base(material).node == texture

    tree = setup.ensure_tree(cube)
    assert find.group_node(material).inputs["Color"].links[0].from_node == texture
    assert find.base(material, tree.channels["Color"]).node == texture

    setup.remove(material)
    assert snapshot(material) == before


def test_edits_to_the_base_color_survive_removal(cube):
    material = cube.active_material
    setup.ensure_tree(cube)
    find.group_node(material).inputs["Color"].default_value = (1.0, 0.0, 0.0, 1.0)
    setup.remove(material)
    assert tuple(principled(material).inputs["Base Color"].default_value) == (1.0, 0.0, 0.0, 1.0)


def test_object_without_a_material_gets_one(cube):
    cube.data.materials.clear()
    setup.ensure_tree(cube)
    assert find.group_node(cube.active_material) is not None


def test_empty_material_slot_gets_a_material(cube):
    cube.active_material = None
    assert len(cube.material_slots) == 1
    setup.ensure_tree(cube)
    assert len(cube.material_slots) == 1
    assert cube.active_material is not None


def test_surface_is_found_behind_mix_shaders(cube):
    material = cube.active_material
    nodes, links = material.node_tree.nodes, material.node_tree.links
    output = node_of(material, "ShaderNodeOutputMaterial")
    mix = nodes.new("ShaderNodeMixShader")
    reroute = nodes.new("NodeReroute")
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    links.new(principled(material).outputs[0], mix.inputs[1])
    links.new(diffuse.outputs[0], reroute.inputs[0])
    links.new(reroute.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    nodes.active = output
    assert find.surface(material) == principled(material)
    nodes.active = diffuse
    assert find.surface(material) == diffuse
    setup.ensure_tree(cube)
    nodes.active = principled(material)
    assert find.surface(material) == diffuse


def test_material_without_a_surface(cube):
    material = cube.active_material
    nodes = material.node_tree.nodes
    nodes.clear()
    emission = nodes.new("ShaderNodeEmission")
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(emission.outputs[0], output.inputs["Surface"])
    assert find.base(material) is None
    with pytest.raises(ValueError):
        setup.ensure_tree(cube)
    assert len(bpy.data.node_groups) == 0

    setup.add_surface(cube)
    assert find.surface(material) == principled(material)
    assert output.name in nodes
    setup.ensure_tree(cube)


def test_channels(cube):
    material = cube.active_material
    principled(material).inputs["Roughness"].default_value = 0.25
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    assert find.available_channels(material) == ["Metallic", "Roughness", "Emission", "Normal", "Height"]

    setup.add_channel(tree, "Roughness")
    assert active_channel(tree).name == "Roughness"
    assert active_layer(tree) == rows(active_channel(tree))[0].layer
    assert "Roughness" not in find.available_channels(material)
    assert find.group_node(material).inputs["Roughness"].default_value == 0.25
    assert principled(material).inputs["Roughness"].is_linked

    setup.remove_channel(active_channel(tree))
    assert active_channel(tree).name == "Color"
    assert not principled(material).inputs["Roughness"].is_linked
    assert principled(material).inputs["Roughness"].default_value == 0.25
    assert len(tree.nodes) == 2

    setup.add_channel(tree, "Metallic")
    setup.remove(material)
    assert snapshot(material) == before


def normals(material):
    """The kinds of nodes in front of the shader's Normal, nearest first, up to the first that is no Bump."""
    nodes, last = find.normal_nodes(principled(material))
    kinds = [node.bl_idname for node in nodes]
    if last.is_linked and last.links[0].from_node not in nodes:
        kinds.append(last.links[0].from_node.bl_idname)
    return kinds


BUMP, NORMAL_MAP = "ShaderNodeBump", "ShaderNodeNormalMap"


@pytest.mark.parametrize("order", [("Height", "Normal"), ("Normal", "Height")])
def test_height_goes_on_top_of_the_normal_map(cube, order):
    material = cube.active_material
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    for name in order:
        setup.add_channel(tree, name)
    assert normals(material) == [BUMP, NORMAL_MAP]
    group = find.group_node(material)
    assert group.inputs["Height"].default_value == 0.5
    assert tuple(group.inputs["Normal"].default_value) == (0.5, 0.5, 1.0, 1.0)

    for name in order:
        select_channel(tree, tree.channels[name])
        setup.remove_channel(active_channel(tree))
    assert normals(material) == []
    setup.remove(material)
    assert snapshot(material) == before


def test_renamed_channels_still_paint_the_same(cube):
    material = cube.active_material
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    for name in find.available_channels(material):
        setup.add_channel(tree, name)
    linked = {channel.name: find.group_node(material).outputs[channel.name].links[0].to_socket
              for channel in tree.channels}
    for channel in tree.channels:
        channel.name = f"My {channel.name}"
    group = find.group_node(material)
    assert {name: group.outputs[f"My {name}"].links[0].to_socket for name in linked} == linked
    assert find.available_channels(material) == []
    assert alpha_source(material) == "My Color Alpha"
    assert find.normal_node(material, tree.channels["My Height"]).bl_idname == BUMP
    assert find.strength_inputs(material, tree.channels["My Emission"])
    material.paint_system_base_color = (1.0, 0.0, 0.0, 0.5)
    assert group.inputs["My Color Alpha"].default_value == 0.5
    material.paint_system_base_color = (0.8, 0.8, 0.8, 1.0)
    setup.remove(material)
    assert snapshot(material) == before


def test_channel_names_are_unique(cube):
    tree = setup.ensure_tree(cube)
    setup.add_custom_channel(tree, "Color", 'COLOR', 'COLOR')
    setup.add_custom_channel(tree, "Color Alpha", 'VALUE', 'NON_COLOR')  # the name of a socket of Color
    setup.add_custom_channel(tree, "Glow", 'COLOR', 'COLOR')
    names = [channel.name for channel in tree.channels]
    assert names == ["Color", "Color.001", "Color Alpha.001", "Glow"]
    tree.channels["Glow"].name = "Color"
    tree.channels["Color Alpha.001"].name = " "
    assert [channel.name for channel in tree.channels] == ["Color", "Color.001", "Channel", "Color.002"]
    assert [socket.name for socket in group_output(tree).inputs] == [channel.name for channel in tree.channels]


@pytest.mark.parametrize("type, color_space, socket, base", [
    ('COLOR', 'COLOR', 'RGBA', (1.0, 1.0, 1.0, 1.0)),
    ('COLOR', 'NON_COLOR', 'RGBA', (1.0, 1.0, 1.0, 1.0)),
    ('VALUE', 'NON_COLOR', 'VALUE', 0.0),
    ('VECTOR', 'NON_COLOR', 'VECTOR', (0.0, 0.0, 0.0)),
])
def test_custom_channels(cube, type, color_space, socket, base):
    material = cube.active_material
    tree = setup.ensure_tree(cube)
    before = snapshot(material)
    setup.add_custom_channel(tree, "Metallic", type, color_space)  # the name alone does not link it
    channel = active_channel(tree)
    group = find.group_node(material)
    assert not group.outputs["Metallic"].is_linked
    assert group.inputs["Metallic"].type == group.outputs["Metallic"].type == socket
    value = group.inputs["Metallic"].default_value
    assert (value if socket == 'VALUE' else tuple(value)) == base
    assert is_data(channel) == (color_space == 'NON_COLOR')
    assert "Metallic" in find.available_channels(material)

    emission = material.node_tree.nodes.new("ShaderNodeEmission")
    material.node_tree.links.new(group.outputs["Metallic"], emission.inputs["Strength"])
    setup.remove_channel(channel)
    material.node_tree.nodes.remove(emission)
    assert snapshot(material) == before


def test_the_material_has_a_normal_map_already(cube):
    material = cube.active_material
    nodes, links = material.node_tree.nodes, material.node_tree.links
    texture, normal_map = nodes.new("ShaderNodeTexImage"), nodes.new(NORMAL_MAP)
    links.new(texture.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], principled(material).inputs["Normal"])
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Normal")
    setup.add_channel(tree, "Height")
    group = find.group_node(material)
    assert group.inputs["Normal"].links[0].from_node == texture
    assert find.normal_node(material, tree.channels["Normal"]) == normal_map
    assert normals(material) == [BUMP, NORMAL_MAP]
    setup.remove(material)
    assert snapshot(material) == before


def test_a_normal_that_is_not_a_normal_map(cube):
    material = cube.active_material
    geometry = material.node_tree.nodes.new("ShaderNodeNewGeometry")
    material.node_tree.links.new(geometry.outputs["Normal"], principled(material).inputs["Normal"])
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    assert "Normal" not in find.available_channels(material)
    setup.add_channel(tree, "Height")
    assert normals(material) == [BUMP, "ShaderNodeNewGeometry"]
    setup.remove(material)
    assert snapshot(material) == before


@pytest.mark.parametrize("strength", [0.0, 3.0])
def test_emission_shows_only_where_it_is_painted(cube, strength):
    material = cube.active_material
    shader = principled(material)
    shader.inputs["Emission Color"].default_value = (0.1, 0.2, 0.3, 1.0)
    shader.inputs["Emission Strength"].default_value = strength
    before = snapshot(material)
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Emission")
    assert shader.inputs["Emission Strength"].default_value == (strength or 1.0)
    base = tuple(find.group_node(material).inputs["Emission"].default_value)
    assert base == pytest.approx((0.1, 0.2, 0.3, 1.0) if strength else (0.0, 0.0, 0.0, 1.0))
    assert not is_data(active_channel(tree))
    setup.remove(material)
    assert snapshot(material) == before


def test_emission_after_the_shader_was_replaced(cube):
    material = cube.active_material
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Emission")
    nodes = material.node_tree.nodes
    shader = principled(material)
    group = find.group_node(material)
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    material.node_tree.links.new(group.outputs["Color"], diffuse.inputs["Color"])
    material.node_tree.links.new(group.outputs["Emission"], diffuse.inputs["Roughness"])
    material.node_tree.links.new(diffuse.outputs[0], node_of(material, "ShaderNodeOutputMaterial").inputs["Surface"])
    nodes.remove(shader)
    assert find.strength_inputs(material, tree.channels["Emission"]) == []
    setup.remove(material)
    assert find.group_node(material) is None


def alpha_source(material):
    """The socket of the Paint System group that drives the shader's Alpha, or None."""
    link = next(iter(principled(material).inputs["Alpha"].links), None)
    return link.from_socket.name if link is not None and link.from_node == find.group_node(material) else None


def test_the_color_channel_drives_alpha(cube):
    material = cube.active_material
    principled(material).inputs["Alpha"].default_value = 0.75
    before = snapshot(material)
    setup.ensure_tree(cube)
    assert alpha_source(material) == "Color Alpha"
    assert find.group_node(material).inputs["Color Alpha"].default_value == 0.75

    setup.remove(material)
    assert snapshot(material) == before


def test_an_alpha_texture_stays_under_the_layers(cube):
    material = cube.active_material
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    material.node_tree.links.new(texture.outputs["Color"], principled(material).inputs["Base Color"])
    material.node_tree.links.new(texture.outputs["Alpha"], principled(material).inputs["Alpha"])
    before = snapshot(material)
    setup.ensure_tree(cube)
    group = find.group_node(material)
    assert group.inputs["Color Alpha"].links[0].from_socket == texture.outputs["Alpha"]
    assert alpha_source(material) == "Color Alpha"

    setup.remove(material)
    assert snapshot(material) == before


def test_only_the_color_channel_starts_with_an_alpha(cube):
    tree = setup.ensure_tree(cube)
    group = find.group_node(cube.active_material)
    for name in find.available_channels(cube.active_material):
        setup.add_channel(tree, name)
    for sockets in (group.inputs, group.outputs):
        assert [name for name in sockets.keys() if "Alpha" in name] == ["Color Alpha"]
    ops.toggle_channel_alpha()
    assert group.inputs[f"{active_channel(tree).name} Alpha"].default_value == 1.0


@pytest.mark.parametrize("has_texture", [False, True])
def test_the_alpha_of_a_channel_can_be_turned_off_and_on(cube, has_texture):
    material = cube.active_material
    alpha = principled(material).inputs["Alpha"]
    alpha.default_value = 0.75
    if has_texture:
        texture = material.node_tree.nodes.new("ShaderNodeTexImage")
        material.node_tree.links.new(texture.outputs["Alpha"], alpha)
    before = snapshot(material)
    setup.ensure_tree(cube)

    ops.toggle_channel_alpha()
    assert "Color Alpha" not in find.group_node(material).outputs
    assert [link.from_node for link in alpha.links] == ([texture] if has_texture else [])
    assert alpha.default_value == 0.75
    ops.toggle_channel_alpha()
    assert alpha_source(material) == "Color Alpha"
    value = find.group_node(material).inputs["Color Alpha"]
    assert value.links[0].from_node == texture if has_texture else value.default_value == 0.75
    ops.toggle_channel_alpha()
    setup.remove(material)
    assert snapshot(material) == before


def test_moving_a_channel_keeps_the_links(cube):
    material = cube.active_material
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Roughness")
    setup.add_channel(tree, "Metallic")
    before = snapshot(material)
    edit.move_channel(tree, tree.channels["Metallic"], -1)
    edit.move_channel(tree, tree.channels["Metallic"], -1)
    edit.move_channel(tree, tree.channels["Metallic"], -1)  # it is first already
    assert [socket.name for socket in find.group_node(material).outputs] == [
        "Metallic", "Color", "Color Alpha", "Roughness"]
    assert [socket.name for socket in group_output(tree).inputs] == ["Metallic", "Color", "Roughness"]
    assert snapshot(material) == before


def test_removing_the_color_channel_restores_alpha(cube):
    material = cube.active_material
    principled(material).inputs["Alpha"].default_value = 0.75
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Roughness")
    setup.remove_channel(tree.channels[0])
    assert not principled(material).inputs["Alpha"].is_linked
    assert principled(material).inputs["Alpha"].default_value == 0.75


def test_a_shader_without_alpha(cube):
    material = cube.active_material
    nodes = material.node_tree.nodes
    nodes.remove(principled(material))
    diffuse = nodes.new("ShaderNodeBsdfDiffuse")
    output = node_of(material, "ShaderNodeOutputMaterial")
    material.node_tree.links.new(diffuse.outputs[0], output.inputs["Surface"])
    setup.ensure_tree(cube)
    assert not find.group_node(material).outputs["Color Alpha"].is_linked
    material.paint_system_base_color = (0.5, 0.25, 0.0, 0.5)
    assert tuple(material.paint_system_base_color) == (0.5, 0.25, 0.0, 0.5)


def test_base_color_has_an_alpha(cube):
    material = cube.active_material
    material.paint_system_base_color = (0.5, 0.25, 0.0, 0.5)
    assert principled(material).inputs["Alpha"].default_value == 0.5
    setup.ensure_tree(cube)
    assert tuple(material.paint_system_base_color) == (0.5, 0.25, 0.0, 0.5)
    material.paint_system_base_color = (1.0, 0.0, 0.0, 0.25)
    group = find.group_node(material)
    assert tuple(group.inputs["Color"].default_value)[:3] == (1.0, 0.0, 0.0)
    assert group.inputs["Color Alpha"].default_value == 0.25


def test_removing_from_one_of_two_materials_keeps_the_layers(cube):
    tree = setup.ensure_tree(cube)
    copy = cube.active_material.copy()
    assert find.paint_system_tree(copy) == tree
    setup.remove(copy)
    assert find.paint_system_tree(cube.active_material) == tree


def test_channels_of_shared_layers(cube):
    """A channel is added to every material that shows the layers, and gives each its own value back."""
    first = cube.active_material
    tree = setup.ensure_tree(cube)
    second = first.copy()
    principled(first).inputs["Roughness"].default_value = 0.25
    principled(second).inputs["Roughness"].default_value = 0.75
    before = [snapshot(material) for material in (first, second)]

    setup.add_channel(tree, "Roughness")
    for material in (first, second):
        assert principled(material).inputs["Roughness"].links[0].from_node == find.group_node(material)
    setup.remove_channel(active_channel(tree))
    assert [snapshot(material) for material in (first, second)] == before


def test_uv_map_is_made_only_when_missing(cube):
    assert ensure_uv_map(cube) == cube.data.uv_layers.active.name
    bpy.ops.mesh.primitive_cube_add()
    other = bpy.context.object
    for obj in (cube, other):
        while obj.data.uv_layers:
            obj.data.uv_layers.remove(obj.data.uv_layers[0])
    cube.select_set(True)
    assert ensure_uv_map(other) == "UVMap"
    corners = {tuple(round(value, 3) for value in loop.uv) for loop in other.data.uv_layers.active.data}
    assert len(corners) > 4
    assert len(cube.data.uv_layers) == 0
    assert cube.select_get() and other.select_get()
    assert other.mode == 'OBJECT'


def test_single_user_copy(cube):
    original = cube.active_material
    principled(original).inputs["Base Color"].default_value = (0.1, 0.2, 0.3, 1.0)
    principled(original).inputs["Alpha"].default_value = 0.75
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Roughness")
    layer = edit.add_layer(tree, "PaintSystemImageLayerNode", "Paint", image=images.new("Paint", 4, 4))
    material = original.copy()
    texture = material.node_tree.nodes.new("ShaderNodeTexImage")
    material.node_tree.links.new(texture.outputs[0], find.group_node(material).inputs["Roughness"])
    assert set(find.materials_using(tree)) == {original, material}

    setup.make_single_user(material)
    copy = find.paint_system_tree(material)
    assert copy != tree
    assert find.materials_using(tree) == [original]
    group = find.group_node(material)
    assert group.node_tree == copy.shader_group != tree.shader_group
    assert tuple(group.inputs["Color"].default_value) == pytest.approx((0.1, 0.2, 0.3, 1.0))
    assert group.inputs["Color Alpha"].default_value == 0.75
    assert group.inputs["Roughness"].links[0].from_node == texture
    assert principled(material).inputs["Alpha"].links[0].from_socket == group.outputs["Color Alpha"]
    assert principled(material).inputs["Base Color"].links[0].from_socket == group.outputs["Color"]
    assert principled(material).inputs["Roughness"].links[0].from_socket == group.outputs["Roughness"]
    painted = next(node for node in copy.nodes if node.label == "Paint")
    assert painted.image not in {None, layer.image}
