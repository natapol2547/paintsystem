"""The channels of a tree, each painting one input of the material."""
import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup

from .changes import notify_owner


def alpha_socket(channel_name):
    """The name of the socket for a channel's alpha, next to the one for its color."""
    return f"{channel_name} Alpha"


class PaintSystemBake(PropertyGroup):
    """An image made from layers, and what tells whether it still looks like them."""
    image: PointerProperty(name="Baked Image", type=bpy.types.Image, update=notify_owner)
    uv_map: StringProperty(name="Bake UV Map", update=notify_owner)
    fingerprint: StringProperty(description="The settings of the layers when they were baked")
    painted_since: BoolProperty(description="Whether a layer was painted on after the bake")
    auto_update: BoolProperty(
        name="Auto Refresh", description="Make the image again when the layers change", update=notify_owner)


def _on_rename(channel, context):
    channel.id_data.match_output()
    notify_owner(channel, context)


class PaintSystemChannel(PropertyGroup):
    """The settings of a channel. Its layers are plugged into the Group Output."""
    name: StringProperty(name="Name", maxlen=60, update=_on_rename)
    identifier: StringProperty(description="Stays the same when the channel gets another name")
    use_alpha: BoolProperty(
        name="Alpha Output", description="Give the shader group an output for where the channel has paint",
        update=notify_owner)
    bake: PointerProperty(type=PaintSystemBake)
    use_bake: BoolProperty(
        name="Use Baked Image", description="Show the baked image instead of the layers, which is faster",
        update=notify_owner)

    def is_baked(self):
        return self.use_bake and self.bake.image is not None


def new_channel(tree, name, identifier=""):
    """Add a channel to the list of a tree. The list moves in memory, so references to other channels break."""
    name = _unused(name, {channel.name for channel in tree.channels})
    identifier = _unused(identifier or name, {channel.identifier for channel in tree.channels})
    channel = tree.channels.add()
    channel.identifier = identifier
    channel.name = name
    return channel


def _unused(name, taken):
    number = 1
    unused = name
    while unused in taken:
        unused = f"{name}.{number:03}"
        number += 1
    return unused


classes = (PaintSystemBake, PaintSystemChannel)
