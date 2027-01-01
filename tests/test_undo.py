"""Undo and redo while painting. Blender before 5.3 needs help from `paint.undo` for these."""
import random

import bpy
import pytest

from paint_system.material import find, preview
from paint_system.nodes import changes
from paint_system.paint import undo
from paint_system.stack import images
from paint_system.stack.active import active_channel, active_layer
from paint_system.stack.read import is_base, rows, source_of

ops = bpy.ops.paint_system
UNDO = ('EXEC_DEFAULT', True)
SIZE = {"size": 'CUSTOM', "width": 4, "height": 4}


def tree():
    return find.paint_system_tree(bpy.context.object.active_material)


def state():
    """The mode, the layers and what is painted on them."""
    run_timers()
    bpy.context.view_layer.update()
    channel = active_channel(tree())
    return bpy.context.mode, active_layer(tree()).name, channel.is_baked(), [
        (row.layer.name, row.depth, getattr(row.layer, "opacity", None), painted(row.layer)) for row in rows(channel)]


def painted(layer):
    image = getattr(source_of(layer), "image", None)
    return tuple(round(value) for value in image.pixels[:4]) if image is not None else None


def stroke(channel="r"):
    """Change the active image the way a brush does, with an undo step that only records pixels."""
    with bpy.context.temp_override(edit_image=source_of(active_layer(tree())).image):
        bpy.ops.image.invert(*UNDO, **{f"invert_{channel}": True})


def finish_property():
    """Blender records a property after its update, except while painting in versions that skip it."""
    if undo.SKIPS_CHANGES and bpy.context.mode == 'PAINT_TEXTURE':
        assert bpy.app.timers.is_registered(undo._record_property)
    else:
        bpy.ops.ed.undo_push(message="Property")


def run_timers():
    """What Blender does between two events. Its timers and its message bus do not run in tests."""
    changes.flush_late()
    if undo.SKIPS_CHANGES:
        undo._on_node_property()
    if undo._stop_waiting():
        undo._record_property()


def set_opacity(value):
    active_layer(tree()).opacity = value
    finish_property()


def select(layer):
    tree().active_layer_index = tree().nodes.find(layer.name)
    finish_property()


@pytest.fixture
def painting(cube):
    bpy.context.preferences.edit.undo_steps = 256
    bpy.ops.ed.undo_push(message="Start")
    ops.new_image_layer(*UNDO, **SIZE)
    ops.toggle_paint_mode(*UNDO)


@pytest.mark.parametrize("edit", [
    lambda: set_opacity(0.5),
    lambda: ops.move_layer(*UNDO, direction='DOWN'),
    lambda: ops.remove_layer(*UNDO),
    lambda: ops.new_image_layer(*UNDO, **SIZE),
    lambda: ops.duplicate_layer(*UNDO),
    lambda: ops.bake_channel(*UNDO, **SIZE),
    lambda: ops.merge_layer(*UNDO, direction='DOWN'),
    lambda: ops.fill_image(*UNDO, color=(1.0, 1.0, 1.0, 1.0)),
    lambda: paste_linked(),
    lambda: ops.new_filter_layer(*UNDO),
    lambda: ops.toggle_paint_mode(*UNDO),
], ids=["opacity", "move", "remove", "new", "duplicate", "bake", "merge", "fill", "link", "filter layer",
        "leave paint mode"])
def test_undo_an_edit_after_painting(painting, edit):
    stroke("r")
    ops.new_image_layer(*UNDO, **SIZE)
    stroke("g")
    states = [state()]
    stroke("a")
    states.append(state())
    edit()
    states.append(state())
    assert states[2] != states[1]

    for expected in (states[1], states[0]):
        bpy.ops.ed.undo()
        assert state() == expected
    for expected in (states[1], states[2]):
        bpy.ops.ed.redo()
        assert state() == expected


def test_undo_strokes_on_both_sides_of_a_filter(painting):
    states = [state()]
    for change in (stroke, lambda: ops.invert_image(*UNDO, alpha=True), lambda: stroke("g"), lambda: stroke("a")):
        change()
        states.append(state())
    for expected in states[-2::-1]:
        bpy.ops.ed.undo()
        assert state() == expected
    for expected in states[1:]:
        bpy.ops.ed.redo()
        assert state() == expected


def test_open_the_file_of_an_image_that_was_filtered(painting, tmp_path):
    """The image from before the filter is only there for Undo, with strokes that are not in the file."""
    path = str(tmp_path / "picture.png")
    images.export(images.new("Picture", 4, 4), path)
    ops.open_image_layer(*UNDO, filepath=path)
    stroke("a")
    before = state()
    ops.invert_image(*UNDO, red=True)
    ops.add_channel(*UNDO, name="Roughness")
    ops.open_image_layer(*UNDO, filepath=path)
    assert painted(active_layer(tree())) == (0, 0, 0, 0)
    for _step in range(3):
        bpy.ops.ed.undo()
    assert state() == before


def paste_linked():
    ops.copy_layer()
    ops.paste_linked_layers(*UNDO)


def hide():
    active_layer(tree()).mute = True
    finish_node_property()


def rename():
    active_layer(tree()).label = "Renamed"
    finish_node_property()


def finish_node_property():
    if undo.SKIPS_CHANGES:
        undo._on_node_property()  # Blender only calls this for edits in its interface
    finish_property()


def add_image():
    bpy.ops.image.new(*UNDO, name="Unrelated", width=4, height=4)


def change_shader():
    find.surface(bpy.context.object.active_material).inputs["Roughness"].default_value = 0.9
    bpy.ops.ed.undo_push(message="Roughness")


