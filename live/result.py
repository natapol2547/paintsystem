"""Makes the images of filter layers, and of channels that are baked live, from the layers that they show."""
import hashlib
from dataclasses import replace
from time import perf_counter
from typing import Any, NamedTuple

import bpy
import numpy as np

from ..bake import outdated
from ..bake.render import margin, meshes_with, render_output, target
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


class Recipe(NamedTuple):
    """An image that follows the layers, with everything that it is made from."""
    owner: Any  # the filter layer, or the channel for its baked image
    result: Any
    channel: Any
    material: Any
    meshes: list
    stack: Filtered
    color: LayerColor  # of the layers that it is made from
    uv_maps: set  # the names of the UV map that the result lies along
    size: tuple
    fingerprint: str
    uses: set  # the images, objects and node groups in these layers
    islands: str  # a fingerprint of the UV map

    def is_bake(self):
        """Whether this is the baked image of the channel, not the result of a filter."""
        return self.owner == self.channel


class _Picture(NamedTuple):
    """A layer that Cycles baked, so that the graphics card can blend it."""
    texture: Any
    fingerprint: str
    images: set
    seconds: float


_pictures = {}  # by tree, output, UV map and size
_seam_maps = {}  # by tree, UV map and size, with the fingerprint of the islands


def read(channel):
    """The images that follow the layers of a channel, in the order to make them.

    First come those of the filters that show something, with the lowest first, and then the baked one.
    """
    tree = channel.id_data
    materials = find.materials_using(tree)
    material = materials[0] if materials else None
    stack = plan_filters(channel, lambda plan: _add_base(plan, material, channel.name))
    meshes = meshes_with(materials)
    sources = [(tree.nodes[name], color) for name, color in stack.below.items() if color is not None]
    if channel.bake.image is not None:
        sources.append((channel, stack.color if channel.use_alpha else stack.color._replace(alpha=1.0)))
    found, sizes = [], {}
    for owner, color in sources:
        is_bake = owner == channel
        result = channel.bake if is_bake else owner.result
        plan = _plan_of(stack, color)
        uses = data_blocks(plan)
        uv_maps = _uv_maps(result.uv_map, meshes)
        size = result.full_size() if is_bake else _full_size(owner, plan, uses, uv_maps, sizes)
        sizes[result.image] = size
        islands = _fingerprint([
            (borders.fingerprint(mesh, _uv_map_of(mesh, result.uv_map)), _slots(mesh, materials)) for mesh in meshes])
        settings = [] if is_bake else [owner.filter, *(getattr(owner, name) for name in SETTINGS[owner.filter])]
        fingerprint = _fingerprint(plan, tuple(color), settings, result.uv_map, size, islands, _places(uses, meshes))
        if is_bake:
            # The first part tells whether the image is outdated once it no longer follows the layers.
            fingerprint = f"{outdated.fingerprint(material, channel)}/{fingerprint}"
        found.append(Recipe(
            owner, result, channel, material, meshes, stack, color, uv_maps, size, fingerprint, uses, islands))
    return found


def make(recipe, size, bakes):
    """Make an image in a size. Returns False if that first needs a bake, which only `bakes` allows."""
    pictures = {}
    for output in _missing(recipe):
        picture = _pictures.get(_picture_key(recipe, output))
        if bakes and (picture is None or picture.fingerprint != _picture_fingerprint(recipe, output)):
            picture = _pictures[_picture_key(recipe, output)] = _bake(recipe, output)
            _forget_unused(recipe.channel.id_data)
        if picture is None:
            return False
        pictures[output] = flatten.Picture(picture.texture)
    made = flatten.flatten(recipe.stack.plan, recipe.color, recipe.uv_maps, size, pictures)
    if recipe.is_bake():
        made = filters.fill_margins(made, _seam_map(recipe), margin(recipe.size))
    else:
        made = filters.apply(recipe.owner, made, recipe.size, is_data(recipe.channel), _seam_map(recipe))
    _store(recipe, size, made)
    return True


def bake_seconds(recipe):
    """How long Cycles needs before the result is up to date. None if it has to bake something for the first time."""
    seconds = 0.0
    for output in _missing(recipe):
        picture = _pictures.get(_picture_key(recipe, output))
        if picture is None:
            return None
        if picture.fingerprint != _picture_fingerprint(recipe, output):
            seconds += picture.seconds
    return seconds


