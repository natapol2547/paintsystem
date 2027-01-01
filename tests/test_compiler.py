import random
import time

import bpy
import pytest

from paint_system.compiler import compile_tree, presets
from paint_system.compiler.apply import KEY, apply
from paint_system.compiler.build import build_plan
from paint_system.nodes import changes
from paint_system.nodes.channel import new_channel
from paint_system.stack import edit
from paint_system.stack.read import group_output

RED = (1.0, 0.0, 0.0, 1.0)
GREEN = (0.0, 1.0, 0.0, 1.0)
GRAY = (0.5, 0.5, 0.5, 1.0)


def stack(tree, *layers, base=False, channel="Color"):
    """Link layers bottom to top. Each one is (node type, settings)."""
    with changes.grouped():
        nodes = [tree.nodes.new("PaintSystemBaseNode")] if base else []
        for idname, settings in layers:
            node = tree.nodes.new(idname)
            for name, value in settings.items():
                setattr(node, name, value)
            nodes.append(node)
        new_channel(tree, channel).use_alpha = True
        output = group_output(tree) or tree.nodes.new("PaintSystemGroupOutputNode")
        for below, above in zip(nodes, nodes[1:]):
            tree.links.new(below.outputs["Result"], above.inputs["Below"])
        tree.links.new(nodes[-1].outputs["Result"], output.inputs[channel])
    return nodes


def solid(color, **settings):
    return "PaintSystemSolidColorLayerNode", {"color": color, **settings}


def snapshot(group):
    return (
        [(node.name, node.bl_idname) for node in group.nodes],
        [(link.from_node.name, link.from_socket.name, link.to_node.name, link.to_socket.name)
         for link in group.links],
    )


@pytest.fixture
def render(tree, tmp_path):
    """Render one output of the tree on a plane that fills the camera."""
    bpy.ops.mesh.primitive_plane_add(size=10.0)
    plane = bpy.context.object
    bpy.ops.object.camera_add(location=(0.0, 0.0, 2.0))
    scene = bpy.context.scene
    scene.camera = bpy.context.object
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 1
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = 4
    scene.view_settings.view_transform = 'Raw'
    scene.render.image_settings.file_format = 'OPEN_EXR'
    scene.render.image_settings.color_depth = '32'

    material = bpy.data.materials.new("Material")
    material.use_nodes = True
    plane.data.materials.append(material)
    nodes = material.node_tree.nodes
    nodes.clear()
    group = nodes.new("ShaderNodeGroup")
    emission = nodes.new("ShaderNodeEmission")
    output = nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(emission.outputs[0], output.inputs["Surface"])

    def pixel(socket="Color", base=None):
        changes.flush()
        group.node_tree = tree.shader_group
        if base is not None:
            group.inputs[socket].default_value = base
        material.node_tree.links.new(group.outputs[socket], emission.inputs["Color"])
        scene.render.filepath = str(tmp_path / "pixel.exr")
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath, check_existing=False)
        image.colorspace_settings.name = 'Non-Color'
        color = tuple(image.pixels[:3])
        bpy.data.images.remove(image)
        return pytest.approx(color, abs=0.005)

    return pixel


def test_top_layer_covers_the_ones_below(tree, render):
    stack(tree, solid(RED), solid(GREEN))
    assert render() == GREEN[:3]


def test_opacity_mixes_with_the_layer_below(tree, render):
    stack(tree, solid(RED), solid(GREEN, opacity=0.25))
    assert render() == (0.75, 0.25, 0.0)


def test_blend_mode(tree, render):
    stack(tree, solid(GRAY), solid(GRAY, blend_mode='MULTIPLY'))
    assert render() == (0.25, 0.25, 0.25)


def test_a_linked_layer_shows_its_source_with_its_own_blending(tree, render):
    source, linked = stack(tree, solid(GRAY), ("PaintSystemLinkedLayerNode", {"blend_mode": 'MULTIPLY'}))
    tree.links.new(source.outputs["Layer"], linked.inputs["Layer"])
    assert render() == (0.25, 0.25, 0.25)
    source.opacity = 0.0
    assert render() == GRAY[:3]


