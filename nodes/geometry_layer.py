from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .plan import LayerColor, Output

KINDS = [
    ('NORMAL', "Normal", "The direction that the surface faces"),
    ('POSITION', "Position", "The place of each point on the surface"),
    ('AMBIENT_OCCLUSION', "Ambient Occlusion", "Dark where other surfaces are close, such as in corners"),
    ('BACKFACING', "Backfacing", "White on the back of faces and black on the front"),
]
SPACES = [
    ('WORLD', "World", "Measure from the center of the scene"),
    ('OBJECT', "Object", "Measure from the object, so the colors move with it"),
]
SETTINGS = {
    'NORMAL': ("space", "flat", "normalize"),
    'POSITION': ("space",),
    'AMBIENT_OCCLUSION': ("color", "distance", "samples", "inside", "only_local"),
    'BACKFACING': (),
}


class PaintSystemGeometryLayerNode(LayerNode, Node):
    """A layer with colors from the shape of the mesh"""
    bl_idname = "PaintSystemGeometryLayerNode"
    bl_label = "Geometry"

    geometry: EnumProperty(name="Geometry", items=KINDS, update=notify_owner)
    space: EnumProperty(name="Space", items=SPACES, update=notify_owner)
    flat: BoolProperty(
        name="Flat Faces", description="Use the direction of each face, without smooth shading",
        update=notify_owner)
    normalize: BoolProperty(
        name="Normalize", description="Fit directions from -1 to 1 in the range of a color, as in a normal map",
        update=notify_owner)
    color: FloatVectorProperty(
        name="Color", description="Where no other surface is close", subtype='COLOR', size=4, min=0.0, max=1.0,
        default=(1.0, 1.0, 1.0, 1.0), update=notify_owner)
    distance: FloatProperty(
        name="Distance", description="How far to look for other surfaces", subtype='DISTANCE', min=0.0, default=1.0,
        update=notify_owner)
    samples: IntProperty(
        name="Samples", description="More samples give less noise", min=1, max=128, default=16, update=notify_owner)
    inside: BoolProperty(name="Inside", description="Look into the mesh instead of out of it", update=notify_owner)
    only_local: BoolProperty(
        name="Only Local", description="Look only for surfaces of the object itself", update=notify_owner)

    def draw_content(self, context, layout):
        column = layout.column()
        column.prop(self, "geometry", text="")
        for name in SETTINGS[self.geometry]:
            column.prop(self, name)

    def add_shader_nodes(self, plan, key, location):
        if self.geometry == 'AMBIENT_OCCLUSION':
            occlusion = plan.add_node(
                f"{key}/occlusion", "ShaderNodeAmbientOcclusion",
                properties={"samples": self.samples, "inside": self.inside, "only_local": self.only_local},
                inputs={"Color": tuple(self.color), "Distance": self.distance}, location=location)
            return LayerColor(Output(occlusion, "Color"), 1.0)
        x, y = location
        geometry = plan.add_node(f"{key}/geometry", "ShaderNodeNewGeometry", location=(x - 400.0, y - 200.0))
        if self.geometry == 'BACKFACING':
            return LayerColor(Output(geometry, "Backfacing"), 1.0)
        if self.geometry == 'POSITION':
            vector = self._in_space(plan, key, Output(geometry, "Position"), 'POINT', location)
        else:
            normal = Output(geometry, "True Normal" if self.flat else "Normal")
            vector = self._in_space(plan, key, normal, 'NORMAL', location)
            if self.normalize:
                vector = Output(plan.add_node(
                    f"{key}/normalize", "ShaderNodeVectorMath", properties={"operation": 'MULTIPLY_ADD'},
                    inputs={"Vector": vector, "Vector_001": (0.5, 0.5, 0.5), "Vector_002": (0.5, 0.5, 0.5)},
                    location=location), "Vector")
        return LayerColor(vector, 1.0)

    def _in_space(self, plan, key, vector, vector_type, location):
        if self.space == 'WORLD':
            return vector
        x, y = location
        return Output(plan.add_node(
            f"{key}/space", "ShaderNodeVectorTransform",
            properties={"vector_type": vector_type, "convert_from": 'WORLD', "convert_to": 'OBJECT'},
            inputs={"Vector": vector}, location=(x - 200.0, y - 200.0)), "Vector")


classes = (PaintSystemGeometryLayerNode,)
