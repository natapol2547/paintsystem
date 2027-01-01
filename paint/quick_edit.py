"""Edits an image or the 3D View in the image editor that is set in Blender's preferences.

The picture goes into a new file next to the .blend, and the artist loads it back. Nothing here looks for programs
or reads other files.
"""
from pathlib import Path

import bpy
import numpy as np

from ..material import preview
from ..stack import images
from ..stack.active import active_channel

FILE = "paint_system_edit"  # on an image: the file that the image editor has
VIEW = "paint_system_view"  # on a scene: the picture of the view that the image editor has
ROUNDING = 2.5 / 255.0  # saving a file again may change a color by this much


def send(image):
    """Open a copy of an image in the image editor. Raises RuntimeError if that is not possible."""
    path = _new_path(image)
    path.parent.mkdir(exist_ok=True)
    images.export(image, path)
    bpy.ops.image.external_edit(filepath=str(path))
    image[FILE] = str(path)


def _new_path(image):
    """A file that does not exist yet, in a folder for this .blend."""
    blend = Path(bpy.data.filepath)
    folder = blend.with_name(f"{blend.stem} edits")
    name = Path(image.name)
    name = bpy.path.clean_name(name.stem if name.suffix.lower() in bpy.path.extensions_image else image.name)
    suffix = ".exr" if image.is_float else ".png"
    path = folder / f"{name}{suffix}"
    number = 2
    while path.exists():
        path = folder / f"{name}_{number}{suffix}"
        number += 1
    return path


def load(image):
    """The pixels of an image as the image editor saved them. Raises RuntimeError if the file is gone."""
    return images.read_file(image[FILE])


def send_view(context, tree, size):
    """Open a picture of the 3D View in the image editor. Raises RuntimeError if that is not possible."""
    view = _capture(context, tree, size)
    try:
        send(view)
    except RuntimeError:
        bpy.data.images.remove(view)
        raise
    forget_view(context.scene)
    context.scene[VIEW] = view


def forget_view(scene):
    view = scene.pop(VIEW, None)
    if view is not None:
        bpy.data.images.remove(view)


def _capture(context, tree, size):
    """A picture of the 3D View, `size` pixels at its longer side.

    It shows the active channel without lights, because what the artist paints next to a shadow would bring the
    shadow along.
    """
    material = context.object.active_material
    shading = context.space_data.shading
    settings = context.scene.tool_settings.image_paint
    region = next(region for region in context.area.regions if region.type == 'WINDOW')
    before = shading.type, tuple(settings.screen_grab_size), preview.is_on(material)
    known = set(bpy.data.images)
    scale = size / max(region.width, region.height)
    try:
        settings.screen_grab_size = round(region.width * scale), round(region.height * scale)
        if shading.type not in {'MATERIAL', 'RENDERED'}:
            shading.type = 'MATERIAL'
        if not preview.is_on(material):
            preview.show(material, active_channel(tree))
            preview.update_view(context.scene)
        with context.temp_override(region=region):
            bpy.ops.paint.image_from_view()
    finally:
        shading.type, settings.screen_grab_size, was_on = before
        if not was_on:
            preview.hide(material)
            preview.update_view(context.scene)
    view = next(image for image in bpy.data.images if image not in known)
    view.name = f"{context.object.name} View"
    view.pack()  # it is needed again when the edit comes back, maybe in another session
    return view


def project(view, edited):
    """Paint what changed in a picture of the view onto the active image, like one stroke."""
    picture = view.copy()
    try:
        picture.pixels.foreach_set(changes(images.read(view), edited).ravel())
        picture.update()
        bpy.ops.paint.project_image(image=picture.name)
    finally:
        bpy.data.images.remove(picture)


def changes(before, after):
    """What is different in `after`, with nothing around it."""
    result = after.copy()
    result[np.abs(after - before).max(axis=2) <= ROUNDING, 3] = 0.0
    return result
