"""Images owned by layers and masks."""
import bpy


def new(name, width, height, color=(0.0, 0.0, 0.0, 0.0), is_data=False):
    image = bpy.data.images.new(name, width, height, alpha=True, is_data=is_data)
    image.generated_color = color
    return image


def duplicate(image):
    # Blender copies the stored file, not unsaved strokes, so store those first.
    if image.is_dirty:
        store(image)
    return image.copy()


def store(image):
    """Keep painted pixels: in the image's own file if it has one, otherwise in the .blend."""
    if image.packed_file is None and image.source == 'FILE' and image.filepath:
        image.save()
    else:
        image.pack()
