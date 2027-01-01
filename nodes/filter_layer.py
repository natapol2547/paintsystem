from math import pi, radians

from bpy.props import EnumProperty, FloatProperty, IntProperty, PointerProperty
from bpy.types import Node

from .changes import notify_owner
from .channel import PaintSystemBake
from .common import LayerNode
from .plan import LayerColor, Output, add_image, add_uv_map

FILTERS = [
    ('BLUR', "Blur", "Soften the layers below"),
    ('SHARPEN', "Sharpen", "Make edges in the layers below stand out"),
    ('STROKES', "Brush Strokes", "Paint the layers below again with strokes of a brush"),
    ('OIL', "Oil Paint", "Turn the layers below into dabs of paint that follow their edges"),
]
SETTINGS = {
    'BLUR': ("radius",),
    'SHARPEN': ("amount", "sharpen_radius"),
    'STROKES': ("brush", "stroke_size", "stroke_steps", "stroke_turn", "stroke_lightness", "seed"),
    'OIL': ("oil_radius", "oil_sharpness"),
}
BRUSHES = [
    ('GOUACHE', "Gouache", "Short strokes, straight and curved"),
    ('MIXED', "Mixed", "Wide strokes of gouache, oil and watercolor"),
]
SIZES = [
    ('LAYERS', "Like the Layers", "As large as the largest image below the filter"),
    *((str(size), str(size), f"{size} x {size} pixels") for size in (512, 1024, 2048, 4096, 8192)),
]


class PaintSystemFilterLayerNode(LayerNode, Node):
    """Changes the layers below it in a way that needs more than one point at a time.

    Shader nodes can't do that, so the layer shows an image that is made from the layers below.
    """
    bl_idname = "PaintSystemFilterLayerNode"
    bl_label = "Filter"

    can_be_linked = False

    filter: EnumProperty(name="Filter", items=FILTERS, update=notify_owner)
    radius: FloatProperty(
        name="Radius", description="In pixels of the result", min=0.1, max=500.0, soft_max=100.0, default=8.0,
        update=notify_owner)
    amount: FloatProperty(name="Amount", min=0.0, max=10.0, soft_max=3.0, default=1.0, update=notify_owner)
    sharpen_radius: FloatProperty(
        name="Radius", description="How wide the edges are, in pixels of the result", min=0.1, max=100.0,
        soft_max=20.0, default=2.0, update=notify_owner)
    brush: EnumProperty(name="Brush", items=BRUSHES, update=notify_owner)
    stroke_size: FloatProperty(
        name="Stroke Size", description="Length of the largest strokes, compared to the side of the texture",
        subtype='PERCENTAGE', min=1.0, max=100.0, soft_max=30.0, default=12.0, update=notify_owner)
    stroke_steps: IntProperty(
        name="Steps", description="How many times to paint, each time with strokes that are half as long. The later ones "
        "only go where there is detail", min=1, max=5, default=4, update=notify_owner)
    stroke_turn: FloatProperty(
        name="Random Turn", description="How far strokes turn away from the edges that they follow", subtype='ANGLE',
        min=0.0, max=pi, default=radians(15.0), update=notify_owner)
    stroke_lightness: FloatProperty(
        name="Random Lightness", description="How much lighter or darker strokes are than the layers below",
        subtype='FACTOR', min=0.0, max=1.0, default=0.1, update=notify_owner)
    seed: IntProperty(name="Seed", description="Spread the strokes in another way", min=0, update=notify_owner)
    oil_radius: FloatProperty(
        name="Radius", description="How large the dabs are, in pixels of the result", min=1.0, max=200.0, soft_max=40.0,
        default=12.0, update=notify_owner)
    oil_sharpness: FloatProperty(
        name="Sharpness", description="How clear the edges of the dabs are", min=0.0, max=20.0, default=8.0,
        update=notify_owner)
    size: EnumProperty(name="Size", items=SIZES, update=notify_owner)
    result: PointerProperty(type=PaintSystemBake)

    def init(self, context):
        super().init(context)
        self.result.auto_update = True

    def is_adjustment(self):
        return True

    def draw_content(self, context, layout):
        column = layout.column(align=True)
        column.prop(self, "filter", text="")
        for name in SETTINGS[self.filter]:
            column.prop(self, name)
        layout.prop(self, "size")
        row = layout.row(align=True)
        row.operator("paint_system.update_filter", text="Update", icon='FILE_REFRESH').layer = self.name
        row.prop(self.result, "auto_update", toggle=True)

    def add_shader_nodes(self, plan, key, location):
        if self.result.image is None or not self.result.fingerprint:  # not made yet
            return None
        vector = add_uv_map(plan, key, self.result.uv_map, location)
        texture = add_image(plan, key, self.result.image, vector, location)
        return LayerColor(Output(texture, "Color"), Output(texture, "Alpha"))


classes = (PaintSystemFilterLayerNode,)
