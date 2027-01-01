"""How a layer lies on the surface: along a UV map, placed by an object, or projected from a view."""
from typing import Any, NamedTuple

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, PointerProperty, StringProperty
from mathutils import Matrix, Vector

from .changes import notify_owner
from .common import draw_uv_map
from .plan import ObjectRotation, Output, add_uv_map

# Blender saves the position in this list, so add new ones at the end.
COORDINATES = [
    ('UV', "UV", "Follow a UV map"),
    ('Object', "Object", "Follow the position and size of an object"),
    ('Generated', "Generated", "Fit the bounds of the mesh"),
    ('Camera', "Camera", "Face the camera"),
    ('Window', "Window", "Cover the whole view"),
    ('Reflection', "Reflection", "Follow reflections on the surface"),
    ('Position', "Position", "Follow the place in the scene"),
    ('Normal', "Normal", "Follow the direction that the surface faces, seen from an object"),
    ('Decal', "Decal", "Show only inside a box, like a sticker that you can move over the surface"),
    ('Projection', "Projection", "Throw it onto the surface from a view, like a projector"),
]
PLACED_BY_OBJECT = {'Object', 'Normal', 'Decal'}
ENDS_AT_IMAGE = {'Decal', 'Projection'}
MAPPING = {"mapping_location": (0.0,) * 3, "mapping_rotation": (0.0,) * 3, "mapping_scale": (1.0,) * 3}
GRAZING = 0.1  # a projection fades out on faces that it only grazes, up to this cosine of the angle


class Placement(NamedTuple):
    """Where each point of the surface is on the layer. The mask, if there is one, is 0 where the layer ends."""
    vector: Any
    mask: Any = None


def _identity():
    return [value for row in Matrix.Identity(4) for value in row]


class HasCoordinates:
    """Mixin for layers that lie on the surface in one of several ways."""
    coordinates: EnumProperty(name="Coordinates", items=COORDINATES, update=notify_owner)
    uv_map: StringProperty(
        name="UV Map", description="Empty uses the UV map marked for rendering", update=notify_owner)
    object: PointerProperty(
        name="Object", description="Empty uses the painted object itself", type=bpy.types.Object,
        update=notify_owner)
    # The view that a projection comes from, as the rows of two matrices. The first turns the space of the
    # object into that of the view, the second turns that into the place on the image.
    projection_view: FloatVectorProperty(size=16, default=_identity(), update=notify_owner)
    projection_window: FloatVectorProperty(size=16, default=_identity(), update=notify_owner)

    # The same as on a Mapping node.
    mapping_location: FloatVectorProperty(
        name="Location", subtype='XYZ', precision=3, default=MAPPING["mapping_location"], update=notify_owner)
    mapping_rotation: FloatVectorProperty(
        name="Rotation", subtype='EULER', precision=3, default=MAPPING["mapping_rotation"], update=notify_owner)
    mapping_scale: FloatVectorProperty(
        name="Scale", description="Above 1, the layer gets smaller and repeats", subtype='XYZ', precision=3,
        default=MAPPING["mapping_scale"], update=notify_owner)

    show_mapping: BoolProperty(name="Mapping", description="Show how the layer is placed")

    def has_mapping(self):
        return True

    def is_mapped(self):
        """Whether the layer is moved, turned or scaled on its coordinates."""
        return any(tuple(getattr(self, name)) != default for name, default in MAPPING.items())

    def follows_uv_map(self):
        """Whether the layer lies on the surface just like its UV map, which is all that the brush can paint on."""
        return self.coordinates == 'UV' and not self.is_mapped()

    def draw_mapping(self, context, layout):
        """Draw where the coordinates come from, and how the layer is moved on them."""
        layout.use_property_split = True
        layout.use_property_decorate = False
        self._draw_source(context, layout.column(align=True))
        for name in MAPPING:
            layout.column(align=True).prop(self, name)
        if self.is_mapped():
            layout.operator("paint_system.reset_mapping", icon='LOOP_BACK')

    def _draw_source(self, context, column):
        if self.coordinates == 'UV':
            draw_uv_map(self, context, column)
        elif self.coordinates in PLACED_BY_OBJECT:
            row = column.row(align=True)
            row.prop(self, "object", text="")
            if self.object is None:
                row.operator("paint_system.add_guide", text="", icon='ADD')
            else:
                row.operator("paint_system.select_guide", text="", icon='RESTRICT_SELECT_OFF')
        elif self.coordinates == 'Projection':
            row = column.row(align=True)
            row.operator("paint_system.set_projection")
            row.operator("paint_system.view_projection", text="", icon='HIDE_OFF')

    def projection(self):
        """The matrices of the projection: from the object to the view, and from there to the image."""
        return tuple(
            Matrix([values[start:start + 4] for start in range(0, 16, 4)])
            for values in (self.projection_view, self.projection_window))

    def add_placement(self, plan, key, location):
        nodes = _Nodes(plan, f"{key}/coordinates", location)
        match self.coordinates:
            case 'UV':
                vector = add_uv_map(plan, key, self.uv_map, location)
            case 'Position':
                vector = nodes.add("position", "ShaderNodeNewGeometry", "Position")
            case 'Normal' if self.object is not None:
                vector = nodes.add(
                    "turned", "ShaderNodeVectorRotate", "Vector",
                    {"Vector": nodes.add("normal", "ShaderNodeNewGeometry", "Normal"),
                     "Rotation": ObjectRotation(self.object)},
                    rotation_type='EULER_XYZ', invert=True)
            case 'Decal':
                # Its box is 1 wide, high and deep, with the object in the middle.
                vector = self._map(nodes, nodes.vector(
                    "corner", 'ADD', nodes.coordinates('Object', self.object), (0.5, 0.5, 0.5)))
                return Placement(vector, nodes.is_inside(vector))
            case 'Projection':
                return self._add_projection(nodes)
            case _:
                vector = nodes.coordinates(self.coordinates, self.object if self.coordinates == 'Object' else None)
        return Placement(self._map(nodes, vector))

    def _map(self, nodes, vector):
        if not self.is_mapped():
            return vector
        return nodes.add("mapping", "ShaderNodeMapping", "Vector", {
            "Vector": vector, "Location": tuple(self.mapping_location), "Rotation": tuple(self.mapping_rotation),
            "Scale": tuple(self.mapping_scale)})

    def _add_projection(self, nodes):
        view, window = self.projection()
        projection = window @ view
        # The viewer in the space of the object. Far away, as in an orthographic view, w is 0 and this is a direction.
        viewer = projection.inverted_safe() @ Vector((0.0, 0.0, -1.0, 0.0))
        viewer /= max(map(abs, viewer)) or 1.0

        point = nodes.coordinates('Object')
        parts = nodes.add("parts", "ShaderNodeSeparateXYZ", "X", {"Vector": point}).node
        # The place on the image, with w in place of the depth, which is not needed.
        place = tuple(projection[row][3] for row in (0, 1, 3))
        for column, axis in enumerate("XYZ"):
            factor = Output(parts, axis)
            place = nodes.vector(
                axis.lower(), 'MULTIPLY_ADD', factor, tuple(projection[row][column] for row in (0, 1, 3)), place)
        w = Output(nodes.add("w", "ShaderNodeSeparateXYZ", "Z", {"Vector": place}).node, "Z")
        vector = self._map(nodes, nodes.vector("divided", 'DIVIDE', place, w))
        flat = nodes.vector("flat", 'MULTIPLY', vector, (1.0, 1.0, 0.0))

        to_viewer = nodes.vector("to_viewer", 'MULTIPLY_ADD', point, (-viewer.w,) * 3, tuple(viewer.xyz))
        facing = nodes.vector(
            "facing", 'DOT_PRODUCT', nodes.vector("direction", 'NORMALIZE', to_viewer), nodes.coordinates('Normal'),
            output="Value")
        lit = nodes.math("lit", 'DIVIDE', facing, GRAZING, use_clamp=True)
        in_front = nodes.math("in_front", 'GREATER_THAN', w, 0.0)
        mask = nodes.math("mask", 'MULTIPLY', nodes.math("visible", 'MULTIPLY', lit, in_front), nodes.is_inside(flat))
        return Placement(flat, mask)