def waits_for_mesh(recipe):
    """Whether a UV map has to be read that is being edited."""
    return not has_seam_map(recipe) and any(mesh.data.is_editmode for mesh in recipe.meshes)


def follows_camera(recipe):
    """Whether a layer looks different from every side. In the image, it stands still."""
    return depends_on_view(_plan_of(recipe.stack, recipe.color))


def forget_pictures(recipe):
    """Bake the layers that need Cycles again the next time."""
    for output in _missing(recipe):
        _pictures.pop(_picture_key(recipe, output), None)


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


def _plan_of(stack, color):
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


def _seam_map(recipe):
    """Where the surface goes on behind the seams. One in full size also does for the previews."""
    if not has_seam_map(recipe):
        materials = find.materials_using(recipe.channel.id_data)
        name = recipe.result.uv_map
        found = [
            borders.find(mesh, _uv_map_of(mesh, name), _slots(mesh, materials), recipe.size) for mesh in recipe.meshes]
        islands = borders.Islands(*map(np.concatenate, zip(borders.NOTHING, *found)))
        _seam_maps[_seam_key(recipe)] = recipe.islands, seams.draw(islands, recipe.size)
        strokes.forget_places()
    return _seam_maps[_seam_key(recipe)][1]


def has_seam_map(recipe):
    return _seam_maps.get(_seam_key(recipe), ("",))[0] == recipe.islands


def _seam_key(recipe):
    return recipe.channel.id_data.session_uid, recipe.result.uv_map, recipe.size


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


def _picture_key(recipe, output):
    return recipe.channel.id_data.session_uid, output, recipe.result.uv_map, recipe.size


def _picture_fingerprint(recipe, output):
    plan = recipe.stack.plan.part(output.node)
    return _fingerprint(plan, recipe.islands, _places(data_blocks(plan), recipe.meshes))


def _forget_unused(tree):
    """Free the pictures of a tree that nothing shows anymore, such as those in another size."""
    recipes = [recipe for channel in tree.channels for recipe in read(channel)]
    used = {_picture_key(recipe, output) for recipe in recipes for output in _missing(recipe)}
    for key in [key for key in _pictures if key[0] == tree.session_uid and key not in used]:
        del _pictures[key]


def _missing(recipe):
    return flatten.missing_pictures(recipe.stack.plan, recipe.color, recipe.stack.contents, recipe.uv_maps)


def _bake(recipe, output):
    started = perf_counter()
    if recipe.material is None:
        raise ValueError("No material uses these layers")
    # The group of the material gets the Base layer through its inputs.
    stack = plan_filters(recipe.channel)
    source = dict(zip(recipe.stack.base, stack.base)).get(output, output)
    uv_map = recipe.result.uv_map or next(map(_marked_uv_map, recipe.meshes), "")
    faces = target(find.materials_using(recipe.channel.id_data), uv_map)
    image = render_output(recipe.material, stack.plan, source, recipe.size, faces)
    try:
        pixels = images.read(image)
    finally:
        bpy.data.images.remove(image)
    pixels[..., :3] *= pixels[..., 3:]
    texture = filters.fill_gaps(passes.texture(pixels))
    plan = recipe.stack.plan.part(output.node)
    used = {image.session_uid for image in data_blocks(plan) if isinstance(image, bpy.types.Image)}
    return _Picture(texture, _picture_fingerprint(recipe, output), used, perf_counter() - started)


def _store(recipe, size, made):
    """Write a texture into the image, which the material shows."""
    result, tree = recipe.result, recipe.channel.id_data
    with changes.caused_by('LATE'), changes.grouped():
        if result.image is None:
            result.image = images.new(
                f"{recipe.material.name if recipe.material is not None else tree.name} {recipe.owner.label}", *size,
                is_data=is_data(recipe.channel))
        elif tuple(result.image.size) != size:
            result.image.scale(*size)
        # Blender keeps images with more than 8 bits linear and multiplied by alpha, like the texture.
        result.image.pixels.foreach_set(
            passes.read(made) if result.image.is_float else filters.stored(made, is_data(recipe.channel)))
        result.image.update()
        if not result.fingerprint:
            # A filter layer shows its image from now on.
            result.fingerprint = recipe.fingerprint
            changes.notify(tree)
