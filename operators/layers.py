from pathlib import Path

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ImportHelper

from ..compiler import presets
from ..material.uv import ensure_uv_map
from ..nodes.adjustment_layer import ADJUSTMENTS, PaintSystemAdjustmentLayerNode
from ..nodes.attribute_layer import PaintSystemAttributeLayerNode
from ..nodes.folder import PaintSystemFolderNode
from ..nodes.geometry_layer import KINDS, PaintSystemGeometryLayerNode
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.node_group_layer import PaintSystemNodeGroupLayerNode
from ..nodes.random_color_layer import PaintSystemRandomColorLayerNode
from ..nodes.solid_color_layer import PaintSystemSolidColorLayerNode
from ..stack import edit, images
from ..stack.read import is_data, is_folder, is_linked, rows
from ..stack.active import active_channel
from ..stack.view import find_view
from .common import AddsLayer, EditsLayer, current_layer, current_tree, mesh_object
from .coordinates import place

SIZES = [(str(size), str(size), f"{size} x {size} pixels") for size in (1024, 2048, 4096, 8192)]


class NewImage:
    """Settings shared by operators that create an image."""
    size: EnumProperty(name="Size", items=[*SIZES, ('CUSTOM', "Custom", "Set width and height")], default='2048')
    width: IntProperty(name="Width", default=2048, min=1, soft_max=16384, subtype='PIXEL')
    height: IntProperty(name="Height", default=2048, min=1, soft_max=16384, subtype='PIXEL')

    def draw_size(self, layout):
        layout.row(align=True).prop(self, "size", expand=True)
        if self.size == 'CUSTOM':
            column = layout.column(align=True)
            column.prop(self, "width")
            column.prop(self, "height")

    def set_pixels(self, width, height):
        self.width, self.height = width, height
        is_listed = width == height and str(width) in {size[0] for size in SIZES}
        self.size = str(width) if is_listed else 'CUSTOM'

    def pixels(self):
        return (self.width, self.height) if self.size == 'CUSTOM' else (int(self.size), int(self.size))


def next_name(tree, name):
    """The first of "Image 1", "Image 2" and so on that the active channel does not use yet."""
    channel = active_channel(tree) if tree is not None else None
    used = {row.layer.label for row in rows(channel)}
    return next(f"{name} {number}" for number in range(1, len(used) + 2) if f"{name} {number}" not in used)


