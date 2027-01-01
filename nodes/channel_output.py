import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy.types import Node

from .common import RESULT, PaintSystemNode
from .changes import notify_owner
from .sockets import PaintSystemLayerSocket


def alpha_socket(channel_name):
    """The name of the socket for a channel's alpha, next to the one for its color."""
    return f"{channel_name} Alpha"


class PaintSystemChannelOutputNode(PaintSystemNode, Node):
    """The end of a layer stack. Each one is a channel of the material"""
    bl_idname = "PaintSystemChannelOutputNode"
    bl_label = "Channel Output"

    channel_name: StringProperty(name="Channel", default="Color", update=notify_owner)
    use_alpha: BoolProperty(
        name="Alpha Output", description="Give the shader group an output for where the channel has paint", default=True,
        update=notify_owner)
    bake_image: PointerProperty(name="Baked Image", type=bpy.types.Image, update=notify_owner)
    bake_uv_map: StringProperty(name="Bake UV Map", update=notify_owner)
    bake_fingerprint: StringProperty(description="The settings of the layers when they were baked")
    painted_since_bake: BoolProperty()
    use_bake: BoolProperty(
        name="Use Baked Image", description="Show the baked image instead of the layers, which is faster",
        update=notify_owner)

    def init(self, context):
        self.inputs.new(PaintSystemLayerSocket.bl_idname, RESULT)

    def draw_buttons(self, context, layout):
        layout.prop(self, "channel_name", text="")
        if self.bake_image is not None:
            layout.prop(self, "use_bake")

    def is_baked(self):
        return self.use_bake and self.bake_image is not None

    def draw_label(self):
        return f"{self.channel_name} Output"


classes = (PaintSystemChannelOutputNode,)
