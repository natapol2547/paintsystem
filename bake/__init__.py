"""Turns the layers of a channel into one image."""
import bpy

from ..material import find
from ..nodes import changes
from ..stack import images
from ..stack.read import is_data
from .render import render_socket


def bake_channel(material, channel, width, height, uv_map):
    """Bake a channel into its image, and show that instead of the layers."""
    channel.use_bake = False
    changes.flush()
    group = find.group_node(material)
    objects = objects_to_bake(material, uv_map)
    image = _bake_image(material, channel, width, height)
    alpha = images.new("Alpha", width, height, is_data=True)
    try:
        render_socket(objects, material, group.outputs[channel.channel_name], image, uv_map)
        render_socket(objects, material, group.outputs[f"{channel.channel_name} Alpha"], alpha, uv_map)
        images.set_alpha(image, alpha)
    finally:
        bpy.data.images.remove(alpha)
    images.store(image)
    with changes.grouped():
        channel.bake_image = image
        channel.bake_uv_map = uv_map
        channel.use_bake = True


def remove_bake(channel):
    """Delete the baked image and show the layers again."""
    image = channel.bake_image
    with changes.grouped():
        channel.use_bake = False
        channel.bake_image = None
    if image is not None and image.users == 0:
        bpy.data.images.remove(image)


def objects_to_bake(material, uv_map):
    """Every mesh in the scene that shows the material and has the UV map."""
    return [
        obj for obj in bpy.context.view_layer.objects
        if obj.type == 'MESH' and uv_map in obj.data.uv_layers
        and any(slot.material == material for slot in obj.material_slots)]


def _bake_image(material, channel, width, height):
    """The image of the last bake, so everything that uses it gets the new one too, or else an empty image."""
    image = channel.bake_image
    if image is None:
        return images.new(f"{material.name} {channel.channel_name}", width, height, is_data=is_data(channel))
    if tuple(image.size) != (width, height):
        image.scale(width, height)
    return image
