from bpy.props import BoolProperty, EnumProperty, FloatProperty, FloatVectorProperty, IntProperty
from bpy.types import Operator
from mathutils import Color

from ..paint import brush, filters
from ..paint.canvas import canvas_of
from ..stack import images
from .bake import wait_cursor
from .common import EditsLayer, current_tree, mesh_object


class FiltersImage(EditsLayer):
    """For operators that change every pixel of what the brush paints: the active layer or its mask."""

    @classmethod
    def poll_layer(cls, context, layer):
        image = _canvas(context).image
        if image is None:
            cls.poll_message_set("Select a layer or mask with an image")
            return False
        if image.source == 'TILED':
            cls.poll_message_set("Images with UDIM tiles cannot be filtered")
            return False
        return True

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=250)

    def execute(self, context):
        canvas = _canvas(context)
        if 0 in canvas.image.size:
            self.report({'ERROR'}, f"{canvas.image.name} has no pixels. Its file may be missing")
            return {'CANCELLED'}
        with wait_cursor(context):
            pixels = images.read(canvas.image)
            changed = self.change(pixels, canvas.image)
            if canvas.lock_alpha:
                changed[..., 3] = pixels[..., 3]
            images.rewrite(canvas.image, changed, self.new_size(canvas.image))
        return {'FINISHED'}

    def change(self, pixels, image):
        """Returns the new pixels."""
        raise NotImplementedError

    def new_size(self, image):
        """The width and height to scale the result to, or None to keep them."""
        return None


class PAINT_SYSTEM_OT_fill_image(FiltersImage, Operator):
    """Fill the active layer or mask with the brush color"""
    bl_idname = "paint_system.fill_image"
    bl_label = "Fill"

    color: FloatVectorProperty(
        name="Color", subtype='COLOR_GAMMA', size=4, min=0.0, max=1.0, default=(1.0, 1.0, 1.0, 1.0))

    def invoke(self, context, event):
        self.color = (*brush.color(context), 1.0)
        return self.execute(context)

    def change(self, pixels, image):
        color = Color(self.color[:3])
        return filters.fill(
            pixels, (*(color.from_srgb_to_scene_linear() if image.is_float else color), self.color[3]))


class PAINT_SYSTEM_OT_clear_image(FiltersImage, Operator):
    """Erase everything on the active layer"""
    bl_idname = "paint_system.clear_image"
    bl_label = "Clear"

    @classmethod
    def poll_layer(cls, context, layer):
        if _canvas(context).lock_alpha:
            cls.poll_message_set("The alpha of the layer is locked")
            return False
        if current_tree(context).nodes.active != layer:
            cls.poll_message_set("Fill a mask with black or white instead")
            return False
        return super().poll_layer(context, layer)

    def invoke(self, context, event):
        return self.execute(context)

    def change(self, pixels, image):
        return filters.fill(pixels, (0.0, 0.0, 0.0, 0.0))


class PAINT_SYSTEM_OT_invert_image(FiltersImage, Operator):
    """Invert the colors of the active layer or mask"""
    bl_idname = "paint_system.invert_image"
    bl_label = "Invert"

    red: BoolProperty(name="Red", default=True)
    green: BoolProperty(name="Green", default=True)
    blue: BoolProperty(name="Blue", default=True)
    alpha: BoolProperty(name="Alpha", default=False)

    def draw(self, context):
        row = self.layout.row(align=True)
        for name in ("red", "green", "blue", "alpha"):
            row.prop(self, name, toggle=True)

    def change(self, pixels, image):
        return filters.invert(pixels, (self.red, self.green, self.blue, self.alpha))


class PAINT_SYSTEM_OT_blur_image(FiltersImage, Operator):
    """Blur the active layer or mask"""
    bl_idname = "paint_system.blur_image"
    bl_label = "Blur"

    radius: FloatProperty(name="Radius", description="In pixels", default=3.0, min=0.1, soft_max=20.0, max=100.0)

    def change(self, pixels, image):
        return filters.blur(pixels, self.radius)


class PAINT_SYSTEM_OT_sharpen_image(FiltersImage, Operator):
    """Make edges in the active layer or mask stand out more"""
    bl_idname = "paint_system.sharpen_image"
    bl_label = "Sharpen"

    amount: FloatProperty(name="Amount", default=1.0, min=0.0, max=10.0)

    def change(self, pixels, image):
        return filters.sharpen(pixels, self.amount)


class PAINT_SYSTEM_OT_resize_image(FiltersImage, Operator):
    """Change the resolution of the active layer or mask"""
    bl_idname = "paint_system.resize_image"
    bl_label = "Resize"

    scale: EnumProperty(name="Scale", default='2', items=[
        ('0.5', "0.5x", "Half the width and height"),
        ('2', "2x", "Twice the width and height"),
        ('4', "4x", "Four times the width and height"),
        ('CUSTOM', "Custom", "Set width and height"),
    ])
    width: IntProperty(name="Width", default=2048, min=1, max=16384, subtype='PIXEL')
    height: IntProperty(name="Height", default=2048, min=1, max=16384, subtype='PIXEL')

    def invoke(self, context, event):
        self.width, self.height = _canvas(context).image.size
        return super().invoke(context, event)

    def draw(self, context):
        layout = self.layout
        layout.row(align=True).prop(self, "scale", expand=True)
        if self.scale == 'CUSTOM':
            column = layout.column(align=True)
            column.prop(self, "width")
            column.prop(self, "height")
        else:
            layout.label(text="{} x {} pixels".format(*self.new_size(_canvas(context).image)))

    def change(self, pixels, image):
        return pixels

    def new_size(self, image):
        if self.scale == 'CUSTOM':
            return self.width, self.height
        return tuple(max(int(side * float(self.scale)), 1) for side in image.size)


def _canvas(context):
    return canvas_of(mesh_object(context).active_material)


classes = (
    PAINT_SYSTEM_OT_fill_image,
    PAINT_SYSTEM_OT_clear_image,
    PAINT_SYSTEM_OT_invert_image,
    PAINT_SYSTEM_OT_blur_image,
    PAINT_SYSTEM_OT_sharpen_image,
    PAINT_SYSTEM_OT_resize_image,
)
