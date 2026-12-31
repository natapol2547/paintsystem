from bpy.types import Node

from .common import LAYER, LayerNode
from .sockets import PaintSystemLayerSocket


class PaintSystemLinkedLayerNode(LayerNode, Node):
    """Shows the paint or settings of another layer, with its own blend mode, opacity and mask"""
    bl_idname = "PaintSystemLinkedLayerNode"
    bl_label = "Linked Layer"

    can_be_linked = False

    def init(self, context):
        super().init(context)
        self.inputs.new(PaintSystemLayerSocket.bl_idname, LAYER)


classes = (PaintSystemLinkedLayerNode,)
