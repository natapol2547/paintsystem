"""Points Blender's texture paint tool at the active layer or mask."""
from typing import Any, NamedTuple

import bpy
from bpy.app.handlers import persistent

from ..material import find
from ..nodes import changes
from ..stack.active import active_channel, active_layer
from ..stack.read import is_base, is_paintable, source_of
from . import history, undo


class Canvas(NamedTuple):
    """What the brush paints on. `image` is None when the active layer cannot be painted."""
    image: Any = None
    uv_map: str = ""
    lock_alpha: bool = False


def canvas_of(material):
    tree = find.paint_system_tree(material)
    channel = active_channel(tree)
    layer = active_layer(tree)
    if layer is None or channel.is_baked():
        return Canvas()
    if is_base(layer):
        source = find.base(material, channel.channel_name)
        return Canvas(getattr(source.node, "image", None) if source is not None else None)
    node = source_of(tree.nodes.active)  # of the layer, or its mask
    if layer.lock or getattr(node, "lock", False) or not is_paintable(node):
        return Canvas()
    return Canvas(
        getattr(node, "image", None), getattr(node, "uv_map", ""), getattr(node, "lock_alpha", False))


def sync():
    """Make the paint settings match the active layer. Only writes what differs, because writing calls this again."""
    view_layer = bpy.context.view_layer
    obj = view_layer.objects.active if view_layer is not None else None
    if obj is None or obj.type != 'MESH' or obj.mode != 'TEXTURE_PAINT':
        undo.follow(obj.mode if obj is not None else None, None)
        return
    if find.paint_system_tree(obj.active_material) is None:
        return
    canvas = canvas_of(obj.active_material)
    history.prepare(bpy.context.scene)
    undo.follow(obj.mode, canvas.image)
    settings = bpy.context.scene.tool_settings.image_paint
    _assign(settings, "mode", 'IMAGE')
    _assign(settings, "canvas", canvas.image)
    _select_uv_map(obj.data.uv_layers, canvas.uv_map)
    if settings.brush is not None:
        _assign(settings.brush, "use_alpha", not canvas.lock_alpha)


def _select_uv_map(uv_layers, name):
    """Paint with the UV map the shader uses: the named one, or the one marked for rendering."""
    uv_map = uv_layers.get(name) or next((layer for layer in uv_layers if layer.active_render), None)
    if uv_map is not None:
        _assign(uv_map, "active", True)


def _assign(owner, name, value):
    if getattr(owner, name) != value:
        setattr(owner, name, value)


def _on_tree_change(_tree):
    sync()


@persistent
def _on_update(*_args):
    sync()


_handlers = (
    bpy.app.handlers.depsgraph_update_post,  # another object, material slot or mode
    bpy.app.handlers.undo_post,
    bpy.app.handlers.redo_post,
)


def register():
    changes.subscribe(_on_tree_change)
    for handlers in _handlers:
        handlers.append(_on_update)


def unregister():
    for handlers in _handlers:
        handlers.remove(_on_update)
    changes.unsubscribe(_on_tree_change)
