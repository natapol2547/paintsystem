from bpy.types import Panel, UIList

from .. import live
from ..bake.outdated import is_outdated
from ..compiler.read import shown_images
from ..material import find
from ..nodes.attribute_layer import PaintSystemAttributeLayerNode
from ..nodes.common import draw_image
from ..nodes.geometry_layer import PaintSystemGeometryLayerNode
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.node_group_layer import PaintSystemNodeGroupLayerNode
from ..nodes.random_color_layer import PaintSystemRandomColorLayerNode
from ..nodes.solid_color_layer import PaintSystemSolidColorLayerNode
from ..operators.common import current_tree, mesh_object
from ..paint import quick_edit
from ..paint.canvas import canvas_of
from ..stack.active import active_channel, active_layer
from ..stack.read import (
    is_adjustment, is_base, is_filter, is_folder, is_linked, mask_of, rows, source_of, visible_rows)
from ..version_2.data import groups_of
from .channels import channel_icon
from .icons import icon
from .layer_settings import draw_blending
from .main import SidebarPanel, is_wide, width_in_units
from .thumbnails import thumbnail

BUTTON = 1.3
ROW = 1.5
SWATCH = 0.8
IMAGE_LIMIT = 28  # EEVEE renders 30 or 31 images in a material, depending on the version, and the shader uses some too

# Widths in a row of the list, in units.
INDENT = 0.7
CLIP = 0.9
OPACITY = 1.3
SHORT_NAME = 2.3
AROUND_ROW = 8.5  # the thumbnail and the eye, and what the sidebar has beside the list

TYPE_ICONS = {
    PaintSystemAttributeLayerNode.bl_idname: "type_attribute",
    PaintSystemGeometryLayerNode.bl_idname: "type_geometry",
    PaintSystemRandomColorLayerNode.bl_idname: "type_random_color",
    PaintSystemSolidColorLayerNode.bl_idname: "type_fill",
}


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
            _draw_base_row(name, context.object.active_material, active_channel(tree))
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
        row.prop(layer, "expanded", text="", icon_only=True, emboss=False, **icon(type_icon(layer)))
    elif layer.bl_idname == PaintSystemSolidColorLayerNode.bl_idname:
        _swatch_cell(row).prop(layer, "color", text="")
    elif type_icon(layer) != "type_image":
        row.label(**icon(type_icon(layer)))
    else:
        is_painted = tree.nodes.active == node and mask_of(node) is not None  # without a mask, the row shows it
        row.label(**_image_icon(row, getattr(layer, "image", None), is_painted=is_painted))


def type_icon(layer):
    """The name of the colored icon for the type of a layer. An image has a thumbnail instead in the list."""
    if is_folder(layer):
        return "type_folder_open" if layer.expanded else "type_folder"
    if is_filter(layer):
        return "type_filter"
    if is_adjustment(layer):
        return "type_adjustment"
    if layer.bl_idname == PaintSystemNodeGroupLayerNode.bl_idname:
        return _node_group_icon(layer)
    return TYPE_ICONS.get(layer.bl_idname, "type_image")


def _node_group_icon(layer):
    if layer.coordinates == 'Normal':
        return "type_fake_light"
    nodes = layer.node_group.nodes if layer.node_group is not None else ()
    if any(node.bl_idname.startswith("ShaderNodeTex") for node in nodes):
        return "type_texture"
    return "type_gradient" if any(node.type == 'VALTORGB' for node in nodes) else "type_node_group"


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


def _draw_base_row(row, material, channel=None):
    source = find.base(material, channel)
    if source is None:
        row.label(text="Base")
        return
    node = source.node
    if node is None and source.socket.type == 'RGBA':
        _draw_base_color(_swatch_cell(row), material, channel, text="")
    elif node is None:
        _swatch_cell(row).label(**channel_icon(channel))
    elif getattr(node, "image", None) is not None:
        row.label(**_image_icon(row, node.image))
    else:
        row.label(icon='NODE')
    row.separator()
    if node is not None:
        name = f"Base ({_source_name(node)})"
    elif source.socket.type == 'VALUE':
        name = f"Base ({source.socket.default_value:.3g})"
    else:
        name = "Base"
    row.label(text=name)


def _draw_base_color(layout, material, channel, text):
    if channel is None or channel.paints == "Color":
        layout.prop(material, "paint_system_base_color", text=text)
    else:
        layout.prop(find.base(material, channel).socket, "default_value", text=text)


def _source_name(node):
    image = getattr(node, "image", None)
    return image.name if image is not None else node.label or node.bl_label


def _image_icon(layout, image, empty="type_image", is_painted=False):
    return thumbnail(layout, image, is_painted) if image is not None else icon(empty)


