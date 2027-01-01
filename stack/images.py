"""Images owned by layers and masks."""
import bpy
import numpy as np


def new(name, width, height, color=(0.0, 0.0, 0.0, 0.0), is_data=False):
    image = bpy.data.images.new(name, width, height, alpha=True, is_data=is_data)
    image.generated_color = color
    return image


def open_file(path):
    """The image of a file, which may be in use already. One that nothing uses is only kept for Undo."""
    known = set(bpy.data.images)
    image = bpy.data.images.load(path, check_existing=True)
    return bpy.data.images.load(path) if image in known and image.users == 0 else image


def duplicate(image):
    # Blender copies the stored file, not unsaved strokes, so store those first.
    if image.is_dirty:
        store(image)
    return image.copy()


def replace(old, new):
    """Use `new` everywhere `old` was used. Undo can bring `old` back, but not pixels that were written over."""
    name = old.name
    old.user_remap(new)
    bpy.data.images.remove(old)
    new.name = name


def read(image):
    """The pixels as rows of RGBA, with colors that are not multiplied by alpha."""
    width, height = image.size
    pixels = np.empty((height, width, 4), dtype=np.float32)
    image.pixels.foreach_get(pixels.ravel())
    if image.is_float:  # Blender keeps these multiplied
        np.divide(pixels[..., :3], pixels[..., 3:], out=pixels[..., :3], where=pixels[..., 3:] > 0.0)
    return pixels


def rewrite(image, pixels, size=None):
    """Put a changed copy of an image everywhere the image is used, scaled to `size` if given.

    Undo does not bring back pixels that were written over, or an image that was removed before its strokes were
    saved. So the old image stays, without users, until the file is closed. Redo needs the new one to be packed.
    They keep different names, because Blender 5.1 and 5.2 undo strokes by the name of the image.
    """
    changed = image.copy()
    height, width = pixels.shape[:2]
    if tuple(changed.size) != (width, height):
        changed.scale(width, height)
    if image.is_float:
        pixels = pixels.copy()
        pixels[..., :3] *= pixels[..., 3:]
    changed.pixels.foreach_set(pixels.ravel())
    if size is not None:
        changed.scale(*size)
    changed.pack()
    if changed.preview is not None:
        changed.preview.reload()  # the copy has the old thumbnail
    image.user_remap(changed)
    return changed


def export(image, path):
    """Save a copy, as OpenEXR if the image has float colors, and as PNG otherwise.

    Saving the image itself would make it use the new file from then on, and a copy of it would keep its file format.
    """
    copy = bpy.data.images.new(
        image.name, *image.size, alpha=True, float_buffer=image.is_float,
        is_data=image.is_float or image.colorspace_settings.is_data)  # float colors are linear, as in an OpenEXR file
    try:
        pixels = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(pixels)
        copy.pixels.foreach_set(pixels)
        copy.file_format = 'OPEN_EXR' if image.is_float else 'PNG'
        copy.save(filepath=str(path))
    finally:
        bpy.data.images.remove(copy)


def read_file(path):
    """The pixels of a file that `export` wrote. Raises RuntimeError without the file."""
    image = bpy.data.images.load(path)
    try:
        image.colorspace_settings.is_data = True  # the numbers as they are in the file
        return read(image)
    finally:
        bpy.data.images.remove(image)


def set_alpha(image, alpha):
    """Use the red channel of another image of the same size as alpha."""
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    alpha_pixels = np.empty_like(pixels)
    alpha.pixels.foreach_get(alpha_pixels)
    pixels[3::4] = alpha_pixels[0::4]
    image.pixels.foreach_set(pixels)
    image.update()


def store(image):
    """Keep painted pixels: in the image's own file if it has one, otherwise in the .blend."""
    if image.packed_file is None and image.source == 'FILE' and image.filepath:
        image.save()
    else:
        image.pack()
