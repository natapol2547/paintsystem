import random

import bpy
import pytest

from paint_system.nodes import changes
from paint_system.nodes.channel import new_channel
from paint_system.stack import edit, images
from paint_system.stack.active import active_channel, active_layer, select
from paint_system.stack.read import mask_of, rows

SOLID = "PaintSystemSolidColorLayerNode"
IMAGE = "PaintSystemImageLayerNode"
FOLDER = "PaintSystemFolderNode"
MASK = "PaintSystemImageMaskNode"


@pytest.fixture
def tree(tree):
    """A tree with one channel and a Base layer."""
    base = tree.nodes.new("PaintSystemBaseNode")
    base.label = "Base"
    new_channel(tree, "Color")
    output = tree.nodes.new("PaintSystemGroupOutputNode")
    tree.links.new(base.outputs[0], output.inputs["Color"])
    changes.flush()
    return tree


def outline(tree):
    """The panel's list as text: one layer per word, contents of a folder in brackets."""
    def text(folder):
        words = []
        for row in rows(active_channel(tree)):
            if row.folder == folder:
                words.append(row.layer.label + (f"[{text(row.layer)}]" if row.layer.bl_idname == FOLDER else ""))
        return " ".join(words)
    return text(None)


def build(tree, *names):
    """Add layers from bottom to top."""
    for name in names:
        edit.add_layer(tree, FOLDER if name.startswith("F") else SOLID, name)
    return {row.layer.label: row.layer for row in rows(active_channel(tree))}


def test_new_layers_go_above_the_active_one(tree):
    layers = build(tree, "a", "b")
    select(tree, layers["a"])
    new = edit.add_layer(tree, SOLID, "c")
    assert outline(tree) == "b c a Base"
    assert active_layer(tree) == new


def test_new_layers_go_into_an_open_folder(tree):
    layers = build(tree, "a", "F", "b")
    assert outline(tree) == "F[b] a Base"
    layers["F"].expanded = False
    select(tree, layers["F"])
    edit.add_layer(tree, SOLID, "c")
    assert outline(tree) == "c F[b] a Base"


def test_remove_layer_closes_the_gap(tree):
    layers = build(tree, "a", "b", "c")
    edit.remove_layer(tree, layers["b"])
    assert outline(tree) == "c a Base"
    assert active_layer(tree) == layers["a"]
    edit.remove_layer(tree, layers["c"])
    edit.remove_layer(tree, layers["a"])
    assert outline(tree) == "Base"
    assert active_layer(tree).label == "Base"


def test_remove_folder_removes_what_is_in_it(tree):
    layers = build(tree, "a", "F", "b", "F2", "c")
    assert outline(tree) == "F[F2[c] b] a Base"
    edit.remove_layer(tree, layers["F"])
    assert outline(tree) == "a Base"
    assert len(tree.nodes) == 3


def test_move_goes_through_open_folders(tree):
    layers = build(tree, "a", "F", "b", )
    select(tree, layers["F"])
    layers["F"].expanded = False
    layer = edit.add_layer(tree, SOLID, "c")
    layers["F"].expanded = True
    seen = [outline(tree)]
    for _ in range(5):
        edit.move_layer(tree, layer, 'DOWN')
        seen.append(outline(tree))
    assert seen == [
        "c F[b] a Base", "F[c b] a Base", "F[b c] a Base", "F[b] c a Base", "F[b] a c Base", "F[b] a c Base"]
    for expected in reversed(seen[:-1]):
        assert outline(tree) == expected
        edit.move_layer(tree, layer, 'UP')
    assert outline(tree) == seen[0]


def test_move_skips_closed_folders(tree):
    layers = build(tree, "a", "F", "b")
    layers["F"].expanded = False
    edit.move_layer(tree, layers["a"], 'UP')
    assert outline(tree) == "a F[b] Base"
    edit.move_layer(tree, layers["a"], 'DOWN')
    assert outline(tree) == "F[b] a Base"


def test_base_does_not_move(tree):
    layers = build(tree, "a")
    base = rows(active_channel(tree))[-1].layer
    edit.move_layer(tree, base, 'UP')
    edit.move_layer(tree, layers["a"], 'DOWN')
    assert outline(tree) == "a Base"


def test_group_and_ungroup(tree):
    layers = build(tree, "a", "b", "c")
    folder = edit.group_layer(tree, layers["b"], "F")
    assert outline(tree) == "c F[b] a Base"
    select(tree, folder)
    edit.add_layer(tree, SOLID, "d")
    edit.ungroup(tree, folder)
    assert outline(tree) == "c d b a Base"


