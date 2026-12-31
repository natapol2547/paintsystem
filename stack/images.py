"""Images owned by layers and masks."""
import bpy
import numpy as np


def new(name, width, height, color=(0.0, 0.0, 0.0, 0.0), is_data=False):
    image = bpy.data.images.new(name, width, height, alpha=True, is_data=is_data)
    image.generated_color = color
    return image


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


def export(image, path):
    """Save a PNG copy. Saving the image itself would make it use the new file from then on."""
    copy = duplicate(image)
    try:
        copy.file_format = 'PNG'
        copy.save(filepath=str(path))
    finally:
        bpy.data.images.remove(copy)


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
