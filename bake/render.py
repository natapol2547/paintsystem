"""Renders layers into an image, with Cycles."""
from contextlib import contextmanager
from typing import NamedTuple

import bpy

from ..material import find
from ..nodes.channel_output import alpha_socket
from ..stack import images
from ..stack.read import is_data


FORGETS_STROKES = bpy.app.version < (5, 2, 0)


class Target(NamedTuple):
    """The faces to bake: those of the objects that show one of the materials."""
    objects: list
    materials: list
    uv_map: str


def target(materials, uv_map):
    """Every mesh that shows one of the materials and has the UV map."""
    objects = [
        obj for obj in bpy.data.objects
        if obj.type == 'MESH' and obj.users_scene and uv_map in obj.data.uv_layers
        and any(slot.material in materials for slot in obj.material_slots if slot.material is not None)]
    if not objects:
        raise ValueError(f'No mesh with this material has a UV map called "{uv_map}"')
    return Target(objects, materials, uv_map)


def render_channel(material, channel, size, target):
    """A new image of what the layers of a channel look like in a material."""
    group = find.group_node(material)
    image = images.new(f"{material.name} {channel.channel_name}", *size, is_data=is_data(channel))
    try:
        with _unsaved_strokes():
            _render_socket(material, group.outputs[channel.channel_name], image, target)
            if channel.use_alpha:
                _render_alpha(material, group.outputs[alpha_socket(channel.channel_name)], image, target)
        images.store(image)
    except RuntimeError:
        bpy.data.images.remove(image)
        raise
    return image


@contextmanager
def _unsaved_strokes():
    """Let Cycles see strokes on images from a file that are not saved yet.

    Before 5.2, it reads the file instead and Blender throws the strokes away, unless the image is packed.
    """
    painted = [
        (image, image.file_format) for image in bpy.data.images
        if FORGETS_STROKES and image.is_dirty and image.source == 'FILE' and image.packed_file is None]
    for image, _file_format in painted:
        image.pack()
        _mark_unsaved(image)
    try:
        yield
    finally:
        for image, file_format in painted:
            image.unpack(method='REMOVE')
            image.file_format = file_format  # packing makes it PNG or OpenEXR
            _mark_unsaved(image)


def _mark_unsaved(image):
    image.pixels[0] = image.pixels[0]


def _render_alpha(material, socket, image, target):
    alpha = images.new("Alpha", *image.size, is_data=True)
    try:
        _render_socket(material, socket, alpha, target)
        images.set_alpha(image, alpha)
    finally:
        bpy.data.images.remove(alpha)


def _render_socket(material, socket, image, target):
    """Bake what `socket`, an output of a node in `material`, gives each point of the target.

    This happens in a scene of its own with copies of the objects and the material, so the mode, the
    selection, the render settings and the material of the artist are never touched.
    """
    device = _device(material)
    with _bake_material(material, socket, image) as bake, _empty_material() as empty, _bake_scene(device) as scene:
        copies = [_add_copy(scene, obj, target.materials, bake, empty) for obj in target.objects]
        try:
            _bake(scene, copies, image, target.uv_map)
        finally:
            for copy, original in zip(copies, target.objects):
                _swap_names(copy, original)
                bpy.data.objects.remove(copy)


def _bake(scene, objects, image, uv_map):
    view_layer = scene.view_layers[0]
    view_layer.objects.active = objects[0]
    with bpy.context.temp_override(
            scene=scene, view_layer=view_layer, object=objects[0], active_object=objects[0],
            selected_objects=objects, selected_editable_objects=objects):
        bpy.ops.object.bake(
            type='EMIT', uv_layer=uv_map, margin=max(4, max(image.size) // 128), margin_type='EXTEND',
            use_clear=True, target='IMAGE_TEXTURES', save_mode='INTERNAL')


def _device(material):
    """The artist's choice, but the processor for nodes that trace rays.

    The first time a graphics card meets those, OptiX compiles for minutes and Blender looks frozen.
    """
    return 'CPU' if _traces_rays(material.node_tree) else bpy.context.scene.cycles.device


def _traces_rays(tree):
    return any(
        node.type in {'AMBIENT_OCCLUSION', 'BEVEL'}
        or node.type == 'GROUP' and node.node_tree is not None and _traces_rays(node.node_tree)
        for node in tree.nodes)


@contextmanager
def _bake_scene(device):
    scene = bpy.data.scenes.new("Paint System Bake")
    scene.render.engine = 'CYCLES'
    scene.cycles.device = device
    scene.cycles.samples = 1  # the first sample is in the middle of the pixel
    scene.cycles.use_denoising = False
    try:
        yield scene
    finally:
        bpy.data.scenes.remove(scene)


@contextmanager
def _bake_material(material, socket, image):
    """A copy of the material that glows in the color of `socket` and is set up to bake into `image`."""
    copy = material.copy()
    nodes, links = copy.node_tree.nodes, copy.node_tree.links
    emission = nodes.new("ShaderNodeEmission")
    output = nodes.new("ShaderNodeOutputMaterial")
    output.target = 'CYCLES'  # an output made for Cycles goes before the others
    output.is_active_output = True
    source = next(other for other in nodes[socket.node.name].outputs if other.identifier == socket.identifier)
    links.new(source, emission.inputs["Color"])
    links.new(emission.outputs[0], output.inputs["Surface"])
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    nodes.active = texture
    try:
        yield copy
    finally:
        bpy.data.materials.remove(copy)


@contextmanager
def _empty_material():
    """For the other slots. Without a material they would use the mesh's own, and Blender would bake over its image."""
    material = bpy.data.materials.new("Paint System Empty")
    try:
        yield material
    finally:
        bpy.data.materials.remove(material)


def _add_copy(scene, obj, materials, bake_material, empty):
    copy = obj.copy()
    copy.hide_render = copy.hide_viewport = False
    scene.collection.objects.link(copy)
    for slot, original in zip(copy.material_slots, obj.material_slots):
        slot.link = 'OBJECT'
        slot.material = bake_material if original.material in materials else empty
    copy.select_set(True, view_layer=scene.view_layers[0])
    _swap_names(copy, obj)
    return copy


def _swap_names(first, second):
    """Cycles makes the random number of an object from its name, so a copy only looks the same under that name."""
    if second.library is not None:
        return
    first_name, second_name = first.name, second.name
    second.name = ""
    first.name = second_name
    second.name = first_name
