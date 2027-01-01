"""Reads the layers of Paint System 2 as layers of this version.

A layer that this version can't show in the same way becomes a Node Group layer with the nodes it had.
"""
from typing import NamedTuple

from ..nodes.adjustment_layer import PaintSystemAdjustmentLayerNode
from ..nodes.attribute_layer import PaintSystemAttributeLayerNode
from ..nodes.folder import PASS_THROUGH, PaintSystemFolderNode
from ..nodes.geometry_layer import PaintSystemGeometryLayerNode
from ..nodes.image_layer import PaintSystemImageLayerNode
from ..nodes.node_group_layer import PaintSystemNodeGroupLayerNode
from ..nodes.random_color_layer import PaintSystemRandomColorLayerNode
from ..nodes.solid_color_layer import PaintSystemSolidColorLayerNode
from . import node_groups, placement
from .parts import Parts, source_of

_ADJUSTMENTS = {
    "ShaderNodeHueSaturation": ('HUE_SATURATION', {"hue": "Hue", "saturation": "Saturation", "value": "Value"}),
    "ShaderNodeBrightContrast": ('BRIGHTNESS_CONTRAST', {"brightness": "Bright", "contrast": "Contrast"}),
    "ShaderNodeGamma": ('GAMMA', {"gamma": "Gamma"}),
    "ShaderNodeInvert": ('INVERT', {}),
    "ShaderNodeRGBToBW": ('BLACK_AND_WHITE', {}),
}
_GEOMETRY = {
    ("ShaderNodeNewGeometry", "Normal"): {"geometry": 'NORMAL'},
    ("ShaderNodeNewGeometry", "True Normal"): {"geometry": 'NORMAL', "flat": True},
    ("ShaderNodeNewGeometry", "Position"): {"geometry": 'POSITION'},
    ("ShaderNodeNewGeometry", "Backfacing"): {"geometry": 'BACKFACING'},
    ("ShaderNodeTexCoord", "Normal"): {"geometry": 'NORMAL', "space": 'OBJECT'},
    ("ShaderNodeTexCoord", "Object"): {"geometry": 'POSITION', "space": 'OBJECT'},
}


class Converted(NamedTuple):
    idname: str
    settings: dict


def is_readable(layer):
    """Whether the nodes are like those of 2.1.19, which brought older ones up to date when it opened a file."""
    return {"mix_rgb", "pre_mix", "post_mix"} <= Parts(layer.node_tree).nodes.keys()


def read(layer, material, obj):
    """What a layer is in this version. `obj` is the object that uses the material, if there is only one."""
    parts = Parts(layer.node_tree)
    match layer.type:
        case 'FOLDER':
            found = Converted(PaintSystemFolderNode.bl_idname, {"expanded": layer.is_expanded})
        case 'IMAGE':
            found = _image(parts, layer, obj)
        case 'SOLID_COLOR':
            found = _solid_color(parts)
        case 'ATTRIBUTE':
            found = _attribute(parts)
        case 'ADJUSTMENT':
            found = _adjustment(parts)
        case 'GEOMETRY':
            found = _geometry(parts)
        case 'RANDOM':
            found = _random_color(parts, material)
        case _:
            found = None
    found = found or _node_group(parts, layer)
    found.settings.update(
        opacity=parts.nodes["pre_mix"].inputs["Opacity"].default_value, blend_mode=parts.nodes["mix_rgb"].blend_type,
        clip=layer.is_clip, lock=layer.lock_layer, mute=not layer.enabled)
    if layer.type == 'FOLDER' and layer.blend_mode == 1:
        found.settings["blend_mode"] = PASS_THROUGH
    return found


def _image(parts, layer, obj):
    texture = parts.nodes["source"]
    alpha = parts.alpha
    if placement.is_masked(parts):
        if texture.extension != 'CLIP':
            return None
        if alpha is not None and "alpha_multiply" in alpha.node.label:  # the mask of a decal or a projection
            alpha = source_of(alpha.node, "Value_001")
    if (parts.color, alpha) != (texture.outputs["Color"], texture.outputs["Alpha"]) or texture.projection != 'FLAT':
        return None
    place = placement.read(parts, obj)
    if place is None:
        return None
    return Converted(PaintSystemImageLayerNode.bl_idname, {
        **place, "image": texture.image, "interpolation": texture.interpolation, "extension": texture.extension,
        "lock_alpha": layer.lock_alpha})


