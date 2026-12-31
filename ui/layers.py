from bpy.types import Panel, UIList

from ..material import find
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.solid_color_layer import PaintSystemSolidColorLayerNode
from ..operators.common import current_tree, mesh_object
from ..paint.canvas import canvas_of
from ..stack.active import active_channel, active_layer
from ..stack.read import is_adjustment, is_base, is_folder, mask_of, rows, visible_rows
from .icons import icon
from .main import SidebarPanel

BUTTON = 1.3
ROW = 1.5
NARROW = 240


class PAINT_SYSTEM_UL_layers(UIList):
    """Shows the nodes of a tree that are layers of the active channel, in stack order."""
    # Filled by filter_items. On the class, because Blender makes a new list object for every call.
    row_by_node = {}

    def filter_items(self, context, tree, property):
        channel = active_channel(tree)
        order = rows(channel)
        PAINT_SYSTEM_UL_layers.row_by_node = {row.layer.name: row for row in order}
        search = self.filter_name.lower()
        shown = {row.layer.name for row in (order if search else visible_rows(channel))
                 if search in row.layer.label.lower()}
        flags = [self.bitflag_filter_item if node.name in shown else 0 for node in tree.nodes]
        positions = {name: position for position, name in enumerate(self.row_by_node)}
        others = iter(range(len(positions), len(tree.nodes)))
        return flags, [positions[node.name] if node.name in positions else next(others) for node in tree.nodes]

    def draw_item(self, context, layout, tree, layer, _icon, active_data, active_property, index=0, flt_flag=0):
        row = self.row_by_node.get(layer.name)
        if row is None:
            return
        line = layout.row(align=True)
        name = line.row(align=True)
        name.active = self._is_visible(row)
        for level in range(row.depth):
            name.label(**(icon("folder_indent") if level == row.depth - 1 else {"icon": 'BLANK1'}))
        if is_base(layer):
            _draw_base_row(name, find.base(context.object.active_material, active_channel(tree).channel_name))
        else:
            if layer.clip:
                clip = name.row()
                clip.scale_x = 0.7
                clip.label(**icon("clipping"))
            kind = name.row(align=True)
            kind.ui_units_x = 1.0
            _draw_type_icon(kind, layer)
            name.separator()
            name.prop(layer, "label", text="", emboss=False)
        _draw_state(line, tree, layer, wide=_is_wide(context))
        line.prop(layer, "mute", text="", icon='HIDE_ON' if layer.mute else 'HIDE_OFF', emboss=False)

    def _is_visible(self, row):
        while row is not None:
            if row.layer.mute:
                return False
            row = self.row_by_node[row.folder.name] if row.folder is not None else None
        return True


def _is_wide(context):
    return context.region.width > NARROW * context.preferences.view.ui_scale


def _draw_state(line, tree, layer, wide):
    mask = mask_of(layer)
    lock = is_base(layer) or layer.lock
    # Next to a mask or a lock, or in a narrow sidebar, the opacity would leave no room for the name.
    show_opacity = wide and mask is None and not lock and layer.opacity < 1.0
    width = 2.7 if show_opacity else (mask is not None) + lock
    if not width:
        return
    state = line.row(align=True)
    state.ui_units_x = width
    if show_opacity:
        opacity = state.row(align=True)
        opacity.active = False
        opacity.label(text=f"{layer.opacity:.0%}")
    if mask is not None:
        button = state.operator(
            "paint_system.paint_target", text="", emboss=tree.nodes.active == mask,
            depress=tree.nodes.active == mask, **_image_icon(state, mask.image, 'MOD_MASK'))
        button.layer = layer.name
        button.target = 'MASK'
    if lock:
        state.label(icon='LOCKED')


def _draw_type_icon(row, layer):
    if is_folder(layer):
        row.prop(
            layer, "expanded", text="", icon_only=True, emboss=False,
            **icon("folder_open" if layer.expanded else "folder"))
    elif layer.bl_idname == PaintSystemSolidColorLayerNode.bl_idname:
        _swatch_cell(row).prop(layer, "color", text="")
    elif is_adjustment(layer):
        row.label(icon='SHADERFX')
    else:
        row.label(**_image_icon(row, getattr(layer, "image", None)))


def _swatch_cell(row):
    """A square in the middle of the row, the size of a thumbnail."""
    cell = row.column(align=True)
    cell.ui_units_x = 1.0
    cell.scale_y = 1.0 / ROW
    cell.separator(factor=(ROW - 1.0) * 2.0)
    return cell


