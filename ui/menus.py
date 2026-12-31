from bpy.types import Menu

from ..material import find
from ..operators.common import current_channel, current_layer, current_tree, mesh_object
from ..stack.active import active_channel
from ..stack.read import channel_outputs, is_folder, mask_of
from .icons import icon


def channel_icon(name):
    return icon("color_socket" if name == "Color" else "float_socket")


class PAINT_SYSTEM_MT_add_layer(Menu):
    bl_label = "Add Layer"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.operator("paint_system.new_folder", **icon("folder"))
        layout.separator()
        layout.operator("paint_system.new_image_layer", text="New Image", **icon("image"))
        layout.operator("paint_system.open_image_layer", text="Open Image", **icon("import"))
        layout.operator("paint_system.new_solid_color_layer", icon='SNAP_FACE')
        layout.menu("PAINT_SYSTEM_MT_add_adjustment", icon='SHADERFX')


class PAINT_SYSTEM_MT_add_adjustment(Menu):
    bl_label = "Adjustment"

    def draw(self, context):
        self.layout.operator_enum("paint_system.new_adjustment_layer", "adjustment")


class PAINT_SYSTEM_MT_layer(Menu):
    bl_label = "Layer"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layer = current_layer(context)
        layout.operator("paint_system.duplicate_layer", icon='DUPLICATE')
        layout.separator()
        layout.operator("paint_system.group_layer", **icon("folder_plus"))
        if layer is not None and is_folder(layer):
            layout.operator("paint_system.ungroup", **icon("folder_open"))
        layout.separator()
        layout.operator("paint_system.merge_layer", text="Merge Up", icon='TRIA_UP_BAR').direction = 'UP'
        layout.operator("paint_system.merge_layer", text="Merge Down", icon='TRIA_DOWN_BAR').direction = 'DOWN'
        if layer is not None and is_folder(layer):
            layout.operator("paint_system.merge_folder", **icon("merge"))
        layout.separator()
        if layer is not None and mask_of(layer) is not None:
            layout.operator("paint_system.remove_mask", icon='X')
        else:
            layout.operator("paint_system.add_mask", icon='MOD_MASK')


class PAINT_SYSTEM_MT_material(Menu):
    bl_label = "Material"

    def draw(self, context):
        obj = mesh_object(context)
        for index, slot in enumerate(obj.material_slots):
            self.layout.operator(
                "paint_system.select_material", text=slot.name or "Empty Slot",
                icon='MATERIAL' if slot.material is not None else 'MESH_CIRCLE',
                depress=index == obj.active_material_index).index = index


class PAINT_SYSTEM_MT_channel(Menu):
    bl_label = "Channel"

    def draw(self, context):
        tree = current_tree(context)
        for channel in channel_outputs(tree):
            self.layout.operator(
                "paint_system.select_channel", text=channel.channel_name, depress=channel == active_channel(tree),
                **channel_icon(channel.channel_name)).name = channel.name


class PAINT_SYSTEM_MT_bake(Menu):
    bl_label = "Bake and Export"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        channel = current_channel(context)
        layout.operator(
            "paint_system.bake_channel", text=f"Bake {channel.channel_name}", **channel_icon(channel.channel_name))
        layout.operator("paint_system.bake_all_channels", **icon("channels"))
        layout.separator()
        layout.operator("paint_system.export_bake", text=f"Export {channel.channel_name}", icon='EXPORT')
        layout.operator("paint_system.export_all_bakes", icon='EXPORT')


class PAINT_SYSTEM_MT_add_channel(Menu):
    bl_label = "Add Channel"

    def draw(self, context):
        names = find.available_channels(mesh_object(context).active_material)
        for name in names:
            self.layout.operator("paint_system.add_channel", text=name, **channel_icon(name)).name = name
        if not names:
            self.layout.label(text="Every input already has a channel")


classes = (
    PAINT_SYSTEM_MT_add_layer,
    PAINT_SYSTEM_MT_add_adjustment,
    PAINT_SYSTEM_MT_layer,
    PAINT_SYSTEM_MT_material,
    PAINT_SYSTEM_MT_channel,
    PAINT_SYSTEM_MT_add_channel,
    PAINT_SYSTEM_MT_bake,
)