def test_blend_mode_over_nothing_keeps_the_layer_color(tree, render):
    stack(tree, solid((0.0, 0.0, 0.0, 0.0)), solid(GRAY, blend_mode='MULTIPLY'))
    assert render() == GRAY[:3]


def test_alpha_of_two_half_transparent_layers(tree, render):
    stack(tree, solid(RED, opacity=0.5), solid(GREEN, opacity=0.5))
    assert render("Color Alpha") == (0.75, 0.75, 0.75)
    assert render("Color") == (1 / 3, 2 / 3, 0.0)


def test_muted_layer_is_hidden(tree, render):
    _bottom, top = stack(tree, solid(RED), solid(GREEN))
    top.mute = True
    assert render() == RED[:3]


def test_distance_gradient_starts_at_the_camera(tree, render):
    group = presets.gradient('DISTANCE')
    stack(tree, ("PaintSystemNodeGroupLayerNode", {"node_group": group}))
    assert render() == (0.214, 0.214, 0.214)  # the corner of the image is 2.14 m away, and the gradient ends at 10 m
    group.nodes["Value.001"].outputs[0].default_value = 4.0
    assert render() == (0.535, 0.535, 0.535)


def test_base_shows_the_group_input(tree, render):
    stack(tree, solid(GREEN, opacity=0.5), base=True)
    assert render(base=RED) == (0.5, 0.5, 0.0)


