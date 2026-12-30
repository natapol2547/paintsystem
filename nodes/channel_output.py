from bpy.props import StringProperty
from bpy.types import Node

from .common import RESULT, PaintSystemNode
from .changes import notify_owner
from .sockets import PaintSystemLayerSocket


class PaintSystemChannelOutputNode(PaintSystemNode, Node):
    """The end of a layer stack. Each one is a channel of the material"""
    bl_idname = "PaintSystemChannelOutputNode"
    bl_label = "Channel Output"

    channel_name: StringProperty(name="Channel", default="Color", update=notify_owner)

    def init(self, context):
        self.inputs.new(PaintSystemLayerSocket.bl_idname, RESULT)

    def draw_buttons(self, context, layout):
        layout.prop(self, "channel_name", text="")

    def draw_label(self):
        return f"{self.channel_name} Output"


classes = (PaintSystemChannelOutputNode,)