def _solid_color(parts):
    color = parts.color.default_value[:3]
    if max(color) > 1.0:
        return None
    return Converted(PaintSystemSolidColorLayerNode.bl_idname, {"color": (*color, 1.0)})  # its alpha did nothing


def _attribute(parts):
    node = parts.nodes["source"]
    if (parts.color, parts.alpha) != (node.outputs["Color"], node.outputs["Alpha"]):
        return None
    return Converted(PaintSystemAttributeLayerNode.bl_idname, {
        "source": node.attribute_type, "attribute": node.attribute_name})


def _adjustment(parts):
    node = parts.nodes["source"]
    strength = parts.source("source", "Fac")
    if node.bl_idname not in _ADJUSTMENTS or strength is not None and strength.default_value != 1.0:
        return None
    adjustment, inputs = _ADJUSTMENTS[node.bl_idname]
    return Converted(PaintSystemAdjustmentLayerNode.bl_idname, {
        "adjustment": adjustment, **{name: node.inputs[socket].default_value for name, socket in inputs.items()}})


def _geometry(parts):
    normalize = parts.color.node.label == "normalize"
    output = source_of(parts.color.node, "Vector") if normalize else parts.color
    node = output.node
    if node.bl_idname == "ShaderNodeVectorTransform":
        return Converted(PaintSystemAdjustmentLayerNode.bl_idname, {
            "adjustment": 'VECTOR_TRANSFORM', "vector_type": node.vector_type, "convert_from": node.convert_from,
            "convert_to": node.convert_to})
    if node.bl_idname == "ShaderNodeAmbientOcclusion":
        return Converted(PaintSystemGeometryLayerNode.bl_idname, {
            "geometry": 'AMBIENT_OCCLUSION', "color": node.inputs["Color"].default_value[:],
            "distance": node.inputs["Distance"].default_value, "samples": node.samples, "inside": node.inside,
            "only_local": node.only_local})
    return Converted(PaintSystemGeometryLayerNode.bl_idname, {
        **_GEOMETRY[node.bl_idname, output.name], "normalize": normalize})


def _random_color(parts, material):
    def factor(name):
        return parts.nodes[name].inputs[1].default_value

    amounts = {
        "hue": 2.0 * factor("hue_multiply_add"), "saturation": factor("saturation_multiply_add"),
        "value": factor("value_multiply_add")}
    seed = factor("add_2") + material.pass_index
    color = parts.nodes["hue_saturation_value"].inputs["Color"].default_value[:]
    limits = PaintSystemRandomColorLayerNode.bl_rna.properties
    if (any(not limits[name].hard_min <= value <= limits[name].hard_max for name, value in amounts.items())
            or seed % 1.0 or max(color) > 1.0):
        return None
    return Converted(PaintSystemRandomColorLayerNode.bl_idname, {**amounts, "seed": int(seed), "color": color})


def _node_group(parts, layer):
    settings = {}
    group = None
    if "dot_product" in parts.nodes:
        settings = {"coordinates": 'Normal', "object": layer.empty_object}
        group = node_groups.make(layer, node_groups.after_light)
    elif layer.type == 'GRADIENT' and "tex_coord" in parts.nodes:
        settings = {"coordinates": 'Object', "object": parts.nodes["tex_coord"].object}
        group = node_groups.make(layer, node_groups.after("tex_coord", "Object"))
    elif "mapping" in parts.nodes and not placement.is_masked(parts):
        settings = placement.read(parts) or {}
        group = node_groups.make(layer, node_groups.after("mapping", "Vector")) if settings else None
    return Converted(PaintSystemNodeGroupLayerNode.bl_idname, {
        **settings, "node_group": group or node_groups.make(layer)})
