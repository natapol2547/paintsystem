"""Reads how a layer of Paint System 2 lay on the surface, as settings of a layer in this version."""
from math import isclose, radians, tan

from mathutils import Euler, Matrix, Vector

from .parts import source_of

_FALLOFF = radians(5.0)  # where projections faded out by default, which looks like what this version always does
_NEAR = 0.01  # where a projection starts, which changes nothing


class _Mapping:
    """The Mapping node of a layer, with the stretching that made up for the shape of an image before it."""

    def __init__(self, parts):
        node = parts.nodes["mapping"]
        self.location = Vector(node.inputs["Location"].default_value)
        self.rotation = node.inputs["Rotation"].default_value[:]
        self.scale = Vector(node.inputs["Scale"].default_value)
        self.turn = Euler(self.rotation).to_matrix()
        self.stretch = Vector.Fill(3, 1.0)
        self.source = source_of(node, "Vector")
        if self.source is not None and self.source.node.label == "multiply_vector":
            width, height = (socket.default_value for socket in parts.nodes["aspect_correct"].inputs)
            self.stretch = Vector((1.0, width / height, 1.0) if width > height else (height / width, 1.0, 1.0))
            self.source = source_of(self.source.node, "Vector_001")

    def is_upright(self):
        return self.turn[2][2] > 0.99999

    def move(self, offset):
        """Move the layer as if the coordinates had been moved before the mapping."""
        self.location += self.turn @ (self.scale * offset)

    def settings(self, **place):
        return {
            **place, "mapping_location": self.location[:], "mapping_rotation": self.rotation,
            "mapping_scale": self.scale[:]}


def read(parts, obj=None):
    """The settings of a layer that puts it in the same place, or None if there are none.

    Decals and projections also have a mask. `obj` is the object that they are on, if there is only one.
    """
    mapping = _Mapping(parts)
    if mapping.source is None:
        return None
    node = mapping.source.node
    if is_masked(parts):
        if node.bl_idname == "ShaderNodeTexCoord":
            return _decal(parts, mapping)
        return _projection(node, mapping, obj)
    mapping.scale *= mapping.stretch
    if node.bl_idname == "ShaderNodeUVMap":
        return mapping.settings(coordinates='UV', uv_map=node.uv_map)
    if node.bl_idname == "ShaderNodeNewGeometry":
        return mapping.settings(coordinates='Position')
    if node.bl_idname == "ShaderNodeTexCoord":
        return mapping.settings(coordinates=mapping.source.name, object=node.object)
    return None


def is_masked(parts):
    """Whether it is a decal or a projection, which have their origin in the middle of the image."""
    vector = parts.source("source", "Vector")
    return vector is not None and vector.node.label == "center_image"


def _decal(parts, mapping):
    mapping.scale *= mapping.stretch
    depth = float("inf")  # how far from the middle it shows
    if parts.alpha is not None and parts.alpha.node.label == "decal_alpha_multiply":
        depth = parts.nodes["decal_depth_clip"].inputs[2].default_value
    if depth != 0.5:
        if not mapping.is_upright() or depth <= 0.0:
            return None
        mapping.scale.z /= 2.0 * depth
        mapping.location.z /= 2.0 * depth
    middle = Vector((0.5, 0.5, 0.5))
    mapping.location += middle
    mapping.move(-middle)
    return mapping.settings(coordinates='Decal', object=mapping.source.node.object)


def _projection(node, mapping, obj):
    inputs = {socket.name: socket.default_value for socket in node.inputs}
    if "FOV" not in inputs or not inputs["Enable"] or not isclose(inputs["Falloff"], _FALLOFF, abs_tol=0.01):
        return None
    view = Matrix.LocRotScale(Vector(inputs["Vector"]), Euler(inputs["Rotation"]), None).inverted()
    if not inputs["Object Space"]:
        if obj is None:
            return None
        view = view @ obj.matrix_world
    zoom = 1.0 / (tan(inputs["FOV"] / 2.0) * inputs["Scale"])
    window = Matrix((
        (zoom * mapping.stretch.x, 0.0, 0.0, 0.0), (0.0, zoom * mapping.stretch.y, 0.0, 0.0),
        (0.0, 0.0, -1.0, -2.0 * _NEAR), (0.0, 0.0, -1.0, 0.0)))
    window = Matrix.Translation((0.5, 0.5, 0.0)) @ Matrix.Diagonal((0.5, 0.5, 1.0, 1.0)) @ window
    # On the image, the depth was half the zoom everywhere. Now it is 1.
    mapping.location += Vector((0.5, 0.5, 0.0))
    mapping.move(Vector((-0.5, -0.5, 0.5 * zoom - 1.0)))
    if mapping.is_upright():
        mapping.location.z = 0.0
    return mapping.settings(
        coordinates='Projection', projection_view=[value for row in view for value in row],
        projection_window=[value for row in window for value in row])
