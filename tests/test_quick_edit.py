import subprocess
from pathlib import Path

import bpy
import numpy as np
import pytest

from paint_system.material import find
from paint_system.paint import canvas, quick_edit
from paint_system.stack import edit, images
from paint_system.stack.read import mask_of

from layout import draw

ops = bpy.ops.paint_system
IMAGE = "PaintSystemImageLayerNode"
RED = (1.0, 0.0, 0.0, 1.0)
GREEN = (0.0, 1.0, 0.0, 1.0)
GRAY = (0.2, 0.2, 0.2, 1.0)
CLEAR = (0.0, 0.0, 0.0, 0.0)


@pytest.fixture
def opened(monkeypatch):
    """The files that were opened, in a program that only gets its name here."""
    calls = []
    monkeypatch.setattr(subprocess, "Popen", calls.append)
    bpy.context.preferences.filepaths.image_editor = "/programs/painter"
    return calls


@pytest.fixture
def layer(plane, tmp_path):
    bpy.ops.wm.save_as_mainfile(filepath=str(tmp_path / "vase.blend"))
    tree = find.paint_system_tree(bpy.context.object.active_material)
    return edit.add_layer(tree, IMAGE, "Paint", image=images.new("Paint", 64, 64, color=RED), uv_map="UVMap")


def rewrite_file(path, change):
    """What an artist does in the image editor."""
    image = bpy.data.images.load(str(path))
    pixels = images.read(image)
    change(pixels)
    image.pixels.foreach_set(pixels.ravel())
    image.save()
    bpy.data.images.remove(image)


def paint_corner(pixels):
    pixels[:16, :16] = GREEN


def test_edit_an_image(layer, opened, tmp_path):
    ops.quick_edit()
    path = tmp_path / "vase edits" / "Paint.png"
    assert Path(opened[0][-1]) == path
    rewrite_file(path, paint_corner)
    ops.load_image_edit()
    pixels = images.read(layer.image)
    assert tuple(pixels[0, 0]) == GREEN and tuple(pixels[40, 40]) == RED

    rewrite_file(path, lambda pixels: pixels.fill(1.0))  # the program is still open, and saves again
    ops.load_image_edit()
    assert images.read(layer.image).min() == 1.0


def test_files_are_never_replaced(layer, opened, tmp_path):
    ops.quick_edit()
    ops.quick_edit()
    assert [Path(call[-1]).name for call in opened] == ["Paint.png", "Paint_2.png"]
    assert sorted(path.name for path in tmp_path.rglob("*.*")) == ["Paint.png", "Paint_2.png", "vase.blend"]


def test_images_named_after_a_file(layer, opened):
    layer.image.name = "photo.1.jpg"
    ops.quick_edit()
    assert Path(opened[0][-1]).name == "photo_1.png"


def test_strokes_that_are_not_saved_go_along(layer, opened, tmp_path):
    layer.image.pixels.foreach_set(np.tile(np.float32(GREEN), 64 * 64))
    layer.image.update()
    ops.quick_edit()
    assert tuple(images.read_file(opened[0][-1])[5, 5]) == GREEN
    assert layer.image.is_dirty


def test_lock_alpha(layer, opened):
    layer.lock_alpha = True
    ops.quick_edit()
    rewrite_file(opened[0][-1], lambda pixels: pixels.__setitem__(slice(16), CLEAR))
    ops.load_image_edit()
    assert images.read(layer.image)[..., 3].min() == 1.0


def test_edit_a_mask(layer, opened):
    ops.add_mask(fill='BLACK', size='CUSTOM', width=8, height=8)
    ops.quick_edit()
    rewrite_file(opened[0][-1], lambda pixels: pixels.fill(1.0))
    ops.load_image_edit()
    assert images.read(mask_of(layer).image).min() == 1.0
    assert tuple(images.read(layer.image)[0, 0]) == RED


def test_the_file_is_gone(layer, opened):
    ops.quick_edit()
    Path(opened[0][-1]).unlink()
    with pytest.raises(RuntimeError):
        ops.load_image_edit()
    ops.end_edit(picture='IMAGE')
    assert not ops.load_image_edit.poll()


def test_no_program_is_chosen_by_itself(layer, monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "Popen", lambda command: pytest.fail("It opened a program"))
    with pytest.raises(RuntimeError, match="Choose the program"):
        ops.quick_edit()
    assert not (tmp_path / "vase edits").exists()


