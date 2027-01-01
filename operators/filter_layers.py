import bpy
from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator

from .. import live
from ..bake.merge import uv_map_of
from ..material.uv import ensure_uv_map
from ..nodes import changes
from ..nodes.filter_layer import FILTERS, PaintSystemFilterLayerNode
from ..stack import edit, images
from ..stack.active import active_channel
from ..stack.read import is_data, rows
from .bake import wait_cursor
from .common import AddsLayer, current_tree, mesh_object
from .layers import next_name


class PAINT_SYSTEM_OT_new_filter_layer(AddsLayer, Operator):
    """Add a layer that filters everything below it. It follows what you paint there"""
    bl_idname = "paint_system.new_filter_layer"
    bl_label = "Filter"

    filter: EnumProperty(name="Filter", items=FILTERS)

    def execute(self, context):
        tree = self.tree(context)
        if tree is None:
            return {'CANCELLED'}
        obj = mesh_object(context)
        channel = active_channel(tree)
        uv_map = uv_map_of([row.layer for row in rows(channel)]) or ensure_uv_map(obj)
        name = next_name(tree, next(name for identifier, name, _description in FILTERS if identifier == self.filter))
        with changes.grouped():
            layer = edit.add_layer(tree, PaintSystemFilterLayerNode.bl_idname, name, filter=self.filter)
            layer.result.uv_map = uv_map
            # Made here, so that Undo removes it together with the layer. It shows once it has been filled.
            layer.result.image = images.new(f"{obj.active_material.name} {name}", 1, 1, is_data=is_data(channel))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_update_filter(Operator):
    """Make the result of the filter again, from the layers below as they are now"""
    bl_idname = "paint_system.update_filter"
    bl_label = "Update"

    layer: StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if bpy.app.background:
            cls.poll_message_set("Filters need the graphics card, which Blender does not use without a window")
            return False
        return current_tree(context) is not None

    def execute(self, context):
        layer = current_tree(context).nodes.get(self.layer)
        if layer is None:
            return {'CANCELLED'}
        with wait_cursor(context):
            error = live.update_layer(layer)
        if error:
            self.report({'ERROR'}, error)
            return {'CANCELLED'}
        return {'FINISHED'}


classes = (PAINT_SYSTEM_OT_new_filter_layer, PAINT_SYSTEM_OT_update_filter)