def _draw_base_row(row, source):
    if source is None:
        row.label(text="Base")
        return
    node = source.node
    if node is None:
        _swatch_cell(row).prop(source.socket, "default_value", text="")
    elif getattr(node, "image", None) is not None:
        row.label(**_image_icon(row, node.image))
    else:
        row.label(icon='NODE')
    row.separator()
    row.label(text="Base" if node is None else f"Base ({_source_name(node)})")


def _source_name(node):
    image = getattr(node, "image", None)
    return image.name if image is not None else node.label or node.bl_label


def _image_icon(layout, image, empty=None):
    """The thumbnail of an image. Images without paint get a plain icon, because their thumbnail is invisible."""
    if image is not None:
        thumbnail = layout.icon(image)
        if image.preview is not None and any(image.preview.icon_pixels):
            return {"icon_value": thumbnail}
    return {"icon": empty} if empty is not None else icon("image")


class PAINT_SYSTEM_PT_layers(SidebarPanel, Panel):
    bl_label = "Layers"
    bl_order = 1

    @classmethod
    def poll(cls, context):
        return mesh_object(context) is not None

    def draw_header(self, context):
        self.layout.label(**icon("layers"))

    def draw(self, context):
        layout = self.layout
        tree = current_tree(context)
        if tree is None:
            _draw_start(layout, context)
            return
        layout.enabled = tree.library is None
        channel = active_channel(tree)
        if channel is None:
            layout.label(text="Add a channel to paint on", icon='INFO')
            return
        if channel.bake_image is not None:
            _draw_bake(layout, context, channel)
        if channel.is_baked():
            return
        layer = active_layer(tree)
        box = layout.box()
        if layer is not None:
            _draw_blending(box.box(), context, layer)
        row = box.row()
        layers = row.column()
        layers.scale_y = ROW
        layers.template_list(
            "PAINT_SYSTEM_UL_layers", "", tree, "nodes", tree, "active_layer_index",
            rows=min(max(6, len(visible_rows(channel))), 8))
        _draw_side_buttons(row.column(align=True))
        if layer is not None:
            _draw_settings(layout, context, tree, layer)


def _draw_start(layout, context):
    """What the panel shows before the first layer: the material as it is, ready to paint on."""
    material = mesh_object(context).active_material
    if material is not None and find.surface(material) is None:
        warning = layout.box().column(align=True)
        warning.label(text="No Principled or Diffuse BSDF", icon='ERROR')
        warning.label(text="to paint on in this material", icon='BLANK1')
        warning.operator("paint_system.add_surface", icon='ADD')
        return
    box = layout.box()
    if material is not None:
        base = box.box().row(align=True)
        base.scale_y = ROW
        _draw_base_row(base, find.base(material))
        base.label(icon='LOCKED')
    row = box.row(align=True)
    row.scale_y = ROW
    row.operator_context = 'INVOKE_REGION_WIN'
    row.operator("paint_system.new_image_layer", text="New Layer", **icon("layer_add"))
    more = row.row(align=True)
    more.scale_x = more.ui_units_x = ROW  # a menu without text would take half the row
    more.menu("PAINT_SYSTEM_MT_add_layer", text="", icon='DOWNARROW_HLT')


def _draw_bake(layout, context, channel):
    """The switch between the baked image and the layers."""
    row = layout.row(align=True)
    row.scale_x = BUTTON if _is_wide(context) else 1.0
    row.scale_y = BUTTON
    row.prop(channel, "use_bake", toggle=True, icon='TEXTURE_DATA')
    row.operator_context = 'INVOKE_REGION_WIN'
    row.operator("paint_system.bake_channel", text="", icon='FILE_REFRESH')
    row.operator("paint_system.remove_bake", text="", **icon("trash"))
    if channel.is_baked():
        box = layout.box().column()
        image = channel.bake_image
        box.label(text=image.name, **_image_icon(box, image))
        box.label(text="{} x {} pixels".format(*image.size), icon='BLANK1')
        box.label(text="Turn off to edit layers", icon='INFO')