def test_the_file_needs_a_place(plane):
    edit.add_layer(
        find.paint_system_tree(plane.active_material), IMAGE, "Paint", image=images.new("Paint", 8, 8), uv_map="UVMap")
    assert not ops.quick_edit.poll()


@pytest.fixture
def view(layer, opened):
    """A picture from above, which stands in for the 3D View. Blender then projects from the camera."""
    bpy.ops.object.camera_add(location=(0.0, 0.0, 5.0))
    camera = bpy.context.object
    camera.data.type = 'ORTHO'
    camera.data.ortho_scale = 2.0
    bpy.context.scene.camera = camera
    bpy.context.view_layer.objects.active = next(obj for obj in bpy.data.objects if obj.type == 'MESH')
    bpy.ops.ed.undo_push(message="Start")  # without any step, Blender crashes when it adds the stroke
    bpy.ops.object.mode_set(mode='TEXTURE_PAINT')
    canvas.sync()
    picture = images.new("View", 64, 64, color=GRAY)
    picture.pack()
    quick_edit.send(picture)
    bpy.context.scene[quick_edit.VIEW] = picture
    return picture


def test_only_changes_in_the_view_go_on_the_layer(layer, view):
    rewrite_file(view[quick_edit.FILE], paint_corner)
    for _again in range(2):
        ops.load_view_edit()
        pixels = images.read(layer.image)
        assert tuple(pixels[5, 5]) == GREEN and tuple(pixels[40, 40]) == RED


def test_the_brush_does_not_matter(layer, view):
    brush = bpy.context.tool_settings.image_paint.brush
    brush.blend, brush.strength, brush.color = 'ERASE_ALPHA', 0.1, (0.0, 0.0, 1.0)
    rewrite_file(view[quick_edit.FILE], paint_corner)
    ops.load_view_edit()
    assert tuple(images.read(layer.image)[5, 5]) == GREEN


def test_lock_alpha_for_a_view(layer, view):
    assert ops.load_view_edit.poll()
    layer.lock_alpha = True
    assert not ops.load_view_edit.poll()


def test_undo(layer, view):
    path, name = view[quick_edit.FILE], layer.image.name
    rewrite_file(path, paint_corner)
    bpy.ops.ed.undo_push(message="Before")
    ops.load_view_edit()
    bpy.ops.ed.undo()
    assert tuple(images.read(bpy.data.images[name])[5, 5]) == RED
    bpy.ops.ed.redo()
    assert tuple(images.read(bpy.data.images[name])[5, 5]) == GREEN
    assert ops.load_view_edit.poll()


def test_changes_from_only_saving_again_do_not_count():
    before = np.full((2, 2, 4), 0.5, np.float32)
    after = before + np.float32([[[1 / 255], [0]], [[-2 / 255], [0.1]]])
    assert (quick_edit.changes(before, after)[..., 3] > 0).tolist() == [[False, False], [False, True]]


def test_the_view_needs_its_size(layer, view):
    images.export(images.new("Small", 8, 8), view[quick_edit.FILE])
    with pytest.raises(RuntimeError, match="64 x 64"):
        ops.load_view_edit()


def test_buttons(layer, view):
    panel = {"open_panels": {"paint_system_image", "paint_system_mask"}}
    assert {"Edit in Image Editor", "Load View"} <= set(draw(bpy.types.PAINT_SYSTEM_PT_layers, **panel))
    assert "Load Image" not in draw(bpy.types.PAINT_SYSTEM_PT_layers, **panel)
    ops.quick_edit()
    assert "Load Image" in draw(bpy.types.PAINT_SYSTEM_PT_layers, **panel)
    ops.add_mask(fill='BLACK', size='CUSTOM', width=8, height=8)
    shown = draw(bpy.types.PAINT_SYSTEM_PT_layers, **panel)
    assert shown.count("Edit in Image Editor") == 1 and "Load Image" not in shown


def test_end_edit_of_a_view(layer, view):
    path = Path(view[quick_edit.FILE])
    ops.end_edit(picture='VIEW')
    assert quick_edit.VIEW not in bpy.context.scene and "View" not in bpy.data.images
    assert path.exists() and not ops.load_view_edit.poll()
