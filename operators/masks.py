from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator

from ..material.uv import ensure_uv_map
from ..nodes.image_mask import PaintSystemImageMaskNode
from ..stack import edit, images
from ..stack.active import active_layer, select
from ..stack.read import mask_of
from .common import EditsLayer, current_layer, current_tree, mesh_object
from .layers import NewImage


class PAINT_SYSTEM_OT_add_mask(EditsLayer, NewImage, Operator):
    """Add a mask to the active layer. Paint black to hide and white to show"""
    bl_idname = "paint_system.add_mask"
    bl_label = "Add Mask"

    fill: EnumProperty(name="Start With", items=[
        ('WHITE', "White", "Show the whole layer"),
        ('BLACK', "Black", "Hide the whole layer"),
    ])

    @classmethod
    def poll_layer(cls, context, layer):
        if mask_of(layer) is not None:
            cls.poll_message_set("The layer already has a mask")
            return False
        return True

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=300)

    def draw(self, context):
        layout = self.layout
        layout.row().prop(self, "fill", expand=True)
        self.draw_size(layout)

    def execute(self, context):
        layer = current_layer(context)
        value = 1.0 if self.fill == 'WHITE' else 0.0
        name = f"{layer.label} Mask"
        image = images.new(name, *self.pixels(), color=(value, value, value, 1.0), is_data=True)
        edit.add_mask(
            current_tree(context), layer, PaintSystemImageMaskNode.bl_idname, name, image=image,
            uv_map=ensure_uv_map(mesh_object(context)))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_remove_mask(EditsLayer, Operator):
    """Remove the mask from the active layer"""
    bl_idname = "paint_system.remove_mask"
    bl_label = "Remove Mask"

    @classmethod
    def poll_layer(cls, context, layer):
        return mask_of(layer) is not None

    def execute(self, context):
        edit.remove_mask(current_tree(context), current_layer(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_paint_target(Operator):
    """Choose whether the brush paints the layer or its mask"""
    bl_idname = "paint_system.paint_target"
    bl_label = "Paint On"
    bl_options = {'REGISTER', 'UNDO'}

    layer: StringProperty(name="Layer", description="Name of the layer node. Empty uses the active layer")
    target: EnumProperty(items=[('LAYER', "Layer", "Paint the layer"), ('MASK', "Mask", "Paint the mask")])

    @classmethod
    def poll(cls, context):
        return current_tree(context) is not None

    def execute(self, context):
        tree = current_tree(context)
        layer = tree.nodes.get(self.layer) or active_layer(tree)
        if layer is None:
            return {'CANCELLED'}
        select(tree, layer if self.target == 'LAYER' else mask_of(layer) or layer)
        return {'FINISHED'}


classes = (PAINT_SYSTEM_OT_add_mask, PAINT_SYSTEM_OT_remove_mask, PAINT_SYSTEM_OT_paint_target)