class PAINT_SYSTEM_PT_layers(SidebarPanel, Panel):
    bl_label = "Layers"
    bl_order = 2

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
        if channel.bake.image is not None:
            _draw_bake(layout, context, channel)
        if channel.hides_layers():
            return
        _draw_image_limit(layout, tree)
        layer = active_layer(tree)
        box = layout.box()
        if layer is not None and is_base(layer):
            _draw_base_note(box.box(), context)
        elif layer is not None:
            draw_blending(box.box(), layer, size=BUTTON)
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
    if groups_of(material):
        old = layout.box().column(align=True)
        old.label(text="Made with Paint System 2", icon='INFO')
        old.label(text="Convert to edit the layers", icon='BLANK1')
        button = old.row()
        button.scale_y = BUTTON
        button.operator("paint_system.convert_version_2", icon='FILE_REFRESH')
        return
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
    column = layout.column(align=True)
    row = column.row(align=True)
    row.scale_x = BUTTON if is_wide(context) else 1.0
    row.scale_y = BUTTON
    row.prop(channel, "use_bake", toggle=True, **icon("bake"))
    row.operator_context = 'INVOKE_REGION_WIN'
    row.operator("paint_system.bake_channel", text="", icon='FILE_REFRESH')
    row.operator("paint_system.remove_bake", text="", **icon("trash"))
    column.prop(channel.bake, "auto_update", toggle=True)
    if channel.is_live():
        _draw_live_warning(layout, channel)
    elif is_outdated(context.object.active_material, channel):
        layout.label(text="The layers changed after this bake", icon='ERROR')
    if channel.hides_layers():
        box = layout.box().column()
        image = channel.bake.image
        box.label(text=image.name, **_image_icon(box, image, "image"))
        box.label(text="{} x {} pixels".format(*image.size), icon='BLANK1')
        box.label(text="Turn off to edit layers", icon='INFO')


def _draw_image_limit(layout, tree):
    if len(shown_images(tree.shader_group)) < IMAGE_LIMIT:
        return
    warning = layout.column(align=True)
    warning.label(text="Near EEVEE's image limit", icon='ERROR')
    warning.label(text="Merge or bake some layers", icon='BLANK1')


def _draw_base_note(layout, context):
    """What the Base layer is, as tall as the blending of other layers."""
    column = layout.column()
    column.scale_y = 2.0 * BUTTON
    if context.mode == 'PAINT_TEXTURE' and canvas_of(context.object.active_material).image is not None:
        column.label(text="Strokes change the original image", icon='ERROR')
    else:
        column.label(text="From the material", icon='MATERIAL')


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
        _draw_base_settings(body, context.object.active_material, active_channel(tree))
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
            column = image.box().column()
            if tree.nodes.active == layer:
                _draw_quick_edit(column, context, source.image)
            source.draw_content(context, column)
    elif is_filter(source):
        box = settings.box()
        source.draw_content(context, box)
        _draw_live_warning(box, source)
    elif not is_folder(source):
        source.draw_content(context, settings.box())
    if source is not None and source.has_mapping():
        _draw_mapping(settings, context, source)
    _draw_mask(settings, context, tree, layer)


def _draw_quick_edit(layout, context, image):
    """Opens the image editor, and loads what it saved."""
    column = layout.column(align=True)
    column.scale_y = 1.1
    column.operator_context = 'INVOKE_REGION_WIN'
    column.operator("paint_system.quick_edit", icon='IMAGE')
    for picture, edited in (('IMAGE', image), ('VIEW', context.scene.get(quick_edit.VIEW))):
        if edited is not None and quick_edit.FILE in edited:
            row = column.row(align=True)
            row.operator(f"paint_system.load_{picture.lower()}_edit", icon='FILE_REFRESH')
            row.operator("paint_system.end_edit", text="", icon='X').picture = picture
    layout.separator(type='LINE')


def _draw_live_warning(layout, owner):
    """What to know about the image of a filter layer, or of a channel with a live bake."""
    warning = live.warning(owner)
    if warning:
        layout.label(text=warning, icon='ERROR')


def _draw_mapping(layout, context, layer):
    # Open for a layer that does not follow a UV map, because that is where it is placed.
    is_closed = layer.coordinates == 'UV'
    header, body = layout.panel(
        "paint_system_mapping" if is_closed else "paint_system_placement", default_closed=is_closed)
    header.label(text="Mapping", **icon("transform"))
    header.prop(layer, "coordinates", text="")
    column = layout
    if body is not None:
        column = body.box().column()
        layer.draw_mapping(context, column)
    if hasattr(layer, "image") and layer.coordinates == 'UV' and layer.is_mapped():
        column.label(text="Reset Mapping to paint", icon='INFO')  # also when closed, or the brush seems broken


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
        column = body.box().column()
        if tree.nodes.active == mask:
            _draw_quick_edit(column, context, mask.image)
        draw_image(mask, context, column)
        row = body.row(align=True)
        row.prop(mask, "invert", toggle=True)
        row.operator("paint_system.remove_mask", text="Remove", icon='X')


def _draw_base_settings(layout, material, channel):
    """The color under the layers, still editable where it is a simple one."""
    source = find.base(material, channel)
    column = layout.box().column()
    if source is None:
        column.label(text="Not connected to the material", icon='ERROR')
    elif source.node is None:
        _draw_base_color(column, material, channel, text="Color" if source.socket.type == 'RGBA' else "Value")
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
