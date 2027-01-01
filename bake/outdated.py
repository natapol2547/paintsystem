"""Tells when the layers no longer look like their baked image."""
import hashlib

import bpy
from bpy.app.handlers import persistent

from ..compiler.build import plan_layers
from ..material import find
from ..nodes.tree import is_paint_system_tree
from ..stack.read import image_nodes, layers, top_slot


def is_outdated(material, channel):
    """Whether the layers were changed or painted on since the bake."""
    if channel.bake.image is None or not channel.bake.fingerprint:
        return False
    made_from = channel.bake.fingerprint.partition("/")[0]  # live bakes note more, which Cycles bakes don't have
    return channel.bake.painted_since or made_from != fingerprint(material, channel)


def fingerprint(material, channel):
    """A text that changes with every setting of the layers that can change how they look."""
    plan = plan_layers(channel)
    nodes = [(node.key, node.type, _plain(node.properties), _plain(node.values)) for node in plan.nodes.values()]
    return hashlib.md5(repr((nodes, plan.links, _base(material, channel))).encode()).hexdigest()


def _base(material, channel):
    source = find.base(material, channel)
    if source is None:
        return None
    if source.node is None:
        return _plain(source.socket.default_value)
    values = [_plain(getattr(output, "default_value", None)) for output in source.node.outputs]
    return source.node.name, _plain(getattr(source.node, "image", None)), values


def _plain(value):
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, bpy.types.ID):
        return value.name_full
    if isinstance(value, float):
        return round(value, 5)
    if isinstance(value, (tuple, bpy.types.bpy_prop_array)):
        return tuple(_plain(item) for item in value)
    return value


@persistent
def _on_update(_scene, depsgraph):
    """Remember that a layer was painted on. Strokes change no setting."""
    if not depsgraph.id_type_updated('IMAGE'):
        return
    painted = {update.id.original for update in depsgraph.updates if isinstance(update.id, bpy.types.Image)}
    painted = {image for image in painted if image.is_dirty}
    for tree in filter(is_paint_system_tree, bpy.data.node_groups):
        for channel in tree.channels:
            if channel.bake.image is None or channel.bake.painted_since:
                continue
            if any(node.image in painted for node in image_nodes(layers(top_slot(channel)))):
                channel.bake.painted_since = True


def register():
    bpy.app.handlers.depsgraph_update_post.append(_on_update)


def unregister():
    bpy.app.handlers.depsgraph_update_post.remove(_on_update)
