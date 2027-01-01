"""Places the layers that do not follow a UV map."""
import bpy
from bpy.types import Operator

from ..nodes import changes
from ..nodes.coordinates import MAPPING, PLACED_BY_OBJECT
from ..stack import guides, view
from ..stack.read import source_of
from .common import current_layer, mesh_object


def _shown_layer(context):
    """The layer of the node that the button is on, or else the active layer."""
    layer = getattr(context, "node", None) or current_layer(context)
    return source_of(layer) if layer is not None else None


def _aspect(layer):
    """Width divided by height of the image that the layer shows."""
    image = getattr(layer, "image", None)
    return image.size[0] / image.size[1] if image is not None and min(image.size) > 0 else 1.0


def place(layer, context, obj):
    """Give a layer a guide, or a projection from where the artist looks."""
    with changes.grouped():
        if layer.coordinates == 'Projection':
            matrix, window = view.projection(view.read(context), obj, _aspect(layer))
            layer.projection_view = [value for row in matrix for value in row]
            layer.projection_window = [value for row in window for value in row]
        elif layer.coordinates == 'Decal':
            layer.object = guides.new_decal(f"{obj.name} {layer.label}", obj, view.read(context), _aspect(layer))
        else:
            kind = 'LIGHT' if layer.coordinates == 'Normal' else 'LINEAR'
            layer.object = guides.new(f"{obj.name} {layer.label}", obj, kind)


class PlacesLayer:
    """For buttons that place the layer where the artist looks."""
    bl_options = {'REGISTER', 'UNDO'}
    coordinates = {'Projection'}  # the ones that the button is for

    @classmethod
    def poll(cls, context):
        layer = _shown_layer(context) if mesh_object(context) is not None else None
        if getattr(layer, "coordinates", "") not in cls.coordinates:
            return False
        if view.find_view(context) is None:
            cls.poll_message_set("Open a 3D Viewport")
            return False
        return True

    def execute(self, context):
        place(_shown_layer(context), context, mesh_object(context))
        return {'FINISHED'}


class PAINT_SYSTEM_OT_add_guide(PlacesLayer, Operator):
    """Add an object to move, turn and scale the layer with"""
    bl_idname = "paint_system.add_guide"
    bl_label = "Add Guide"
    coordinates = PLACED_BY_OBJECT


class PAINT_SYSTEM_OT_set_projection(PlacesLayer, Operator):
    """Project the image from where you look now, or from the camera in a camera view"""
    bl_idname = "paint_system.set_projection"
    bl_label = "Set from View"


class PAINT_SYSTEM_OT_view_projection(PlacesLayer, Operator):
    """Look at the mesh from where the image is projected"""
    bl_idname = "paint_system.view_projection"
    bl_label = "View from Projection"
    bl_options = {'REGISTER'}

    def execute(self, context):
        obj = mesh_object(context)
        matrix, window = _shown_layer(context).projection()
        view.look_through(context, obj, matrix @ obj.matrix_world.inverted_safe(), window)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_reset_mapping(Operator):
    """Undo the location, rotation and scale of the layer"""
    bl_idname = "paint_system.reset_mapping"
    bl_label = "Reset Mapping"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return hasattr(_shown_layer(context), "mapping_scale")

    def execute(self, context):
        layer = _shown_layer(context)
        with changes.grouped():
            for name, default in MAPPING.items():
                setattr(layer, name, default)
        return {'FINISHED'}


class PAINT_SYSTEM_OT_select_guide(Operator):
    """Select the object that places this layer, so you can move, turn and scale it"""
    bl_idname = "paint_system.select_guide"
    bl_label = "Select Guide"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return getattr(_shown_layer(context), "object", None) is not None

    def execute(self, context):
        guide = _shown_layer(context).object
        guides.show(guide, context.object)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        guide.hide_set(False)
        # The mesh stays the active object, so the panel keeps showing its layers.
        for obj in context.view_layer.objects:
            obj.select_set(obj == guide)
        return {'FINISHED'}


classes = (
    PAINT_SYSTEM_OT_add_guide,
    PAINT_SYSTEM_OT_set_projection,
    PAINT_SYSTEM_OT_view_projection,
    PAINT_SYSTEM_OT_reset_mapping,
    PAINT_SYSTEM_OT_select_guide,
)