def _draw_blending(layout, context, layer):
    """Clip, locks, blend mode and opacity. A narrow sidebar has the opacity on its own line."""
    wide = _is_wide(context)
    if is_base(layer):
        row = layout.row()
        row.scale_y = BUTTON if wide else BUTTON * 2.0
        if context.mode == 'PAINT_TEXTURE' and canvas_of(context.object.active_material).image is not None:
            row.label(text="Strokes change the original image", icon='ERROR')
        else:
            row.label(text="From the material", icon='MATERIAL')
        return
    split = layout.split(factor=0.7) if wide else layout.column(align=True)
    split.scale_x = split.scale_y = BUTTON
    main = split.row(align=True)
    toggles = main.row(align=True)
    toggles.enabled = not layer.lock
    toggles.prop(layer, "clip", text="", icon='SELECT_INTERSECT')
    if layer.bl_idname == PaintSystemImageLayerNode.bl_idname:
        toggles.prop(layer, "lock_alpha", text="", icon='TEXTURE')
    main.prop(layer, "lock", text="", icon='LOCKED')
    blend_mode = main.row(align=True)
    blend_mode.enabled = not layer.lock
    blend_mode.prop(layer, "blend_mode", text="")
    opacity = split.row(align=True)
    opacity.enabled = not layer.lock
    opacity.prop(layer, "opacity", text="" if wide else "Opacity", slider=True)


def _draw_side_buttons(column):
    column.scale_x, column.scale_y = 1.2, ROW
    column.operator_context = 'INVOKE_REGION_WIN'
    column.menu("PAINT_SYSTEM_MT_add_layer", text="", **icon("layer_add"))
    column.operator("paint_system.new_folder", text="", **icon("folder"))
    column.menu("PAINT_SYSTEM_MT_layer", text="", icon='DOWNARROW_HLT')
    column.separator(type='LINE')
    column.operator("paint_system.remove_layer", text="", **icon("trash"))
    column.separator(type='LINE')
    column.operator("paint_system.move_layer", text="", icon='TRIA_UP').direction = 'UP'
    column.operator("paint_system.move_layer", text="", icon='TRIA_DOWN').direction = 'DOWN'


def _draw_settings(layout, context, tree, layer):
    header, body = layout.panel("paint_system_layer_settings")
    header.label(text="Layer Settings")
    if body is None:
        return
    if is_base(layer):
        _draw_base_settings(body, find.base(context.object.active_material, active_channel(tree).channel_name))
        return
    settings = body.column()
    settings.enabled = not layer.lock
    if layer.bl_idname == PaintSystemImageLayerNode.bl_idname:
        header, image = settings.panel("paint_system_image", default_closed=True)
        header.label(text="Image", **icon("image"))
        if image is not None:
            _draw_image(image, context, layer)
    elif not is_folder(layer):
        layer.draw_content(context, settings.box())
    _draw_mask(settings, context, tree, layer)


def _draw_image(layout, context, node):
    column = layout.box().column()
    column.template_ID(node, "image", new="image.new", open="image.open")
    column.prop_search(node, "uv_map", context.object.data, "uv_layers", icon='GROUP_UVS')


def _draw_mask(layout, context, tree, layer):
    mask = mask_of(layer)
    header, body = layout.panel("paint_system_mask", default_closed=True)
    header.label(text="Mask", icon='MOD_MASK')
    if mask is None:
        header.operator("paint_system.add_mask", text="Add", icon='ADD')
        if body is not None:
            body.label(text="Hides parts of the layer without erasing it")
        return
    target = header.row(align=True)
    for name, node in (('LAYER', layer), ('MASK', mask)):
        button = target.operator("paint_system.paint_target", text=name.title(), depress=tree.nodes.active == node)
        button.layer = layer.name
        button.target = name
    if body is not None:
        _draw_image(body, context, mask)
        row = body.row(align=True)
        row.prop(mask, "invert", toggle=True)
        row.operator("paint_system.remove_mask", text="Remove", icon='X')


def _draw_base_settings(layout, source):
    """The color under the layers, still editable where it is a simple one."""
    column = layout.box().column()
    if source is None:
        column.label(text="Not connected to the material", icon='ERROR')
    elif source.node is None:
        column.prop(source.socket, "default_value", text="Color")
    elif source.node.bl_idname == "ShaderNodeTexImage":
        column.template_ID(source.node, "image", new="image.new", open="image.open")
    elif source.node.bl_idname == "ShaderNodeRGB":
        column.prop(source.node.outputs[0], "default_value", text="Color")
    elif source.node.bl_idname == "ShaderNodeCombineColor":
        for socket in source.node.inputs:
            column.prop(socket, "default_value", text=socket.name)
    else:
        column.label(text=f"From {_source_name(source.node)}", icon='NODE')
        column.label(text="Edit it in the Shader Editor", icon='BLANK1')


classes = (PAINT_SYSTEM_UL_layers, PAINT_SYSTEM_PT_layers)
