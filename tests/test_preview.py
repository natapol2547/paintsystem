import bpy
import pytest
from test_material import principled, snapshot

from paint_system.material import find, preview, setup

ops = bpy.ops.paint_system


def select(tree, position):
    """Click a channel in the list."""
    tree.active_channel_index = position


@pytest.fixture
def painted(cube):
    """A cube with a Color and a Roughness channel. Color is the active one."""
    tree = setup.ensure_tree(cube)
    setup.add_channel(tree, "Roughness")
    select(tree, 0)
    bpy.context.scene.view_settings.view_transform = 'AgX'
    return cube


def shown(material):
    """The name of the channel that the output shows, or None if it shows the shader."""
    output = find.active_output(material.node_tree)
    mix = output.inputs["Surface"].links[0].from_node
    if mix.bl_idname != "ShaderNodeMixShader":
        return None
    assert mix.inputs["Fac"].default_value == 1.0
    gamma = mix.inputs[2].links[0].from_node.inputs["Color"].links[0].from_node
    link = gamma.inputs["Color"].links[0]
    if link.from_node.bl_idname == "ShaderNodeMath":
        link = link.from_node.inputs[0].links[0]
    assert link.from_node == find.group_node(material)
    return link.from_socket.name


def test_preview_and_back(painted):
    material = painted.active_material
    before = snapshot(material)
    view = bpy.context.scene.view_settings
    ops.preview_channel()
    assert shown(material) == "Color"
    assert view.view_transform == 'Standard'
    assert find.surface(material) == principled(material)
    ops.preview_channel()
    assert snapshot(material) == before
    assert view.view_transform == 'AgX'


def test_it_follows_the_active_channel(painted):
    material = painted.active_material
    tree = find.paint_system_tree(material)
    before = snapshot(material)
    ops.preview_channel()
    select(tree, 1)
    assert shown(material) == "Roughness"
    ops.add_channel(name="Height")
    assert shown(material) == "Height"
    ops.remove_channel()
    assert shown(material) == "Color"
    ops.preview_channel()
    assert snapshot(material) == before


def test_removing_paint_system_ends_the_preview(cube):
    material = cube.active_material
    before = snapshot(material)
    setup.ensure_tree(cube)
    bpy.context.scene.view_settings.view_transform = 'AgX'
    ops.preview_channel()
    ops.remove()
    assert snapshot(material) == before
    assert bpy.context.scene.view_settings.view_transform == 'AgX'


def test_a_view_transform_chosen_during_the_preview_stays(painted):
    ops.preview_channel()
    bpy.context.scene.view_settings.view_transform = 'Raw'
    ops.preview_channel()
    assert bpy.context.scene.view_settings.view_transform == 'Raw'


def test_the_view_transform_returns_after_the_last_preview(painted):
    first = painted.active_material
    second = first.copy()
    ops.preview_channel()
    painted.active_material = second
    ops.preview_channel()
    assert shown(first) == shown(second) == "Color"
    ops.preview_channel()
    assert bpy.context.scene.view_settings.view_transform == 'Standard'
    painted.active_material = first
    ops.preview_channel()
    assert bpy.context.scene.view_settings.view_transform == 'AgX'


def test_deleted_preview_nodes(painted):
    """Someone can delete these nodes by hand in the Shader Editor."""
    material = painted.active_material
    ops.preview_channel()
    for node in list(material.node_tree.nodes):
        if node.bl_idname == "ShaderNodeMixShader":
            material.node_tree.nodes.remove(node)
    ops.preview_channel()
    assert not preview.is_on(material)
