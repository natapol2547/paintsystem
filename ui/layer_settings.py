"""The settings of a layer that are the same in the sidebar and on its node."""
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..stack.read import source_of
from .icons import icon


def draw_blending(layout, layer, size=1.0):
    """Blend mode, clip and locks, with the opacity below them."""
    column = layout.column()
    column.scale_y = size
    row = column.row()
    blend_mode = row.row()
    blend_mode.enabled = not layer.lock
    blend_mode.prop(layer, "blend_mode", text="")
    buttons = row.row(align=True)
    buttons.scale_x = size
    toggles = buttons.row(align=True)
    toggles.enabled = not layer.lock
    toggles.prop(layer, "clip", text="", **icon("clip"))
    source = source_of(layer)
    if source is not None and source.bl_idname == PaintSystemImageLayerNode.bl_idname:
        toggles.prop(source, "lock_alpha", text="", **icon("alpha_lock"))
    buttons.row(align=True).prop(layer, "lock", text="", **icon("lock"))  # in a row, or it gets wider than the others
    opacity = column.row()
    opacity.enabled = not layer.lock
    opacity.prop(layer, "opacity", slider=True)


def draw_node(layout, context, layer):
    """What the node of a layer shows, in the order of the sidebar."""
    draw_blending(layout, layer)
    settings = layout.column()
    settings.enabled = not layer.lock
    layer.draw_content(context, settings)
