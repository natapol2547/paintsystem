"""Makes the images of filter layers from the layers below them."""
import hashlib
from dataclasses import replace
from time import perf_counter
from typing import Any, NamedTuple

import bpy
import numpy as np

from ..bake.render import meshes_with, render_output, target
from ..compiler.build import Filtered, plan_filters
from ..compiler.read import data_blocks, depends_on_view, describe, read_group
from ..material import find
from ..nodes import changes
from ..nodes.channel import alpha_socket
from ..nodes.filter_layer import SETTINGS
from ..nodes.plan import LayerColor, Output
from ..stack import images
from ..stack.read import is_data
from . import borders, filters, flatten, passes, seams, strokes

DEFAULT_SIZE = (2048, 2048)  # without an image to go by


class Filter(NamedTuple):
    """A filter layer, with everything that its result is made from."""
    layer: Any
    channel: Any
    material: Any
    meshes: list
    stack: Filtered
    color: LayerColor  # of the layers below
    uv_maps: set  # the names of the UV map that the result lies along
    size: tuple
    fingerprint: str
    uses: set  # the images, objects and node groups in the layers below
    islands: str  # a fingerprint of the UV map


class _Picture(NamedTuple):
    """A layer that Cycles baked, so that the graphics card can blend it."""
    texture: Any
    fingerprint: str
    images: set
    seconds: float


_pictures = {}  # by tree, output, UV map and size
_seam_maps = {}  # by tree, UV map and size, with the fingerprint of the islands


def read(channel):
    """The filter layers of a channel that show something, with the lowest first."""
    tree = channel.id_data
    materials = find.materials_using(tree)
    material = materials[0] if materials else None
    stack = plan_filters(channel, lambda plan: _add_base(plan, material, channel.name))
    meshes = meshes_with(materials)
    found, sizes = [], {}
    for name, color in stack.below.items():
        if color is None:
            continue
        layer = tree.nodes[name]
        plan = _plan_below(stack, color)
        uses = data_blocks(plan)
        uv_maps = _uv_maps(layer.result.uv_map, meshes)
        size = sizes[layer.result.image] = _full_size(layer, plan, uses, uv_maps, sizes)
        islands = _fingerprint([
            (borders.fingerprint(mesh, _uv_map_of(mesh, layer.result.uv_map)), _slots(mesh, materials))
            for mesh in meshes])
        settings = [layer.filter, *(getattr(layer, setting) for setting in SETTINGS[layer.filter])]
        found.append(Filter(
            layer, channel, material, meshes, stack, color, uv_maps, size,
            _fingerprint(plan, tuple(color), settings, layer.result.uv_map, size, islands, _places(uses, meshes)),
            uses, islands))
    return found


def make(filter, size, bakes):
    """Make the result of a filter in a size. Returns False if that first needs a bake, which only `bakes` allows."""
    pictures = {}
    for output in _missing(filter):
        picture = _pictures.get(_picture_key(filter, output))
        if bakes and (picture is None or picture.fingerprint != _picture_fingerprint(filter, output)):
            picture = _pictures[_picture_key(filter, output)] = _bake(filter, output)
            _forget_unused(filter.channel.id_data)
        if picture is None:
            return False
        pictures[output] = flatten.Picture(picture.texture)
    below = flatten.flatten(filter.stack.plan, filter.color, filter.uv_maps, size, pictures)
    made = filters.apply(filter.layer, below, filter.size, is_data(filter.channel), _seam_map(filter))
    _store(filter, size, filters.stored(made, is_data(filter.channel)))
    return True


def bake_seconds(filter):
    """How long Cycles needs before the result is up to date. None if it has to bake something for the first time."""
    seconds = 0.0
    for output in _missing(filter):
        picture = _pictures.get(_picture_key(filter, output))
        if picture is None:
            return None
        if picture.fingerprint != _picture_fingerprint(filter, output):
            seconds += picture.seconds
    return seconds


def waits_for_mesh(filter):
    """Whether a UV map has to be read that is being edited."""
    return not has_seam_map(filter) and any(mesh.data.is_editmode for mesh in filter.meshes)


def follows_camera(filter):
    """Whether something below looks different from every side. In the result, it stands still."""
    return depends_on_view(_plan_below(filter.stack, filter.color))


def forget_pictures(filter):
    """Bake the layers that need Cycles again the next time."""
    for output in _missing(filter):
        _pictures.pop(_picture_key(filter, output), None)


def forget_painted(painted):
    """Bake the layers again that show one of these images."""
    for key, picture in list(_pictures.items()):
        if picture.images & painted:
            _pictures[key] = picture._replace(fingerprint="")


def clear():
    _pictures.clear()
    _seam_maps.clear()
    borders.clear()
    strokes.clear()


def _plan_below(stack, color):
    return stack.plan.part(*(part.node for part in color if isinstance(part, Output)))


def _add_base(plan, material, channel_name):
    """Copy the nodes behind the Base layer from the material into a plan. Returns what they show."""
    group = find.group_node(material)
    if group is None or channel_name not in group.inputs:
        return None
    shader = read_group(material.node_tree)

    def add(name, default):
        source = shader.links.get((group.name, name))
        if source is None:
            return shader.nodes[group.name].values.get(name, default)
        part = shader.part(source.node)
        plan.nodes.update({_base_key(key): replace(node, key=_base_key(key)) for key, node in part.nodes.items()})
        plan.links.update({
            (_base_key(key), socket): _base_output(output) for (key, socket), output in part.links.items()})
        return _base_output(source)

    return LayerColor(add(channel_name, (0.0,) * 4), add(alpha_socket(channel_name), 1.0))


