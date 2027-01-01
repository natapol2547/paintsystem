from bpy.types import Panel, UIList

from ..bake.outdated import is_outdated
from ..material import find, preview
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.node_group_layer import PaintSystemNodeGroupLayerNode
from ..nodes.solid_color_layer import PaintSystemSolidColorLayerNode
from ..operators.common import current_tree, mesh_object
from ..paint.canvas import canvas_of
from ..stack.active import active_channel, active_layer
from ..stack.read import is_adjustment, is_base, is_folder, is_linked, mask_of, rows, source_of, visible_rows
from .icons import icon
from .main import SidebarPanel, width_in_units
from .menus import channel_icon
from .thumbnails import thumbnail

BUTTON = 1.3
ROW = 1.5
SWATCH = 0.8
NARROW = 12.0
IMAGE_LIMIT = 28  # EEVEE renders 30 or 31 images in a material, depending on the version, and the shader uses some too

# Widths in a row of the list, in units.
INDENT = 0.7
CLIP = 0.9
OPACITY = 1.3
SHORT_NAME = 2.3
AROUND_ROW = 8.5  # the thumbnail and the eye, and what the sidebar has beside the list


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
        if row.depth:
            indent = name.row()
            indent.ui_units_x = INDENT * row.depth
            indent.label(text="")
        if is_base(layer):
            _draw_base_row(name, context.object.active_material, active_channel(tree).channel_name)
        else:
            if layer.clip:
                clip = name.row()
                clip.ui_units_x = CLIP
                clip.label(**icon("clip"))
            kind = name.row(align=True)
            kind.ui_units_x = 1.0
            _draw_type_icon(kind, tree, layer)
            name.separator()
            name.prop(layer, "label", text="", emboss=False)
        _draw_state(line, context, tree, row)
        line.prop(layer, "mute", text="", icon='HIDE_ON' if layer.mute else 'HIDE_OFF', emboss=False)

    def _is_visible(self, row):
        while row is not None:
            if row.layer.mute:
                return False
            row = self.row_by_node[row.folder.name] if row.folder is not None else None
        return True


def _is_wide(context):
    return width_in_units(context) > NARROW


def _draw_state(line, context, tree, row):
    layer = row.layer
    mask = mask_of(layer)
    lock = is_base(layer) or layer.lock
    linked = is_linked(layer)
    width = linked + (mask is not None) + lock
    show_opacity = _has_room_for_opacity(context, row, width)
    width += OPACITY * show_opacity
    if not width:
        return
    state = line.row(align=True)
    state.ui_units_x = width
    if linked:
        state.label(icon='LINKED')
    if mask is not None:
        button = state.operator(
            "paint_system.paint_target", text="", emboss=False,
            **_image_icon(state, mask.image, "mask", is_painted=tree.nodes.active == mask))
        button.layer = layer.name
        button.target = 'MASK'
    if lock:
        state.label(**icon("lock"))
    if show_opacity:
        opacity = state.row(align=True)
        opacity.alignment = 'RIGHT'
        opacity.active = not layer.mute
        opacity.label(text=f"{layer.opacity:.1f}")


def _has_room_for_opacity(context, row, icons):
    layer = row.layer
    if is_base(layer):
        return False
    room = width_in_units(context) - AROUND_ROW - INDENT * row.depth - CLIP * layer.clip - icons
    return room > SHORT_NAME + OPACITY


def _draw_type_icon(row, tree, node):
    layer = source_of(node)
    if layer is None:
        row.label(icon='UNLINKED')
    elif is_folder(layer):
        row.prop(
            layer, "expanded", text="", icon_only=True, emboss=False,
            **icon("type_folder_open" if layer.expanded else "type_folder"))
    elif layer.bl_idname == PaintSystemSolidColorLayerNode.bl_idname:
        _swatch_cell(row).prop(layer, "color", text="")
    elif is_adjustment(layer):
        row.label(**icon("type_adjustment"))
    elif layer.bl_idname == PaintSystemNodeGroupLayerNode.bl_idname:
        row.label(**icon(_node_group_icon(layer)))
    else:
        is_painted = tree.nodes.active == node and mask_of(node) is not None  # without a mask, the row shows it
        row.label(**_image_icon(row, getattr(layer, "image", None), is_painted=is_painted))


def _node_group_icon(layer):
    nodes = layer.node_group.nodes if layer.node_group is not None else ()
    if any(node.bl_idname.startswith("ShaderNodeTex") for node in nodes):
        return "type_texture"
    return "type_gradient" if layer.coordinates == 'Object' else "type_node_group"


def _swatch_cell(row):
    """A square in the middle of the row, the size of a thumbnail."""
    around = row.row()
    around.ui_units_x = 1.0
    around.alignment = 'CENTER'
    cell = around.column(align=True)
    cell.ui_units_x = SWATCH
    cell.scale_y = SWATCH / ROW
    cell.separator(factor=1.7)
    return cell


def _draw_base_row(row, material, channel_name="Color"):
    source = find.base(material, channel_name)
    if source is None:
        row.label(text="Base")
        return
    node = source.node
    if node is None:
        _draw_base_color(_swatch_cell(row), material, channel_name, text="")
    elif getattr(node, "image", None) is not None:
        row.label(**_image_icon(row, node.image))
    else:
        row.label(icon='NODE')
    row.separator()
    row.label(text="Base" if node is None else f"Base ({_source_name(node)})")


