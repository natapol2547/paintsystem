"""What Paint System 2 stored on a material. Only what is needed to convert it, with the same names and defaults.

Most settings of a layer are not here but on the nodes that Paint System 2 made for it.
"""
import bpy
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty, StringProperty)
from bpy.types import PropertyGroup

NAME = "ps_mat_data"


def _choices(*names):
    return [(name, name, "") for name in names]


class PaintSystem2Action(PropertyGroup):
    """Shows or hides a layer on a frame."""


class PaintSystem2Layer(PropertyGroup):
    id: IntProperty()
    parent_id: IntProperty(default=-1)
    order: IntProperty()
    uid: StringProperty()
    type: EnumProperty(default='BLANK', items=_choices(
        'FOLDER', 'IMAGE', 'SOLID_COLOR', 'ATTRIBUTE', 'ADJUSTMENT', 'NODE_GROUP', 'GRADIENT', 'RANDOM', 'TEXTURE',
        'GEOMETRY', 'BLANK'))
    node_tree: PointerProperty(type=bpy.types.NodeTree)
    empty_object: PointerProperty(type=bpy.types.Object)
    linked_layer_uid: StringProperty()
    linked_material: PointerProperty(type=bpy.types.Material)
    # Its numbers stand for other modes on folders than on layers. The nodes have the name, except that of 1 on a
    # folder, which is Pass Through.
    blend_mode: IntProperty()
    is_clip: BoolProperty()
    enabled: BoolProperty(default=True)
    lock_layer: BoolProperty()
    lock_alpha: BoolProperty()
    is_expanded: BoolProperty(default=True)
    actions: CollectionProperty(type=PaintSystem2Action)


class PaintSystem2Channel(PropertyGroup):
    node_tree: PointerProperty(type=bpy.types.NodeTree)
    layers: CollectionProperty(type=PaintSystem2Layer)
    active_index: IntProperty()
    type: EnumProperty(default='COLOR', items=[
        ('COLOR', "COLOR", "", 1), ('VECTOR', "VECTOR", "", 2), ('FLOAT', "FLOAT", "", 3)])
    color_space: EnumProperty(items=_choices('COLOR', 'NONCOLOR'))
    use_alpha: BoolProperty(default=True)
    bake_image: PointerProperty(type=bpy.types.Image)
    bake_uv_map: StringProperty(default="UVMap")
    use_bake_image: BoolProperty()
    bake_vector_space: EnumProperty(items=_choices('WORLD', 'OBJECT', 'TANGENT'), default='OBJECT')

    # How a Vector channel turns directions from the shader's space to the one it is painted in, and back.
    normalize_input: BoolProperty()
    use_space_transform_input: BoolProperty(default=True)
    use_space_transform_output: BoolProperty()
    disable_output_transform: BoolProperty(default=True)
    default_value: EnumProperty(items=_choices('NONE', 'NORMAL', 'WORLD_POSITION', 'OBJECT_POSITION'))
    vector_type: EnumProperty(items=_choices('POINT', 'VECTOR', 'NORMAL'), default='VECTOR')
    input_vector_space: EnumProperty(items=_choices('WORLD', 'OBJECT'))
    vector_space: EnumProperty(items=_choices('WORLD', 'OBJECT', 'TANGENT'), default='OBJECT')
    output_vector_space: EnumProperty(items=_choices('WORLD', 'OBJECT', 'TANGENT'))
    tangent_uv_map: StringProperty(default="UVMap")


class PaintSystem2Group(PropertyGroup):
    node_tree: PointerProperty(type=bpy.types.NodeTree)
    channels: CollectionProperty(type=PaintSystem2Channel)
    active_index: IntProperty()


class PaintSystem2Material(PropertyGroup):
    groups: CollectionProperty(type=PaintSystem2Group)
    active_index: IntProperty()
    preview_channel: BoolProperty()
    original_node_name: StringProperty()
    original_socket_name: StringProperty()
    original_view_transform: StringProperty()


_classes = (
    PaintSystem2Action, PaintSystem2Layer, PaintSystem2Channel, PaintSystem2Group, PaintSystem2Material)


def register():
    for cls in _classes:
        bpy.utils.register_class(cls)
    setattr(bpy.types.Material, NAME, PointerProperty(type=PaintSystem2Material))


def unregister():
    delattr(bpy.types.Material, NAME)
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)


def groups_of(material):
    """The Paint System 2 groups in a material that can be changed."""
    if material is None or material.library is not None or not material.is_property_set(NAME):
        return ()
    return material.ps_mat_data.groups


def forget(material):
    """Remove the data of Paint System 2 from a material."""
    material.property_unset(NAME)
    if NAME in material:  # Blender 5 keeps a second copy among the custom properties
        del material[NAME]
