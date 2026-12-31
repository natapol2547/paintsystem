from bpy.types import NodeSocket


class PaintSystemLayerSocket(NodeSocket):
    """Color and alpha travelling together from one layer to the next."""
    bl_idname = "PaintSystemLayerSocket"
    bl_label = "Layer"

    def draw(self, context, layout, node, text):
        layout.label(text=text)

    @classmethod
    def draw_color_simple(cls):
        return (0.78, 0.78, 0.16, 1.0)


class PaintSystemMaskSocket(NodeSocket):
    """How much of a layer shows, from 0 to 1."""
    bl_idname = "PaintSystemMaskSocket"
    bl_label = "Mask"

    def draw(self, context, layout, node, text):
        layout.label(text=text)

    @classmethod
    def draw_color_simple(cls):
        return (0.63, 0.63, 0.63, 1.0)


classes = (PaintSystemLayerSocket, PaintSystemMaskSocket)
