from bpy.props import BoolProperty, EnumProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode, blend_modes
from .sockets import PaintSystemLayerSocket

CONTENTS = "Contents"
PASS_THROUGH = 'PASS_THROUGH'


class PaintSystemFolderNode(LayerNode, Node):
    """Layers that are shown, blended and masked together"""
    bl_idname = "PaintSystemFolderNode"
    bl_label = "Folder"

    can_be_linked = False

    blend_mode: EnumProperty(
        name="Blend Mode", default=PASS_THROUGH, update=notify_owner,
        items=[
            (PASS_THROUGH, "Pass Through", "Layers in the folder blend with everything below the folder", 100),
            *blend_modes(),
        ])
    expanded: BoolProperty(name="Expanded", description="Show the layers in this folder", default=True)

    def init(self, context):
        super().init(context)
        self.inputs.new(PaintSystemLayerSocket.bl_idname, CONTENTS)


classes = (PaintSystemFolderNode,)
