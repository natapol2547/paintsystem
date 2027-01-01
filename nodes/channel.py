"""The channels of a tree, such as the color or the roughness of a material."""
from itertools import count
from typing import NamedTuple

import bpy
from bpy.props import BoolProperty, EnumProperty, IntVectorProperty, PointerProperty, StringProperty
from bpy.types import PropertyGroup

from .changes import notify_owner


TYPES = [
    ('COLOR', "Color", "Red, green and blue"),
    ('VALUE', "Value", "One number, such as a mask"),
    ('VECTOR', "Vector", "Three numbers, such as a direction"),
]
COLOR_SPACES = [
    ('COLOR', "Color", "For what you see, such as the color of a surface"),
    ('NON_COLOR', "Non-Color", "For numbers that the shader calculates with"),
]


class Kind(NamedTuple):
    type: str
    color_space: str


# The channels that Paint System links to the shader by itself.
STANDARD = {
    "Color": Kind('COLOR', 'COLOR'),
    "Metallic": Kind('VALUE', 'NON_COLOR'),
    "Roughness": Kind('VALUE', 'NON_COLOR'),
    "Emission": Kind('COLOR', 'COLOR'),
    "Normal": Kind('COLOR', 'NON_COLOR'),  # the color of a Normal Map node
    "Height": Kind('VALUE', 'NON_COLOR'),
}


def alpha_socket(channel_name):
    """The name of the socket for a channel's alpha, next to the one for its color."""
    return f"{channel_name} Alpha"


def _on_auto_update(bake, context):
    bake.size = bake.full_size()  # before the first preview changes the size of the image
    notify_owner(bake, context)


class PaintSystemBake(PropertyGroup):
    """An image made from layers, and what tells whether it still looks like them."""
    image: PointerProperty(name="Baked Image", type=bpy.types.Image, update=notify_owner)
    uv_map: StringProperty(name="Bake UV Map", update=notify_owner)
    fingerprint: StringProperty(description="The settings of the layers when they were baked")
    painted_since: BoolProperty(description="Whether a layer was painted on after the bake")
    auto_update: BoolProperty(
        name="Auto Update", description="Make the image again when the layers change", update=_on_auto_update)
    size: IntVectorProperty(size=2, description="Of the baked image of a channel in full, because a preview is smaller")

    def full_size(self):
        """The size of the baked image of a channel, also while it shows a preview."""
        return tuple(self.size) if all(self.size) or self.image is None else tuple(self.image.size)


def _on_rename(channel, context):
    tree = channel.id_data
    name = _unused_name(channel.name.strip() or "Channel", [other for other in tree.channels if other != channel])
    if channel.name != name:
        channel.name = name  # which calls this again
        return
    tree.match_output()
    notify_owner(channel, context)


class PaintSystemChannel(PropertyGroup):
    """The settings of a channel. Its layers are plugged into the Group Output."""
    name: StringProperty(name="Name", maxlen=60, update=_on_rename)
    identifier: StringProperty(description="Stays the same when the channel gets another name")
    paints: StringProperty(description="Which of the standard channels it is. Empty for a custom one")
    type: EnumProperty(name="Type", items=TYPES)
    color_space: EnumProperty(name="Color Space", items=COLOR_SPACES)
    use_alpha: BoolProperty(
        name="Alpha Output", description="Give the shader group an output for where the channel has paint",
        update=notify_owner)
    bake: PointerProperty(type=PaintSystemBake)
    use_bake: BoolProperty(
        name="Use Baked Image", description="Show the baked image instead of the layers, which is faster",
        update=notify_owner)

    def is_baked(self):
        """Whether it shows its baked image."""
        return self.use_bake and self.bake.image is not None

    def is_live(self):
        """Whether its baked image follows the layers."""
        return self.bake.auto_update and self.bake.image is not None

    def hides_layers(self):
        """Whether changes to the layers don't show, so that there is nothing to paint on."""
        return self.is_baked() and not self.is_live()


def new_channel(tree, name, identifier="", paints="", type='COLOR', color_space='COLOR'):
    """Add a channel to the list of a tree. The list moves in memory, so references to other channels break."""
    name = _unused_name(name, tree.channels)
    taken = {channel.identifier for channel in tree.channels}
    identifier = next(option for option in _numbered(identifier or name) if option not in taken)
    channel = tree.channels.add()
    channel.identifier = identifier
    channel.paints = paints
    channel.type = type
    channel.color_space = color_space
    channel.name = name
    return channel


def _unused_name(name, channels):
    """A name for a channel whose sockets have other names than those of the given channels."""
    taken = {socket for channel in channels for socket in (channel.name, alpha_socket(channel.name))}
    return next(option for option in _numbered(name) if taken.isdisjoint({option, alpha_socket(option)}))


def _numbered(name):
    yield name
    for number in count(1):
        yield f"{name}.{number:03}"


classes = (PaintSystemBake, PaintSystemChannel)
