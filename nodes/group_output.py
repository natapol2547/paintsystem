from bpy.types import Node

from .common import PaintSystemNode
from .sockets import PaintSystemLayerSocket
from .tree import OUTPUT_IDNAME


class PaintSystemGroupOutputNode(PaintSystemNode, Node):
    """The end of every layer stack, with an input for each channel"""
    bl_idname = OUTPUT_IDNAME
    bl_label = "Group Output"

    def init(self, context):
        self.match_channels()

    def draw_buttons(self, context, layout):
        for channel in self.id_data.channels:
            if channel.bake.image is not None:
                layout.prop(channel, "use_bake", text=f"{channel.name} Baked")

    def match_channels(self):
        """Have one input for each channel, in their order. Inputs are found by identifier, so links stay."""
        channels = self.id_data.channels
        identifiers = [channel.identifier for channel in channels]
        for socket in list(self.inputs):
            if socket.identifier not in identifiers:
                self.inputs.remove(socket)
        for index, channel in enumerate(channels):
            found = [socket.identifier for socket in self.inputs]
            if channel.identifier not in found:
                self.inputs.new(PaintSystemLayerSocket.bl_idname, channel.name, identifier=channel.identifier)
                found.append(channel.identifier)
            self.inputs.move(found.index(channel.identifier), index)
            self.inputs[index].name = channel.name


classes = (PaintSystemGroupOutputNode,)