def _base_key(key):
    return f"base/{key}"


def _base_output(output):
    return Output(_base_key(output.node), output.socket)


def _full_size(layer, plan, uses, uv_maps, sizes):
    """The size that the artist chose, or that of the largest image below.

    Images that are placed in another way, such as decals, only make the result larger than usual, never smaller.
    `sizes` has the full sizes of the filters below, which can be at a preview size.
    """
    if layer.size != 'LAYERS':
        return int(layer.size), int(layer.size)
    found = {image: sizes.get(image, tuple(image.size)) for image in uses if isinstance(image, bpy.types.Image)}
    found = {image: size for image, size in found.items() if all(size)}
    along = [found[image] for image in flatten.images_along(plan, uv_maps) if image in found]
    return max(along or [DEFAULT_SIZE, *found.values()], key=lambda size: size[0] * size[1])


def _seam_map(filter):
    """Where the surface goes on behind the seams. One in full size also does for the previews."""
    if not has_seam_map(filter):
        materials = find.materials_using(filter.channel.id_data)
        name = filter.layer.result.uv_map
        found = [
            borders.find(mesh, _uv_map_of(mesh, name), _slots(mesh, materials), filter.size) for mesh in filter.meshes]
        islands = borders.Islands(*map(np.concatenate, zip(borders.NOTHING, *found)))
        _seam_maps[_seam_key(filter)] = filter.islands, seams.draw(islands, filter.size)
        strokes.forget_places()
    return _seam_maps[_seam_key(filter)][1]


def has_seam_map(filter):
    return _seam_maps.get(_seam_key(filter), ("",))[0] == filter.islands


def _seam_key(filter):
    return filter.channel.id_data.session_uid, filter.layer.result.uv_map, filter.size


def _slots(mesh, materials):
    return [index for index, slot in enumerate(mesh.material_slots) if slot.material in materials]


def _uv_map_of(mesh, name):
    return name or _marked_uv_map(mesh)


def _uv_maps(name, meshes):
    """The names of a UV map. The one that is marked for rendering also goes by an empty name."""
    marked = {_marked_uv_map(mesh) for mesh in meshes}
    return {name, "", *marked} if len(marked) == 1 and name in {"", *marked} else {name}


def _marked_uv_map(mesh):
    return next((uv_map.name for uv_map in mesh.data.uv_layers if uv_map.active_render), "")


def _places(uses, meshes):
    """Where the objects that place layers are, as seen from each mesh."""
    objects = sorted((used for used in uses if isinstance(used, bpy.types.Object)), key=lambda obj: obj.name_full)
    return [
        [tuple(tuple(row) for row in mesh.matrix_world.inverted_safe() @ obj.matrix_world) for mesh in meshes]
        for obj in objects]


def _fingerprint(*values):
    return hashlib.md5(repr([describe(value) for value in values]).encode()).hexdigest()


def _picture_key(filter, output):
    return filter.channel.id_data.session_uid, output, filter.layer.result.uv_map, filter.size


def _picture_fingerprint(filter, output):
    plan = filter.stack.plan.part(output.node)
    return _fingerprint(plan, filter.islands, _places(data_blocks(plan), filter.meshes))


def _forget_unused(tree):
    """Free the pictures of a tree that no filter shows anymore, such as those in another size."""
    filters = [filter for channel in tree.channels for filter in read(channel)]
    used = {_picture_key(filter, output) for filter in filters for output in _missing(filter)}
    for key in [key for key in _pictures if key[0] == tree.session_uid and key not in used]:
        del _pictures[key]


def _missing(filter):
    return flatten.missing_pictures(filter.stack.plan, filter.color, filter.stack.contents, filter.uv_maps)


def _bake(filter, output):
    started = perf_counter()
    if filter.material is None:
        raise ValueError("No material uses these layers")
    # The group of the material gets the Base layer through its inputs.
    stack = plan_filters(filter.channel)
    source = dict(zip(filter.stack.base, stack.base)).get(output, output)
    uv_map = filter.layer.result.uv_map or next(map(_marked_uv_map, filter.meshes), "")
    faces = target(find.materials_using(filter.channel.id_data), uv_map)
    image = render_output(filter.material, stack.plan, source, filter.size, faces)
    try:
        pixels = images.read(image)
    finally:
        bpy.data.images.remove(image)
    pixels[..., :3] *= pixels[..., 3:]
    texture = filters.fill_gaps(passes.texture(pixels))
    plan = filter.stack.plan.part(output.node)
    used = {image.session_uid for image in data_blocks(plan) if isinstance(image, bpy.types.Image)}
    return _Picture(texture, _picture_fingerprint(filter, output), used, perf_counter() - started)


def _store(filter, size, pixels):
    """Write the pixels into the image of the layer, which the material shows."""
    result, tree = filter.layer.result, filter.channel.id_data
    with changes.caused_by('LATE'), changes.grouped():
        if result.image is None:
            result.image = images.new(
                f"{filter.material.name if filter.material is not None else tree.name} {filter.layer.label}", *size,
                is_data=is_data(filter.channel))
        elif tuple(result.image.size) != size:
            result.image.scale(*size)
        result.image.pixels.foreach_set(pixels)
        result.image.update()
        if not result.fingerprint:
            # The layer shows its image from now on.
            result.fingerprint = filter.fingerprint
            changes.notify(tree)