def test_image_layer(tree, render):
    image = bpy.data.images.new("Paint", 4, 4, alpha=True, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels = [0.2, 0.4, 0.6, 0.5] * 16
    image.pack()
    stack(tree, solid((0.0, 0.0, 0.0, 1.0)), ("PaintSystemImageLayerNode", {"image": image}))
    assert render() == (0.1, 0.2, 0.3)


def test_reordering_links_reorders_layers(tree, render):
    bottom, top = stack(tree, solid(RED), solid(GREEN))
    output = tree.nodes["Group Output"]
    with changes.grouped():
        tree.links.clear()
        tree.links.new(top.outputs["Result"], bottom.inputs["Below"])
        tree.links.new(bottom.outputs["Result"], output.inputs["Color"])
    assert render() == RED[:3]


def test_reroutes_are_followed(tree, render):
    layer, = stack(tree, solid(RED))
    reroute = tree.nodes.new("NodeReroute")
    tree.links.new(layer.outputs["Result"], reroute.inputs[0])
    tree.links.new(reroute.outputs[0], tree.nodes["Group Output"].inputs["Color"])
    assert render() == RED[:3]


def test_a_loop_of_layers_does_not_hang(tree):
    bottom, top = stack(tree, solid(RED), solid(GREEN))
    tree.links.new(top.outputs["Result"], bottom.inputs["Below"])
    changes.flush()


def test_changing_a_value_keeps_every_node_and_link(tree):
    _bottom, top = stack(tree, solid(RED), solid(GREEN))
    before = snapshot(tree.shader_group)
    top.opacity = 0.3
    assert snapshot(tree.shader_group) == before
    opacities = [
        node.inputs["Opacity"].default_value for node in tree.shader_group.nodes if node.type == 'GROUP']
    assert opacities == pytest.approx([1.0, 0.3])


def test_renaming_a_channel_keeps_the_material_linked(tree):
    stack(tree, solid(RED), base=True)
    material_tree = bpy.data.node_groups.new("Material", "ShaderNodeTree")
    group = material_tree.nodes.new("ShaderNodeGroup")
    group.node_tree = tree.shader_group
    shader = material_tree.nodes.new("ShaderNodeEmission")
    material_tree.links.new(group.outputs["Color"], shader.inputs["Color"])
    tree.channels["Color"].name = "Albedo"
    assert [link.from_socket.name for link in material_tree.links] == ["Albedo"]


def test_channel_without_layers_is_transparent(tree, render):
    new_channel(tree, "Color").use_alpha = True
    assert render("Color Alpha") == (0.0, 0.0, 0.0)


def test_removing_the_last_layer_leaves_the_channel_transparent(tree, render):
    layer, = stack(tree, solid(RED))
    tree.nodes.remove(layer)
    assert render("Color Alpha") == (0.0, 0.0, 0.0)


def image_stack(tree, count, bottom_first=True):
    """Alternating dark and light opaque images, added one at a time."""
    new_channel(tree, "Color").use_alpha = True
    output = tree.nodes.new("PaintSystemGroupOutputNode")
    added = []
    for index in range(count):
        image = bpy.data.images.new(f"Layer {index}", 1, 1, alpha=True, float_buffer=True)
        image.pixels = (0.25 + 0.5 * (index % 2),) * 3 + (1.0,)
        node = tree.nodes.new("PaintSystemImageLayerNode")
        node.image = image
        if bottom_first:
            if added:
                tree.links.new(added[-1].outputs["Result"], node.inputs["Below"])
            tree.links.new(node.outputs["Result"], output.inputs["Color"])
        else:
            above = added[-1].inputs["Below"] if added else output.inputs["Color"]
            tree.links.new(node.outputs["Result"], above)
        added.append(node)
        changes.flush()


@pytest.mark.parametrize("bottom_first", [True, False])
def test_cycles_renders_80_image_layers(tree, render, bottom_first):
    image_stack(tree, 80, bottom_first)
    assert render() == ((0.75,) * 3 if bottom_first else (0.25,) * 3)


def test_alpha_beyond_one_counts_as_opaque(tree, render):
    layer, = stack(tree, ("PaintSystemImageLayerNode", {}))
    layer.image = bpy.data.images.new("Bright", 1, 1, alpha=True, float_buffer=True)
    layer.image.pixels = (0.5, 0.5, 0.5, 4.0)
    assert render("Color Alpha") == (1.0, 1.0, 1.0)


def contents(group):
    """Everything the compiler controls. Nodes are in order, because Cycles depends on it."""
    nodes = {node[KEY]: node for node in group.nodes}
    values = {
        (key, index): tuple(socket.default_value) if socket.type == 'RGBA' else socket.default_value
        for key, node in nodes.items()
        for index, socket in enumerate(node.inputs)
        if hasattr(socket, "default_value") and not socket.is_linked
    }
    links = {
        (link.from_node[KEY], link.from_socket.name, link.to_node[KEY], link.to_socket.name)
        for link in group.links
    }
    sockets = [(item.name, item.in_out, item.socket_type) for item in group.interface.items_tree]
    return [(key, node.bl_idname) for key, node in nodes.items()], values, links, sockets


@pytest.mark.parametrize("seed", range(5))
def test_random_edits_match_a_fresh_build(tree, seed):
    rng = random.Random(seed)

    def pick(kind):
        nodes = [node for node in tree.nodes if kind in node.bl_idname]
        return rng.choice(nodes) if nodes else None

    def add():
        tree.nodes.new(rng.choice([
            "PaintSystemBaseNode", "PaintSystemSolidColorLayerNode", "PaintSystemSolidColorLayerNode",
            "PaintSystemImageLayerNode", "PaintSystemGroupOutputNode"]))

    def link():
        source, target = rng.choice(tree.nodes), rng.choice(tree.nodes)
        if source != target and source.outputs and target.inputs:
            tree.links.new(source.outputs[0], rng.choice(target.inputs))

    def remove():
        if rng.random() < 0.3:
            tree.nodes.remove(rng.choice(tree.nodes))

    def change():
        if layer := pick("Layer"):
            layer.mute = rng.random() < 0.3
            layer.opacity = rng.random()
            layer.blend_mode = rng.choice(['MIX', 'MULTIPLY', 'SCREEN'])

    def add_channel():
        new_channel(tree, "Color").use_alpha = rng.random() < 0.5

    def change_channel():
        if tree.channels:
            channel = rng.choice(tree.channels)
            edit.move_channel(tree, channel, rng.choice([-1, 1]))
            rng.choice(tree.channels).name = f"Channel {rng.random()}"

    def remove_channel():
        if rng.random() < 0.3 and tree.channels:
            edit.remove_channel(tree, rng.choice(tree.channels))

    add()
    for _ in range(60):
        if not tree.nodes:
            add()
        rng.choice([add, link, link, link, remove, change, change, add_channel, change_channel, remove_channel])()
        changes.flush()
        fresh = bpy.data.node_groups.new("Fresh", "ShaderNodeTree")
        apply(build_plan(tree), fresh)
        assert contents(tree.shader_group) == contents(fresh)
        bpy.data.node_groups.remove(fresh)


def test_two_channels(tree, render):
    stack(tree, solid(RED))
    stack(tree, solid(GREEN), channel="Emission")
    assert [item.name for item in tree.shader_group.interface.items_tree if item.in_out == 'OUTPUT'] == [
        "Color", "Color Alpha", "Emission", "Emission Alpha"]
    assert render("Color") == RED[:3]
    assert render("Emission") == GREEN[:3]


def test_removing_the_first_channel_keeps_the_second(tree, render):
    stack(tree, solid(RED))
    stack(tree, solid(GREEN), channel="Emission")
    edit.remove_channel(tree, tree.channels["Color"])
    assert render("Emission") == GREEN[:3]


def test_duplicated_tree_gets_its_own_group(tree):
    stack(tree, solid(RED))
    copy = tree.copy()
    compile_tree(copy)
    assert copy.shader_group != tree.shader_group
    group = tree.shader_group
    compile_tree(tree)
    assert tree.shader_group == group


def test_renamed_tree_keeps_its_group(tree):
    stack(tree, solid(RED))
    group = tree.shader_group
    tree.name = "Renamed"
    compile_tree(tree)
    assert tree.shader_group == group


def test_undo_restores_the_shader_group(tree):
    stack(tree, solid(RED), solid(GREEN))
    tree.use_fake_user = True
    before = snapshot(tree.shader_group)
    bpy.ops.ed.undo_push(message="Before")
    tree.nodes["Solid Color.001"].mute = True
    changes.flush()
    bpy.ops.ed.undo_push(message="Mute")
    assert snapshot(bpy.data.node_groups["Painting"].shader_group) != before
    bpy.ops.ed.undo()
    assert snapshot(bpy.data.node_groups["Painting"].shader_group) == before


def test_a_damaged_group_is_repaired_on_load(tree, tmp_path):
    stack(tree, solid(RED), solid(GREEN))
    tree.use_fake_user = True
    before = snapshot(tree.shader_group)
    tree.shader_group.nodes.remove(tree.shader_group.nodes[-1])
    path = str(tmp_path / "painting.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    links = snapshot(bpy.data.node_groups["Painting"].shader_group)[1]
    assert len(links) == len(before[1])


def test_dragging_a_slider_on_100_layers_is_quick(tree):
    nodes = stack(tree, *[solid(RED, blend_mode='MULTIPLY')] * 100)
    start = time.perf_counter()
    for step in range(10):
        nodes[50].opacity = step / 10
    milliseconds = (time.perf_counter() - start) * 100
    print(f"\n{bpy.app.version_string}: {milliseconds:.1f} ms per change")
    assert milliseconds < 100


def test_tree_is_saved_while_only_its_shader_group_is_used(tree, tmp_path):
    stack(tree, solid(RED))
    material = bpy.data.materials.new("Material")
    material.use_fake_user = True
    material.use_nodes = True
    material.node_tree.nodes.new("ShaderNodeGroup").node_tree = tree.shader_group
    path = str(tmp_path / "painting.blend")
    for _ in range(2):
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
    assert "PaintSystemSolidColorLayerNode" in [
        node.bl_idname for node in bpy.data.node_groups["Painting"].nodes]


def test_unused_tree_can_be_purged(tree):
    stack(tree, solid(RED))
    bpy.ops.outliner.orphans_purge(do_local_ids=True, do_linked_ids=True, do_recursive=True)
    assert not bpy.data.node_groups


def test_appending_a_material_brings_its_tree(tree, tmp_path):
    stack(tree, solid(RED))
    material = bpy.data.materials.new("Material")
    material.use_fake_user = True
    material.use_nodes = True
    material.node_tree.nodes.new("ShaderNodeGroup").node_tree = tree.shader_group
    path = str(tmp_path / "painting.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with bpy.data.libraries.load(path) as (_, loaded):
        loaded.materials = ["Material"]
    tree = bpy.data.node_groups["Painting"]
    group, = [node.node_tree for node in loaded.materials[0].node_tree.nodes if node.type == 'GROUP']
    assert tree.shader_group == group


def folder(tree, contents, *below, **settings):
    """A folder holding `contents` above the `below` layers, both bottom to top."""
    nodes = stack(tree, *below, ("PaintSystemFolderNode", settings))
    with changes.grouped():
        slot = nodes[-1].inputs["Contents"]
        for idname, values in reversed(contents):
            layer = tree.nodes.new(idname)
            for name, value in values.items():
                setattr(layer, name, value)
            tree.links.new(layer.outputs["Result"], slot)
            slot = layer.inputs["Below"]
    return nodes[-1]


def mask(tree, layer, value, **settings):
    image = bpy.data.images.new("Mask", 4, 4, is_data=True)
    image.generated_color = (value, value, value, 1.0)
    with changes.grouped():
        node = tree.nodes.new("PaintSystemImageMaskNode")
        node.image = image
        for name, setting in settings.items():
            setattr(node, name, setting)
        tree.links.new(node.outputs["Mask"], layer.inputs["Mask"])
    return node


def test_clipped_layer_shows_only_on_the_layer_below(tree, render):
    stack(tree, solid(RED), solid(GRAY, opacity=1.0), solid(GREEN, clip=True))
    assert render() == GREEN[:3]
    tree.nodes["Solid Color.001"].opacity = 0.25
    assert render() == (0.75, 0.25, 0.0)


def test_clipped_layer_keeps_the_alpha_of_the_layer_below(tree, render):
    stack(tree, solid((1.0, 0.0, 0.0, 0.5)), solid(GREEN, clip=True, opacity=0.5))
    assert render("Color Alpha") == (0.5, 0.5, 0.5)
    assert render("Color") == (0.5, 0.5, 0.0)


def test_hiding_a_layer_hides_the_ones_clipped_to_it(tree, render):
    nodes = stack(tree, solid(RED), solid(GRAY), solid(GREEN, clip=True))
    nodes[1].mute = True
    assert render() == RED[:3]


def test_clip_at_the_bottom_of_a_stack_does_nothing(tree, render):
    stack(tree, solid(GREEN, clip=True))
    assert render() == GREEN[:3]


def test_pass_through_folder_blends_with_the_layers_below(tree, render):
    folder(tree, [solid(GRAY, blend_mode='MULTIPLY')], solid(GRAY))
    assert render() == (0.25, 0.25, 0.25)


def test_normal_folder_blends_as_one_layer(tree, render):
    folder(tree, [solid(GRAY, blend_mode='MULTIPLY')], solid(RED), blend_mode='MIX')
    assert render() == GRAY[:3]


@pytest.mark.parametrize("mode", ['PASS_THROUGH', 'MIX'])
def test_folder_opacity_and_mask(tree, render, mode):
    node = folder(tree, [solid(RED), solid(GREEN)], solid(RED), blend_mode=mode, opacity=0.5)
    assert render() == (0.5, 0.5, 0.0)
    mask(tree, node, 0.5)
    assert render() == (0.75, 0.25, 0.0)


def test_empty_folder_shows_nothing(tree, render):
    folder(tree, [], solid(RED), blend_mode='MIX')
    assert render() == RED[:3]


def test_layer_clipped_to_a_folder(tree, render):
    node = folder(tree, [solid((1.0, 0.0, 0.0, 0.5))], solid(GRAY))
    output = tree.nodes["Group Output"]
    with changes.grouped():
        layer = tree.nodes.new("PaintSystemSolidColorLayerNode")
        layer.color = GREEN
        layer.clip = True
        tree.links.new(node.outputs["Result"], layer.inputs["Below"])
        tree.links.new(layer.outputs["Result"], output.inputs["Color"])
    assert render() == (0.25, 0.75, 0.25)


@pytest.mark.parametrize("settings, expected", [
    ({}, (0.75, 0.25, 0.0)),
    ({"invert": True}, (0.25, 0.75, 0.0)),
])
def test_mask(tree, render, settings, expected):
    _bottom, top = stack(tree, solid(RED), solid(GREEN))
    mask(tree, top, 0.25, **settings)
    assert render() == expected


def test_muted_mask_is_ignored(tree, render):
    _bottom, top = stack(tree, solid(RED), solid(GREEN))
    mask(tree, top, 0.0).mute = True
    assert render() == GREEN[:3]


def test_one_mask_on_two_layers(tree, render):
    bottom, top = stack(tree, solid(RED), solid(GREEN))
    shared = mask(tree, top, 0.5)
    tree.links.new(shared.outputs["Mask"], bottom.inputs["Mask"])
    assert render("Color Alpha") == (0.75, 0.75, 0.75)


def adjustment(kind, **settings):
    return "PaintSystemAdjustmentLayerNode", {"adjustment": kind, **settings}


@pytest.mark.parametrize("layer, expected", [
    (adjustment('INVERT'), (0.0, 1.0, 1.0)),
    (adjustment('HUE_SATURATION', hue=0.5 + 1 / 3), (0.0, 1.0, 0.0)),
    (adjustment('HUE_SATURATION', value=0.5), (0.5, 0.0, 0.0)),
    (adjustment('BRIGHTNESS_CONTRAST', brightness=0.25), (1.25, 0.25, 0.25)),
    (adjustment('INVERT', opacity=0.5), (0.5, 0.5, 0.5)),
])
def test_adjustment(tree, render, layer, expected):
    stack(tree, solid(RED), layer)
    assert render() == expected


def test_gamma(tree, render):
    stack(tree, solid(GRAY), adjustment('GAMMA', gamma=2.0))
    assert render() == (0.25, 0.25, 0.25)


def test_adjustment_keeps_the_alpha_below(tree, render):
    stack(tree, solid(RED, opacity=0.5), adjustment('INVERT'))
    assert render("Color Alpha") == (0.5, 0.5, 0.5)


def test_clipped_adjustment_changes_only_the_layer_below(tree, render):
    stack(tree, solid(RED), solid(GREEN, opacity=0.5), adjustment('INVERT', clip=True))
    assert render() == (1.0, 0.0, 0.5)


def test_masked_adjustment(tree, render):
    _bottom, top = stack(tree, solid(RED), adjustment('INVERT'))
    mask(tree, top, 0.25)
    assert render() == (0.75, 0.25, 0.25)


def test_adjustment_with_nothing_below(tree, render):
    stack(tree, adjustment('INVERT'))
    assert render("Color Alpha") == (0.0, 0.0, 0.0)


def test_adjustment_in_folders(tree, render):
    node = folder(tree, [adjustment('INVERT')], solid(RED))
    assert render() == (0.0, 1.0, 1.0)
    node.blend_mode = 'MIX'
    assert render() == RED[:3]
