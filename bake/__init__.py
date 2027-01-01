"""Turns the layers of a channel into one image."""
import bpy

from ..nodes import changes
from ..stack import images
from . import outdated
from .render import render_channel, target

register = outdated.register
unregister = outdated.unregister


def bake_channel(material, channel, size, uv_map):
    """Bake a channel into an image, and show that instead of the layers."""
    faces = target([material], uv_map)
    channel.use_bake = False
    changes.flush()
    image = render_channel(material, channel, size, faces)
    with changes.grouped():
        if channel.bake.image is not None:
            images.replace(channel.bake.image, image)
        channel.bake.image = image
        channel.bake.uv_map = uv_map
        channel.bake.size = size
        channel.bake.fingerprint = outdated.fingerprint(material, channel)
        channel.bake.painted_since = False
        channel.use_bake = True


def remove_bake(channel):
    """Delete the baked image and show the layers again."""
    image = channel.bake.image
    with changes.grouped():
        channel.use_bake = False
        channel.bake.image = None
    if image is not None and image.users == 0:
        bpy.data.images.remove(image)