def _draw_base_color(layout, material, channel_name, text):
    if channel_name == "Color":
        layout.prop(material, "paint_system_base_color", text=text)
    else:
        layout.prop(find.base(material, channel_name).socket, "default_value", text=text)


def _source_name(node):
    image = getattr(node, "image", None)
    return image.name if image is not None else node.label or node.bl_label


def _image_icon(layout, image, empty="type_image", is_painted=False):
    return thumbnail(layout, image, is_painted) if image is not None else icon(empty)


class PAINT_SYSTEM_PT_layers(SidebarPanel, Panel):
    bl_label = "Layers"
    bl_order = 1

    @classmethod
    def poll(cls, context):
        return mesh_object(context) is not None

    def draw_header(self, context):
        self.layout.label(**icon("layers"))

    def draw_header_preset(self, context):
        tree = current_tree(context)
        if tree is None:
            return
        channel = active_channel(tree)
        if channel is None:
            self.layout.popover("PAINT_SYSTEM_PT_channel", text="No Channel")
        else:
            self.layout.popover(
                "PAINT_SYSTEM_PT_channel", text=channel.channel_name, **channel_icon(channel.channel_name))
            self.layout.operator(
                "paint_system.preview_channel", text="", depress=preview.is_on(context.object.active_material),
                **icon("channel"))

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
        _draw_image_limit(layout, tree)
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
        _draw_strength(layout, context.object.active_material, channel.channel_name)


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
        _draw_base_row(base, material)
        base.label(**icon("lock"))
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
    row.prop(channel, "use_bake", toggle=True, **icon("bake"))
    row.operator_context = 'INVOKE_REGION_WIN'
    row.operator("paint_system.bake_channel", text="", icon='FILE_REFRESH')
    row.operator("paint_system.remove_bake", text="", **icon("trash"))
    if is_outdated(context.object.active_material, channel):
        layout.label(text="The layers changed after this bake", icon='ERROR')
    if channel.is_baked():
        box = layout.box().column()
        image = channel.bake_image
        box.label(text=image.name, **_image_icon(box, image, "image"))
        box.label(text="{} x {} pixels".format(*image.size), icon='BLANK1')
        box.label(text="Turn off to edit layers", icon='INFO')


def _draw_image_limit(layout, tree):
    images = {node.image for node in tree.shader_group.nodes if node.bl_idname == "ShaderNodeTexImage"}
    if len(images) < IMAGE_LIMIT:
        return
    warning = layout.column(align=True)
    warning.label(text="Near EEVEE's image limit", icon='ERROR')
    warning.label(text="Merge or bake some layers", icon='BLANK1')


def _draw_blending(layout, context, layer):
    """Blend mode, clip and locks, with the opacity below them."""
    column = layout.column()
    column.scale_y = BUTTON
    if is_base(layer):
        column.scale_y *= 2.0
        if context.mode == 'PAINT_TEXTURE' and canvas_of(context.object.active_material).image is not None:
            column.label(text="Strokes change the original image", icon='ERROR')
        else:
            column.label(text="From the material", icon='MATERIAL')
        return
    row = column.row()
    blend_mode = row.row()
    blend_mode.enabled = not layer.lock
    blend_mode.prop(layer, "blend_mode", text="")
    buttons = row.row(align=True)
    buttons.scale_x = BUTTON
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
        _draw_base_settings(body, context.object.active_material, active_channel(tree).channel_name)
        return
    settings = body.column()
    settings.enabled = not layer.lock
    source = source_of(layer)
    if source is None:
        settings.box().label(text="Linked to a layer that is gone", icon='ERROR')
    elif source.bl_idname == PaintSystemImageLayerNode.bl_idname:
        header, image = settings.panel("paint_system_image", default_closed=True)
        header.label(text="Image", **icon("image"))
        if tree.nodes.active == layer:  # not its mask
            header.menu("PAINT_SYSTEM_MT_filters")
        if image is not None:
            _draw_image(image, context, source)
    elif not is_folder(source):
        source.draw_settings(context, settings.box())
    _draw_mask(settings, context, tree, layer)


def _draw_strength(layout, material, channel_name):
    inputs = find.strength_inputs(material, channel_name)
    if not inputs:
        return
    header, body = layout.panel("paint_system_strength")
    header.label(text=f"{channel_name} Settings", **channel_icon(channel_name))
    if body is not None:
        column = body.box().column()
        for socket in inputs:
            row = column.row()
            row.enabled = not socket.is_linked
            row.prop(socket, "default_value", text=socket.name)


def _draw_image(layout, context, node):
    column = layout.box().column()
    column.template_ID(node, "image", new="image.new", open="image.open")
    column.prop_search(node, "uv_map", context.object.data, "uv_layers", icon='GROUP_UVS')


def _draw_mask(layout, context, tree, layer):
    mask = mask_of(layer)
    header, body = layout.panel("paint_system_mask", default_closed=True)
    header.label(text="Mask", **icon("mask"))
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
    if tree.nodes.active == mask:
        header.menu("PAINT_SYSTEM_MT_filters", text="", icon='FILTER')
    if body is not None:
        _draw_image(body, context, mask)
        row = body.row(align=True)
        row.prop(mask, "invert", toggle=True)
        row.operator("paint_system.remove_mask", text="Remove", icon='X')


def _draw_base_settings(layout, material, channel_name):
    """The color under the layers, still editable where it is a simple one."""
    source = find.base(material, channel_name)
    column = layout.box().column()
    if source is None:
        column.label(text="Not connected to the material", icon='ERROR')
    elif source.node is None:
        _draw_base_color(column, material, channel_name, text="Color")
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
