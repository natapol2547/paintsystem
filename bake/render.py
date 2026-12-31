"""Renders one output of a material into an image, with Cycles."""
from contextlib import contextmanager

import bpy


def render_socket(objects, material, socket, image, uv_map):
    """Bake what `socket`, an output of a node in `material`, gives each point of the UV map.

    This happens in a scene of its own with copies of the objects and the material, so the mode, the
    selection, the render settings and the material of the artist are never touched.
    """
    with _bake_material(material, socket, image) as bake_material, _bake_scene() as scene:
        copies = [_add_copy(scene, obj, material, bake_material) for obj in objects]
        try:
            _bake(scene, copies, image, uv_map)
        finally:
            for copy in copies:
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


@contextmanager
def _bake_scene():
    device = bpy.context.scene.cycles.device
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
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    nodes.active = target
    try:
        yield copy
    finally:
        bpy.data.materials.remove(copy)


def _add_copy(scene, obj, material, bake_material):
    copy = obj.copy()
    copy.hide_render = copy.hide_viewport = False
    scene.collection.objects.link(copy)
    for slot, original in zip(copy.material_slots, obj.material_slots):
        slot.link = 'OBJECT'
        slot.material = bake_material if original.material == material else None
    copy.select_set(True, view_layer=scene.view_layers[0])
    return copy