def test_duplicate_copies_settings_and_images(tree):
    image = images.new("Paint", 4, 4, color=(1.0, 0.0, 0.0, 1.0))
    layer = edit.add_layer(tree, IMAGE, "a", image=image, uv_map="UVMap")
    layer.opacity = 0.5
    layer.clip = True
    copy = edit.duplicate_layer(tree, layer)
    assert outline(tree) == "a Copy a Base"
    assert (copy.opacity, copy.clip, copy.uv_map) == (0.5, True, "UVMap")
    copy.image.pixels = [0.0, 1.0, 0.0, 1.0] * 16
    assert layer.image == image
    assert list(image.pixels[:4]) == [1.0, 0.0, 0.0, 1.0]


def test_duplicate_keeps_unsaved_strokes(tree):
    image = images.new("Paint", 4, 4)
    image.pixels = [0.0, 1.0, 0.0, 1.0] * 16
    copy = edit.duplicate_layer(tree, edit.add_layer(tree, IMAGE, "a", image=image))
    assert list(copy.image.pixels[:4]) == [0.0, 1.0, 0.0, 1.0]


def test_duplicate_folder_with_masks(tree):
    layers = build(tree, "F", "a", "b")
    edit.add_mask(tree, layers["a"], MASK, "m", image=images.new("Mask", 4, 4, is_data=True))
    copy = edit.duplicate_layer(tree, layers["F"])
    assert outline(tree) == "F Copy[b a] F[b a] Base"
    inner = next(row.layer for row in rows(active_channel(tree)) if row.folder == copy and row.layer.label == "a")
    assert mask_of(inner) not in {None, mask_of(layers["a"])}
    assert mask_of(inner).image != mask_of(layers["a"]).image


def test_mask_is_active_while_its_layer_stays_the_active_layer(tree):
    layer = build(tree, "a")["a"]
    mask = edit.add_mask(tree, layer, MASK, "m")
    assert tree.nodes.active == mask
    assert active_layer(tree) == layer
    edit.remove_mask(tree, layer)
    assert mask_of(layer) is None
    assert tree.nodes.active == layer
    assert len(tree.nodes) == 3


def test_a_shared_mask_stays_until_its_last_layer_is_gone(tree):
    layers = build(tree, "a", "b")
    mask = edit.add_mask(tree, layers["a"], MASK, "m")
    tree.links.new(mask.outputs[0], layers["b"].inputs["Mask"])
    edit.remove_layer(tree, layers["a"])
    assert mask_of(layers["b"]) == mask
    edit.remove_layer(tree, layers["b"])
    assert len(tree.nodes) == 2


def test_active_layer_index_drives_the_list(tree):
    layers = build(tree, "a", "b")
    tree.active_layer_index = tree.nodes.find(layers["a"].name)
    assert active_layer(tree) == layers["a"]
    assert tree.nodes[tree.active_layer_index] == layers["a"]


def test_edits_look_through_reroutes(tree):
    layers = build(tree, "a", "b")
    reroute = tree.nodes.new("NodeReroute")
    tree.links.new(layers["a"].outputs[0], reroute.inputs[0])
    tree.links.new(reroute.outputs[0], layers["b"].inputs["Below"])
    assert outline(tree) == "b a Base"
    edit.move_layer(tree, layers["b"], 'DOWN')
    assert outline(tree) == "a b Base"


def test_random_edits_never_lose_a_layer(tree):
    choose = random.Random(3)
    build(tree, "a", "F", "b", "c")
    expected = {"a", "F", "b", "c", "Base"}
    for step in range(200):
        listed = [row.layer for row in rows(active_channel(tree))]
        layer = choose.choice(listed[:-1]) if len(listed) > 1 else listed[0]
        action = choose.choice(["move", "move", "move", "add", "add", "toggle", "remove", "group"])
        select(tree, layer)
        if action == "add" or layer.label == "Base":
            name = f"{choose.choice('Fx')}{step}"
            edit.add_layer(tree, FOLDER if name[0] == "F" else SOLID, name)
            expected.add(name)
        elif action == "move":
            edit.move_layer(tree, layer, choose.choice(['UP', 'DOWN']))
        elif action == "toggle" and layer.bl_idname == FOLDER:
            layer.expanded = not layer.expanded
        elif action == "group":
            edit.group_layer(tree, layer, f"F{step}")
            expected.add(f"F{step}")
        elif action == "remove":
            before = {row.layer.label for row in rows(active_channel(tree))}
            gone = {layer.label}
            for row in rows(active_channel(tree)):
                if row.folder is not None and row.folder.label in gone:
                    gone.add(row.layer.label)
            edit.remove_layer(tree, layer)
            expected = before - gone
        listed = [row.layer.label for row in rows(active_channel(tree))]
        assert sorted(listed) == sorted(expected)
        assert listed[-1] == "Base"
