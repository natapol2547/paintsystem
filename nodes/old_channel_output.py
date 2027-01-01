import bpy
from bpy.props import BoolProperty, PointerProperty, StringProperty
from bpy.types import Node

from .common import PaintSystemNode


class PaintSystemChannelOutputNode(PaintSystemNode, Node):
    """A channel in files from before there was one Group Output. `stack.old_files` replaces these"""
    bl_idname = "PaintSystemChannelOutputNode"
    bl_label = "Channel Output"

    channel_name: StringProperty(default="Color")
    use_alpha: BoolProperty(default=True)
    bake_image: PointerProperty(type=bpy.types.Image)
    bake_uv_map: StringProperty()
    bake_fingerprint: StringProperty()
    painted_since_bake: BoolProperty()
    use_bake: BoolProperty()


classes = (PaintSystemChannelOutputNode,)
