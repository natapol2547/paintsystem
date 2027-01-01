import bpy
import pytest

from paint_system.bake.outdated import is_outdated
from paint_system.material import find
from paint_system.nodes import changes
from paint_system.nodes.channel import STANDARD
from paint_system.stack.active import active_channel
from paint_system.stack.read import group_output, is_data, rows, top_slot

ops = bpy.ops.paint_system


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def links():
    return sorted(
        (link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.name)
        for link in bpy.context.object.active_material.node_tree.links)


def reopen_as_old(path):
    """Save the file with a Channel Output node for each channel, as builds 1 to 7 did, and open it."""
    painting = tree()
    with changes.grouped():
        for channel in painting.channels:
            node = painting.nodes.new("PaintSystemChannelOutputNode")
            node.name = channel.identifier
            node.channel_name = channel.name
            node.use_alpha = channel.use_alpha
            node.use_bake = channel.use_bake
            node.bake_image = channel.bake.image
            node.bake_uv_map = channel.bake.uv_map
            node.bake_fingerprint = channel.bake.fingerprint
            slot = node.inputs.new("PaintSystemLayerSocket", "Result")
            painting.links.new(top_slot(channel).links[0].from_socket, slot)
        painting.nodes.remove(group_output(painting))
        painting.channels.clear()
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
    bpy.ops.wm.open_mainfile(filepath=str(path))


@pytest.fixture
def painted(cube, monkeypatch):
    monkeypatch.setitem(STANDARD, "Roughness", STANDARD["Roughness"]._replace(type='COLOR'))  # as it was then
    ops.new_solid_color_layer()
    ops.add_channel(name="Roughness")
    ops.new_solid_color_layer()
    ops.new_solid_color_layer()
    ops.bake_channel(size='CUSTOM', width=8, height=8)


def test_channels_move_to_the_list(painted, tmp_path):
    before = links()
    reopen_as_old(tmp_path / "old.blend")
    assert [(channel.name, channel.use_alpha, len(rows(channel))) for channel in tree().channels] == [
        ("Color", True, 2), ("Roughness", False, 3)]
    assert links() == before
    assert active_channel(tree()).name == "Roughness"
    assert [node.bl_label for node in tree().nodes].count("Group Output") == 1
    assert not any(node.bl_label == "Channel Output" for node in tree().nodes)


def test_channels_know_what_they_paint(painted, tmp_path):
    before = links()
    for channel in tree().channels:  # as in build 8
        for name in ("paints", "type", "color_space"):
            channel.property_unset(name)
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "old.blend"))
    bpy.ops.wm.open_mainfile(filepath=str(tmp_path / "old.blend"))
    assert links() == before
    for reopen in (lambda: None, lambda: reopen_as_old(tmp_path / "older.blend")):
        reopen()
        assert [(channel.paints, is_data(channel)) for channel in tree().channels] == [
            ("Color", False), ("Roughness", True)]


def test_bakes_stay(painted, tmp_path):
    reopen_as_old(tmp_path / "old.blend")
    channel = tree().channels["Roughness"]
    assert channel.is_baked()
    assert channel.bake.image.name == "Paint Me Roughness"
    assert not is_outdated(bpy.context.object.active_material, channel)
    channel.use_bake = False
    rows(channel)[0].layer.opacity = 0.5
    assert is_outdated(bpy.context.object.active_material, channel)


def test_channels_with_the_same_name_get_another_one(painted, tmp_path):
    tree().channels["Roughness"].name = "Color"
    reopen_as_old(tmp_path / "old.blend")
    assert [channel.name for channel in tree().channels] == ["Color", "Color.001"]


def test_appended_material(painted, tmp_path):
    path = tmp_path / "old.blend"
    reopen_as_old(path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.mesh.primitive_cube_add()
    bpy.ops.wm.append(directory=f"{path}/Material/", filename="Paint Me")
    bpy.context.object.active_material = bpy.data.materials["Paint Me"]
    bpy.context.view_layer.update()
    assert [channel.name for channel in tree().channels] == ["Color", "Roughness"]
