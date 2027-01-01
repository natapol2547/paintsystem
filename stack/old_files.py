"""Opens trees from before all channels shared one Group Output, when each had a Channel Output node of its own."""
import bpy
from bpy.app.handlers import persistent

from ..nodes import changes
from ..nodes.channel import new_channel
from ..nodes.common import RESULT
from ..nodes.old_channel_output import PaintSystemChannelOutputNode
from ..nodes.tree import OUTPUT_IDNAME, is_paint_system_tree


def convert(tree):
    """Move the channels of old nodes to the list.

    Their identifiers are the names of those nodes, so the links in the materials and the baked images stay.
    """
    if tree.channels or tree.library is not None:
        return
    old = [node for node in tree.nodes if node.bl_idname == PaintSystemChannelOutputNode.bl_idname]
    if not old:
        return
    with changes.caused_by('LATE'), changes.grouped():
        output = tree.nodes.new(OUTPUT_IDNAME)
        output.location = max(node.location.x for node in old), old[0].location.y
        for node in old:
            channel = new_channel(tree, node.channel_name, identifier=node.name)
            channel.use_alpha = node.use_alpha
            channel.use_bake = node.use_bake
            channel.bake.image = node.bake_image
            channel.bake.uv_map = node.bake_uv_map
            channel.bake.fingerprint = node.bake_fingerprint
            channel.bake.painted_since = node.painted_since_bake
        for node, slot in zip(old, output.inputs):
            for link in node.inputs[RESULT].links:
                tree.links.new(link.from_socket, slot)
        for node in old:
            tree.nodes.remove(node)


@persistent
def _convert_all(*_args):
    for tree in filter(is_paint_system_tree, bpy.data.node_groups):
        convert(tree)


_handlers = (
    bpy.app.handlers.load_post,
    bpy.app.handlers.undo_post,
    bpy.app.handlers.redo_post,
    bpy.app.handlers.depsgraph_update_post,  # a material was appended
)


def register():
    changes.subscribe(convert)
    for handlers in _handlers:
        handlers.append(_convert_all)


def unregister():
    for handlers in _handlers:
        handlers.remove(_convert_all)
    changes.unsubscribe(convert)
