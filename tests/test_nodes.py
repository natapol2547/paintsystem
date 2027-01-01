import bpy
import pytest

from paint_system.nodes import LAYER_NODES, STACK_END_NODES, changes
from paint_system.nodes.channel import new_channel

ALL_NODES = [cls.bl_idname for cls in LAYER_NODES + STACK_END_NODES]


@pytest.fixture
def changed():
    trees = []
    changes.subscribe(trees.append)
    yield trees
    changes.unsubscribe(trees.append)


@pytest.mark.parametrize("idname", ALL_NODES)
def test_node_can_be_added_to_a_paint_system_tree(tree, idname):
    assert tree.nodes.new(idname).bl_idname == idname


@pytest.mark.parametrize("idname", ALL_NODES)
def test_node_cannot_be_added_to_a_shader_tree(idname):
    shader_tree = bpy.data.node_groups.new("Shader", "ShaderNodeTree")
    with pytest.raises(RuntimeError):
        shader_tree.nodes.new(idname)


@pytest.mark.parametrize("idname", [cls.bl_idname for cls in LAYER_NODES])
def test_layers_link_into_a_chain(tree, idname):
    base = tree.nodes.new("PaintSystemBaseNode")
    layer = tree.nodes.new(idname)
    new_channel(tree, "Color")
    output = tree.nodes.new("PaintSystemGroupOutputNode")
    links = [
        tree.links.new(base.outputs["Result"], layer.inputs["Below"]),
        tree.links.new(layer.outputs["Result"], output.inputs["Color"]),
    ]
    assert all(link.is_valid for link in links)


def test_changing_a_setting_reports_the_tree(tree, changed):
    layer = tree.nodes.new("PaintSystemSolidColorLayerNode")
    changed.clear()
    layer.opacity = 0.5
    assert changed == [tree]


def test_muting_a_layer_reports_the_tree(tree, changed):
    layer = tree.nodes.new("PaintSystemSolidColorLayerNode")
    changes.flush()
    changed.clear()
    layer.mute = True
    assert changed == []
    changes.flush()
    assert changed == [tree]


def test_grouped_edits_are_reported_once(tree, changed):
    with changes.grouped():
        for _ in range(3):
            tree.nodes.new("PaintSystemSolidColorLayerNode").opacity = 0.5
        assert changed == []
    assert changed == [tree]


def test_settings_survive_saving_and_reopening(tree, tmp_path):
    layer = tree.nodes.new("PaintSystemImageLayerNode")
    layer.blend_mode = 'MULTIPLY'
    layer.opacity = 0.25
    layer.image = bpy.data.images.new("Paint", 4, 4)
    path = str(tmp_path / "painting.blend")
    tree.use_fake_user = True
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)

    layer = bpy.data.node_groups["Painting"].nodes["Image"]
    assert (layer.blend_mode, layer.opacity, layer.image.name) == ('MULTIPLY', 0.25, "Paint")
