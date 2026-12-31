from ..material import find, setup
from ..stack.active import active_channel, active_layer
from ..stack.read import is_base


def mesh_object(context):
    obj = context.object
    return obj if obj is not None and obj.type == 'MESH' and obj.library is None else None


def current_tree(context):
    obj = mesh_object(context)
    return find.paint_system_tree(obj.active_material) if obj is not None else None


def current_layer(context):
    tree = current_tree(context)
    return active_layer(tree) if tree is not None else None


class AddsLayer:
    """For operators that add a layer. The first one also sets up the material."""
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        obj = mesh_object(context)
        if obj is None:
            cls.poll_message_set("Select a mesh object")
            return False
        material = obj.active_material
        if material is not None and material.library is not None:
            cls.poll_message_set("The material is linked from another file")
            return False
        return True

    def tree(self, context):
        """The tree to add to, or None after reporting why there is none."""
        try:
            return setup.ensure_tree(mesh_object(context))
        except ValueError as error:
            self.report({'ERROR'}, str(error))
            return None


class EditsLayer:
    """For operators that change the active layer. The Base layer and locked layers cannot be changed."""
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        layer = current_layer(context)
        if layer is None:
            cls.poll_message_set("Select a layer")
            return False
        if is_base(layer):
            cls.poll_message_set("The Base layer comes from the material")
            return False
        if layer.lock:
            cls.poll_message_set("The layer is locked")
            return False
        return cls.poll_layer(context, layer)

    @classmethod
    def poll_layer(cls, context, layer):
        return True


def is_data_channel(tree):
    """True for channels that hold numbers instead of colors, such as Roughness."""
    return tree is not None and active_channel(tree).channel_name != "Color"
