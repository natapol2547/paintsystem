"""Merges layers into one image layer."""
from contextlib import contextmanager

import bpy

from ..material import find
from ..nodes import changes
from ..nodes.common import BELOW, MASK, RESULT
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..stack import edit, images
from ..stack.active import active_channel
from ..stack.read import (
    blend_mode_as_one, image_nodes, is_adjustment, is_base, is_filter, linked_node, row_of, top_slot)
from .render import render_channel, target

DEFAULT_SIZE = (2048, 2048)


def pair(channel, layer, direction):
    """The two layers to merge, top first."""
    if direction == 'UP':
        slot = row_of(channel, layer).slot
        if slot.name != BELOW:
            raise ValueError("There is no layer above to merge with")
        return [slot.node, layer]
    below = linked_node(layer.inputs[BELOW])
    if below is None:
        raise ValueError("There is no layer below to merge with")
    if is_base(below):
        raise ValueError("The Base layer comes from the material, so nothing can be merged into it")
    return [layer, below]


def _check(merged):
    bottom = merged[-1]
    if any(layer.mute for layer in merged):
        raise ValueError("Show the hidden layer first")
    if any(layer.lock for layer in merged):
        raise ValueError("One of the layers is locked")
    if is_adjustment(bottom):
        raise ValueError("An adjustment layer has no paint to merge into")
    if any(is_filter(layer) and not layer.clip for layer in merged):
        raise ValueError("A filter changes all the layers below it, so it can't be merged with one of them")
    if bottom.clip and not all(layer.clip for layer in merged):
        raise ValueError("Only one of the layers is clipped")
    if not merged[0].clip and len(merged) > 1 and _has_clipped_layers(merged[0]):
        raise ValueError("Merge the layers that are clipped to this one first")


def merge(material, merged, uv_map):
    """Replace adjacent layers, top first, with an image layer.

    It keeps the blend mode of the lowest one. Opacity, masks and the other blend modes become paint.
    """
    _check(merged)
    bottom = merged[-1]
    image = _render(material, merged, size_of(merged), uv_map)
    return edit.replace_layers(
        find.paint_system_tree(material), merged, PaintSystemImageLayerNode.bl_idname, bottom.label, image=image,
        uv_map=uv_map, blend_mode=blend_mode_as_one(bottom), clip=bottom.clip)


def convert(material, layer, size, uv_map):
    """Turn what a layer shows, or a folder with everything in it, into paint. Its blending and mask stay."""
    if is_filter(layer):
        if not layer.result.fingerprint:
            raise ValueError("The filter has not been made yet")
        image, uv_map = images.duplicate(layer.result.image), layer.result.uv_map
    else:
        image = _render(material, [layer], size, uv_map, only_content=True)
    return edit.convert_layer(
        find.paint_system_tree(material), layer, PaintSystemImageLayerNode.bl_idname, image=image, uv_map=uv_map,
        blend_mode=blend_mode_as_one(layer), opacity=layer.opacity, clip=layer.clip, mute=layer.mute)


def uv_map_of(merged):
    """The UV map of the lowest layer that names one, or an empty string."""
    return next((node.uv_map for node in reversed(image_nodes(merged)) if node.uv_map), "")


def _render(material, merged, size, uv_map, only_content=False):
    tree = find.paint_system_tree(material)
    channel = active_channel(tree)
    # Paint for other materials that share the layers has to be in the image too.
    faces = target(find.materials_using(tree), uv_map)
    with _material_with(tree, channel, merged, only_content) as (alone, shown):
        image = render_channel(alone, shown, size, faces)
    image.name = f"{material.name} {merged[-1].label}"
    return image


@contextmanager
def _material_with(tree, channel, merged, only_content):
    """A temporary material that shows only the given layers, over nothing, and its channel.

    With `only_content`, the lowest one has no mask and is fully visible.
    """
    copy = tree.copy()
    with changes.grouped():
        shown = copy.channels[channel.name]
        shown.use_bake = False
        shown.use_alpha = True
        copies = [copy.nodes[layer.name] for layer in merged]
        copy.links.new(copies[0].outputs[RESULT], top_slot(shown))
        bottom = copies[-1]
        for link in list(bottom.inputs[BELOW].links):
            copy.links.remove(link)
        if bottom.clip:
            for layer in copies:
                layer.clip = False
        bottom.blend_mode = 'MIX'
        if only_content:
            bottom.mute, bottom.opacity = False, 1.0
            for link in list(bottom.inputs[MASK].links):
                copy.links.remove(link)
        changes.notify(copy)
    material = bpy.data.materials.new("Paint System Merge")
    if not material.use_nodes:
        material.use_nodes = True
    material.node_tree.nodes.new("ShaderNodeGroup").node_tree = copy.shader_group
    try:
        yield material, shown
    finally:
        bpy.data.materials.remove(material)
        shader_group = copy.shader_group
        bpy.data.node_groups.remove(copy)
        bpy.data.node_groups.remove(shader_group)


def _has_clipped_layers(layer):
    return any(link.to_socket.name == BELOW and link.to_node.clip for link in layer.outputs[RESULT].links)


def size_of(merged):
    """The size of the largest image."""
    sizes = [tuple(node.image.size) for node in image_nodes(merged)]
    return max((size for size in sizes if all(size)), key=lambda size: size[0] * size[1], default=DEFAULT_SIZE)