def add_mask(plan, key, alpha, mask, location):
    """The alpha of a layer that ends where its mask is 0."""
    if mask is None:
        return alpha
    x, y = location
    return Output(plan.add_node(
        f"{key}/placed", "ShaderNodeMath", properties={"operation": 'MULTIPLY'},
        inputs={"Value": alpha, "Value_001": mask}, location=(x + 280.0, y - 200.0)), "Value")


class _Nodes:
    """Adds small nodes to a plan, in columns to the left of a layer."""

    def __init__(self, plan, key, location):
        self.plan = plan
        self.key = key
        self.location = location
        self.count = 0

    def add(self, name, idname, output, inputs=None, **properties):
        x, y = self.location
        place = x - 1400.0 + 170.0 * (self.count % 8), y - 300.0 - 180.0 * (self.count // 8)
        self.count += 1
        return Output(self.plan.add_node(
            f"{self.key}/{name}", idname, properties=properties, inputs=inputs, location=place), output)

    def coordinates(self, output, obj=None):
        return self.add(output.lower(), "ShaderNodeTexCoord", output, object=obj)

    def vector(self, name, operation, *values, output="Vector"):
        inputs = dict(zip(("Vector", "Vector_001", "Vector_002"), values))
        return self.add(name, "ShaderNodeVectorMath", output, inputs, operation=operation)

    def math(self, name, operation, *values, use_clamp=False):
        inputs = dict(zip(("Value", "Value_001"), values))
        return self.add(name, "ShaderNodeMath", "Value", inputs, operation=operation, use_clamp=use_clamp)

    def is_inside(self, vector):
        """1 where every part of the vector is from 0 to 1, and 0 elsewhere."""
        cell = self.vector("cell", 'FLOOR', vector)
        return self.math("inside", 'LESS_THAN', self.vector("outside", 'LENGTH', cell, output="Value"), 0.5)