class PAINT_SYSTEM_OT_new_image_layer(AddsLayer, NewImage, Operator):
    """Add an empty layer to paint on"""
    bl_idname = "paint_system.new_image_layer"
    bl_label = "New Image Layer"

    name: StringProperty(name="Name", description="Name of the layer and its image")

    def invoke(self, context, event):
        self.name = next_name(current_tree(context), "Image")
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "name")
        self.draw_size(layout)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        obj = mesh_object(context)
        name = self.name or next_name(tree, "Image")
        image = images.new(f"{obj.active_material.name} {name}", *self.pixels(), is_data=is_data(active_channel(tree)))
        edit.add_layer(
            tree, PaintSystemImageLayerNode.bl_idname, name, image=image, uv_map=ensure_uv_map(obj))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_open_image_layer(AddsLayer, ImportHelper, Operator):
    """Add a layer from an image file"""
    bl_idname = "paint_system.open_image_layer"
    bl_label = "Open Image"

    coordinates: EnumProperty(name="Coordinates", options={'HIDDEN', 'SKIP_SAVE'}, items=[
        ('UV', "UV", "Add a layer from an image file"),
        ('Decal', "Decal", "Add an image like a sticker, in a box that you can move over the surface"),
        ('Projection', "Projection", "Add an image that is thrown onto the mesh from where you look now"),
    ])
    filter_image: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    @classmethod
    def description(cls, context, properties):
        return properties.bl_rna.properties["coordinates"].enum_items[properties.coordinates].description

    def execute(self, context):
        obj = mesh_object(context)
        if self.coordinates != 'UV' and find_view(context) is None:
            self.report({'ERROR'}, "Open a 3D Viewport")
            return {'CANCELLED'}
        try:
            image = bpy.data.images.load(self.filepath, check_existing=True)
        except RuntimeError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        if is_data(active_channel(tree)) and image.users == 0:
            image.colorspace_settings.name = 'Non-Color'
        layer = edit.add_layer(
            tree, PaintSystemImageLayerNode.bl_idname, Path(self.filepath).stem, image=image,
            uv_map=ensure_uv_map(obj), coordinates=self.coordinates)
        if self.coordinates != 'UV':
            place(layer, context, obj)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_solid_color_layer(AddsLayer, Operator):
    """Add a layer filled with one color"""
    bl_idname = "paint_system.new_solid_color_layer"
    bl_label = "Solid Color"

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        edit.add_layer(tree, PaintSystemSolidColorLayerNode.bl_idname, next_name(tree, "Solid Color"))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_random_color_layer(AddsLayer, Operator):
    """Add a layer with another color on each object that uses the material"""
    bl_idname = "paint_system.new_random_color_layer"
    bl_label = "Random Color"

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        edit.add_layer(tree, PaintSystemRandomColorLayerNode.bl_idname, next_name(tree, "Random Color"))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_attribute_layer(AddsLayer, Operator):
    """Add a layer with colors stored on the mesh, such as painted vertex colors"""
    bl_idname = "paint_system.new_attribute_layer"
    bl_label = "Attribute"

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        colors = mesh_object(context).data.color_attributes.active_color
        edit.add_layer(
            tree, PaintSystemAttributeLayerNode.bl_idname, next_name(tree, "Attribute"),
            attribute=colors.name if colors is not None else "")
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_adjustment_layer(AddsLayer, Operator):
    """Add a layer that changes the colors below it"""
    bl_idname = "paint_system.new_adjustment_layer"
    bl_label = "Adjustment"

    adjustment: EnumProperty(name="Adjustment", items=ADJUSTMENTS + presets.ADJUSTMENTS)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        names = {identifier: name for identifier, name, _description in ADJUSTMENTS + presets.ADJUSTMENTS}
        name = next_name(tree, names[self.adjustment])
        if self.adjustment in {identifier for identifier, _name, _description in presets.ADJUSTMENTS}:
            edit.add_layer(
                tree, PaintSystemNodeGroupLayerNode.bl_idname, name, node_group=presets.adjustment(self.adjustment))
        else:
            edit.add_layer(tree, PaintSystemAdjustmentLayerNode.bl_idname, name, adjustment=self.adjustment)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_geometry_layer(AddsLayer, Operator):
    """Add a layer with colors from the shape of the mesh"""
    bl_idname = "paint_system.new_geometry_layer"
    bl_label = "Geometry"

    geometry: EnumProperty(name="Geometry", items=KINDS)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        name = next(name for identifier, name, _description in KINDS if identifier == self.geometry)
        edit.add_layer(
            tree, PaintSystemGeometryLayerNode.bl_idname, next_name(tree, name), geometry=self.geometry)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_new_folder(AddsLayer, Operator):
    """Add a folder to group layers in"""
    bl_idname = "paint_system.new_folder"
    bl_label = "Folder"

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        edit.add_layer(tree, PaintSystemFolderNode.bl_idname, next_name(tree, "Folder"))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_remove_layer(EditsLayer, Operator):
    """Remove the active layer. A folder is removed with everything in it"""
    bl_idname = "paint_system.remove_layer"
    bl_label = "Remove Layer"

    def execute(self, context):
        edit.remove_layer(current_tree(context), current_layer(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_duplicate_layer(EditsLayer, Operator):
    """Copy the active layer and its image"""
    bl_idname = "paint_system.duplicate_layer"
    bl_label = "Duplicate Layer"

    def execute(self, context):
        edit.duplicate_layer(current_tree(context), current_layer(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_unlink_layer(EditsLayer, Operator):
    """Give the active layer its own copy, so painting on it no longer changes the layers it is linked to"""
    bl_idname = "paint_system.unlink_layer"
    bl_label = "Unlink Layer"

    @classmethod
    def poll_layer(cls, context, layer):
        if not is_linked(layer):
            cls.poll_message_set("The layer is not linked")
            return False
        return True

    def execute(self, context):
        edit.unlink_layer(current_tree(context), current_layer(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_move_layer(EditsLayer, Operator):
    """Move the active layer one row. It goes into open folders and out of them at the edge"""
    bl_idname = "paint_system.move_layer"
    bl_label = "Move Layer"

    direction: EnumProperty(items=[('UP', "Up", ""), ('DOWN', "Down", "")])

    def execute(self, context):
        edit.move_layer(current_tree(context), current_layer(context), self.direction)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_group_layer(EditsLayer, Operator):
    """Put the active layer in a new folder"""
    bl_idname = "paint_system.group_layer"
    bl_label = "Move to New Folder"

    def execute(self, context):
        tree = current_tree(context)
        edit.group_layer(tree, current_layer(context), next_name(tree, "Folder"))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_ungroup(EditsLayer, Operator):
    """Replace the active folder with the layers in it"""
    bl_idname = "paint_system.ungroup"
    bl_label = "Ungroup"

    @classmethod
    def poll_layer(cls, context, layer):
        if not is_folder(layer):
            cls.poll_message_set("Select a folder")
            return False
        return True

    def execute(self, context):
        edit.ungroup(current_tree(context), current_layer(context))
        return {'FINISHED'}


classes = (
    PAINT_SYSTEM_OT_new_image_layer,
    PAINT_SYSTEM_OT_open_image_layer,
    PAINT_SYSTEM_OT_new_solid_color_layer,
    PAINT_SYSTEM_OT_new_random_color_layer,
    PAINT_SYSTEM_OT_new_attribute_layer,
    PAINT_SYSTEM_OT_new_adjustment_layer,
    PAINT_SYSTEM_OT_new_geometry_layer,
    PAINT_SYSTEM_OT_new_folder,
    PAINT_SYSTEM_OT_remove_layer,
    PAINT_SYSTEM_OT_duplicate_layer,
    PAINT_SYSTEM_OT_unlink_layer,
    PAINT_SYSTEM_OT_move_layer,
    PAINT_SYSTEM_OT_group_layer,
    PAINT_SYSTEM_OT_ungroup,
)