OTHER_CHANGES = [hide, rename, add_image]
if not undo.SKIPS_CHANGES:  # there is no step for shader values while painting in those versions
    OTHER_CHANGES.append(change_shader)


@pytest.mark.parametrize("change", OTHER_CHANGES)
def test_undo_a_change_that_is_not_made_by_an_operator_of_ours(painting, change):
    """The strokes are on a second layer, because Blender keeps those on the first one."""
    stroke("r")
    ops.new_image_layer(*UNDO, **SIZE)
    states = [state()]
    for channel in "ga":
        stroke(channel)
        states.append(state())
    strokes = painted(active_layer(tree()))
    change()
    state()
    bpy.ops.ed.undo()
    assert painted(active_layer(tree())) == strokes
    assert state() == states[2]
    bpy.ops.ed.redo()
    assert painted(active_layer(tree())) == strokes
    for expected in states[::-1]:
        bpy.ops.ed.undo()
        assert state() == expected


def test_clicking_the_active_layer_is_not_a_change(painting):
    layer = active_layer(tree())
    count = tree().change_count
    tree().active_layer_index = tree().nodes.find(layer.name)
    assert tree().change_count == count

    ops.add_mask(**SIZE)
    assert tree().nodes.active != layer
    tree().active_layer_index = tree().nodes.find(layer.name)
    assert tree().nodes.active == layer


@pytest.mark.parametrize("seed", range(6))
def test_random_edits(painting, seed):
    """Every state comes back while going back and forth through random strokes and edits."""
    pick = random.Random(seed)

    def random_edit():
        layer = active_layer(tree())
        kind = pick.choice(["stroke"] * 6 + [
            "opacity", "select", "move", "remove", "duplicate", "new", "folder", "bake", "mode"])
        if kind == "stroke":
            if bpy.context.mode != 'PAINT_TEXTURE' or painted(layer) is None:
                return False
            stroke(pick.choice("rgba"))
        elif kind == "select":
            other = pick.choice(rows(active_channel(tree()))).layer
            if other == layer:
                return False
            select(other)
        elif kind == "new":
            ops.new_image_layer(*UNDO, **SIZE)
        elif kind == "folder":
            ops.new_folder(*UNDO)
        elif kind == "bake":
            ops.bake_channel(*UNDO, **SIZE)
            active_channel(tree()).use_bake = False
            finish_property()
            state()
        elif kind == "mode":
            ops.toggle_paint_mode(*UNDO)
        elif is_base(layer):
            return False
        elif kind == "opacity":
            set_opacity(pick.random())
        elif kind == "move":
            ops.move_layer(*UNDO, direction=pick.choice(['UP', 'DOWN']))
        elif kind == "remove":
            ops.remove_layer(*UNDO)
        elif kind == "duplicate":
            ops.duplicate_layer(*UNDO)
        return kind

    states = [state()]
    while len(states) < 20:
        kind = random_edit()
        if kind == "bake":
            states.append(None)  # two steps, and only the second one is compared
        if kind:
            states.append(state())

    position = len(states) - 1
    for direction in [-1] * 12 + [pick.choice([-1, 1]) for _ in range(30)]:
        if not 0 <= position + direction < len(states):
            continue
        (bpy.ops.ed.undo if direction < 0 else bpy.ops.ed.redo)()
        position += direction
        now = state()
        assert states[position] is None or now == states[position]


def test_undo_right_after_a_property(painting):
    """Ctrl+Z before the step for the property was added takes back the property, not the stroke."""
    stroke()
    before = state()
    set_opacity(0.3)
    set_opacity(0.6)
    if not undo.SKIPS_CHANGES:
        bpy.ops.ed.undo()
    bpy.ops.ed.undo()
    assert state() == before
    if not undo.SKIPS_CHANGES:
        bpy.ops.ed.redo()
    bpy.ops.ed.redo()
    assert active_layer(tree()).opacity == pytest.approx(0.6)
    assert state()[3][0][3] == before[3][0][3]


def test_undo_changes_that_are_not_in_the_layers(painting):
    """The material slot and the channel preview. Their steps have to be recorded too."""
    def seen():
        obj = bpy.context.object
        return obj.active_material_index, preview.is_on(obj.active_material)

    bpy.context.object.data.materials.append(bpy.context.object.active_material.copy())
    ops.make_single_user(*UNDO)
    ops.preview_channel(*UNDO)
    ops.select_material(*UNDO, index=1)
    ops.new_image_layer(*UNDO, **SIZE)
    assert seen() == (1, False)
    for expected in ((1, False), (0, True), (0, False)):
        bpy.ops.ed.undo()
        assert seen() == expected


def test_materials_are_built_again_when_undo_removes_an_image(cube):
    """Blender may draw them with the image that is gone otherwise, and crash."""
    bpy.ops.ed.undo_push(message="Start")
    ops.new_image_layer(*UNDO, **SIZE)
    ops.fill_image(*UNDO)
    ops.toggle_paint_mode(*UNDO)
    updated = []

    def remember(_scene, depsgraph):
        updated.extend(update.id.original for update in depsgraph.updates if update.is_updated_shading)

    bpy.app.handlers.depsgraph_update_post.append(remember)
    try:
        bpy.ops.ed.undo()
        updated.clear()
        bpy.ops.ed.undo()
        bpy.context.view_layer.update()
    finally:
        bpy.app.handlers.depsgraph_update_post.remove(remember)
    assert tree().shader_group in updated
