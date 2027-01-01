"""Menus, and the panels that open from a panel header."""
from bpy.types import Menu, Panel

from ..operators.common import current_channel, current_layer, current_tree, mesh_object
from ..stack import clipboard
from ..stack.read import is_adjustment, is_filter, is_folder, is_linked, is_paintable, source_of
from .icons import icon


class PAINT_SYSTEM_MT_add_layer(Menu):
    bl_label = "Add Layer"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.operator("paint_system.new_folder", **icon("folder"))
        layout.separator()
        layout.operator("paint_system.new_image_layer", text="New Image", **icon("image"))
        layout.operator("paint_system.open_image_layer", text="Open Image", **icon("import"))
        layout.operator("paint_system.open_image_layer", text="Image Decal", **icon("decal")).coordinates = 'Decal'
        layout.operator(
            "paint_system.open_image_layer", text="Projected Image", **icon("projection")).coordinates = 'Projection'
        layout.operator("paint_system.new_solid_color_layer", **icon("fill"))
        layout.operator("paint_system.new_random_color_layer", **icon("random_color"))
        layout.menu("PAINT_SYSTEM_MT_add_gradient", **icon("gradient"))
        layout.operator("paint_system.new_fake_light_layer", **icon("fake_light"))
        layout.menu("PAINT_SYSTEM_MT_add_texture", **icon("texture"))
        layout.menu("PAINT_SYSTEM_MT_add_adjustment", **icon("adjustment"))
        layout.menu("PAINT_SYSTEM_MT_add_filter", **icon("filter"))
        layout.menu("PAINT_SYSTEM_MT_add_geometry", **icon("geometry"))
        layout.operator("paint_system.new_attribute_layer", **icon("attribute"))
        layout.separator()
        layout.operator("paint_system.new_node_group_layer", **icon("node_group"))
        if clipboard.copied_layers():
            layout.separator()
            layout.operator("paint_system.paste_layers", icon='PASTEDOWN')


class PAINT_SYSTEM_MT_add_gradient(Menu):
    bl_label = "Gradient"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_gradient_layer", "gradient")


class PAINT_SYSTEM_MT_add_texture(Menu):
    bl_label = "Texture"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_texture_layer", "texture")


class PAINT_SYSTEM_MT_add_adjustment(Menu):
    bl_label = "Adjustment"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_adjustment_layer", "adjustment")


class PAINT_SYSTEM_MT_add_filter(Menu):
    bl_label = "Filter"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_filter_layer", "filter")


class PAINT_SYSTEM_MT_add_geometry(Menu):
    bl_label = "Geometry"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_geometry_layer", "geometry")


class PAINT_SYSTEM_MT_layer(Menu):
    bl_label = "Layer"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layer = current_layer(context)
        layout.operator("paint_system.duplicate_layer", **icon("duplicate"))
        layout.operator("paint_system.copy_layer", icon='COPYDOWN')
        layout.operator("paint_system.copy_all_layers", icon='COPYDOWN')
        layout.operator("paint_system.paste_layers", icon='PASTEDOWN')
        layout.operator("paint_system.paste_linked_layers", icon='LINKED')
        if layer is not None and is_linked(layer):
            layout.operator("paint_system.unlink_layer", icon='UNLINKED')
        layout.separator()
        layout.operator("paint_system.group_layer", **icon("folder_plus"))
        if layer is not None and is_folder(layer):
            layout.operator("paint_system.ungroup", **icon("folder_open"))
        layout.separator()
        layout.operator("paint_system.merge_layer", text="Merge Up", **icon("merge_up")).direction = 'UP'
        layout.operator("paint_system.merge_layer", text="Merge Down", **icon("merge_down")).direction = 'DOWN'
        source = source_of(layer) if layer is not None else None
        if source is not None and not is_paintable(source) and (not is_adjustment(layer) or is_filter(layer)):
            layout.operator("paint_system.convert_to_image", **icon("image"))


class PAINT_SYSTEM_MT_filters(Menu):
    """Change the whole image of the active layer or mask"""
    bl_label = "Filters"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.operator("paint_system.fill_image", icon='SNAP_FACE')
        layout.operator("paint_system.clear_image", icon='X')
        layout.separator()
        layout.operator("paint_system.invert_image", icon='MOD_MASK')
        layout.operator("paint_system.blur_image", icon='FILTER')
        layout.operator("paint_system.sharpen_image", icon='SHARPCURVE')
        layout.separator()
        layout.operator("paint_system.resize_image", icon='CON_SIZELIMIT')


class HeaderPopover:
    """Opens from a panel header, and stays open while the artist works in it."""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'INSTANCED'}


class PAINT_SYSTEM_PT_material(HeaderPopover, Panel):
    """Choose or rename the material, or remove Paint System from it"""
    bl_label = "Material"

    def draw(self, context):
        layout = self.layout
        obj = mesh_object(context)
        if len(obj.material_slots) > 1:
            slots = layout.column(align=True)
            for index, slot in enumerate(obj.material_slots):
                slots.operator(
                    "paint_system.select_material", text=slot.name or "Empty Slot",
                    icon='MATERIAL' if slot.material is not None else 'MESH_CIRCLE',
                    depress=index == obj.active_material_index).index = index
        if obj.active_material is not None:
            layout.prop(obj.active_material, "name", text="Name")
        if current_tree(context) is not None:
            layout.operator("paint_system.remove", **icon("trash"))


class PAINT_SYSTEM_MT_bake(Menu):
    bl_label = "Bake and Export"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        channel = current_channel(context)
        layout.operator("paint_system.bake_channel", text=f"Bake {channel.name}", **icon("bake"))
        layout.operator("paint_system.bake_all_channels", **icon("channels"))
        layout.separator()
        layout.operator("paint_system.export_bake", text=f"Export {channel.name}", icon='EXPORT')
        layout.operator("paint_system.export_all_bakes", icon='EXPORT')


classes = (
    PAINT_SYSTEM_MT_add_layer,
    PAINT_SYSTEM_MT_add_gradient,
    PAINT_SYSTEM_MT_add_texture,
    PAINT_SYSTEM_MT_add_adjustment,
    PAINT_SYSTEM_MT_add_filter,
    PAINT_SYSTEM_MT_add_geometry,
    PAINT_SYSTEM_MT_layer,
    PAINT_SYSTEM_MT_filters,
    PAINT_SYSTEM_MT_bake,
    PAINT_SYSTEM_PT_material,
)
