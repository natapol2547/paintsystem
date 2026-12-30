from bpy.types import Node

from .common import RESULT, PaintSystemNode
from .sockets import PaintSystemLayerSocket


class PaintSystemBaseNode(PaintSystemNode, Node):
    """What the material already had before painting. Always the bottom of a stack"""
    bl_idname = "PaintSystemBaseNode"
    bl_label = "Base"

    def init(self, context):
        self.outputs.new(PaintSystemLayerSocket.bl_idname, RESULT)


classes = (PaintSystemBaseNode,)
