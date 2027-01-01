from bpy.props import EnumProperty, StringProperty
from bpy.types import Node

from .changes import notify_owner
from .common import LayerNode
from .plan import LayerColor, Output

SOURCES = [
    ('GEOMETRY', "Mesh", "A color attribute or another attribute of the mesh"),
    ('OBJECT', "Object", "A property of the object, or a custom property of it or its mesh"),
    ('INSTANCER', "Instancer", "The same, from the object or particle system that makes the copies"),
    ('VIEW_LAYER', "View Layer", "A custom property of the view layer, scene or world"),
]


class PaintSystemAttributeLayerNode(LayerNode, Node):
    """A layer with colors stored on the mesh or the object"""
    bl_idname = "PaintSystemAttributeLayerNode"
    bl_label = "Attribute"

    source: EnumProperty(name="Source", items=SOURCES, update=notify_owner)
    attribute: StringProperty(name="Attribute", description="Name of the attribute", update=notify_owner)

    def draw_content(self, context, layout):
        column = layout.column(align=True)
        column.prop(self, "source", text="")
        obj = context.object
        if self.source == 'GEOMETRY' and obj is not None and obj.type == 'MESH':
            column.prop_search(self, "attribute", obj.data, "attributes", text="", icon='GROUP_VCOL')
        else:
            column.prop(self, "attribute", text="")

    def add_shader_nodes(self, plan, key, location):
        attribute = plan.add_node(
            f"{key}/attribute", "ShaderNodeAttribute",
            properties={"attribute_type": self.source, "attribute_name": self.attribute}, location=location)
        return LayerColor(Output(attribute, "Color"), Output(attribute, "Alpha"))


classes = (PaintSystemAttributeLayerNode,)
