"""The settings of a layer that are the same in the sidebar and on its node."""
from ..nodes.common import LAYER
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
    _draw_link(layout, layer)
    draw_blending(layout, layer)
    settings = layout.column()
    settings.enabled = not layer.lock
    layer.draw_content(context, settings)
    if layer.has_mapping():
        _draw_mapping(settings, context, layer)


def _draw_mapping(layout, context, layer):
    """The Mapping panel of the sidebar. Blender has no panels on nodes, so a row stands in for the header."""
    header = layout.row()
    title = header.row()
    title.alignment = 'LEFT'
    title.prop(layer, "show_mapping", emboss=False, icon='DOWNARROW_HLT' if layer.show_mapping else 'RIGHTARROW')
    header.prop(layer, "coordinates", text="")
    if layer.show_mapping:
        layer.draw_mapping(context, layout.column())


def _draw_link(layout, layer):
    """Which layer a linked one shows, and on that layer, how many show it."""
    source = source_of(layer)
    if source is None:
        layout.label(text="Linked to a layer that is gone", icon='ERROR')
    elif source != layer:
        layout.label(text=f"Linked to {source.label or source.bl_label}", icon='LINKED')
    elif LAYER in layer.outputs and layer.outputs[LAYER].is_linked:
        count = len(layer.outputs[LAYER].links)
        layout.label(text=f"Shown by {count} linked layer{'s' if count > 1 else ''}", icon='LINKED')
