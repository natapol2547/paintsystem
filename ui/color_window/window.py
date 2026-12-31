"""The gizmo that shows the color window in the 3D View and follows the mouse in it.

A gizmo gets a click before the brush does, and needs no operator that runs all the time.
"""
import time

import bpy
from bpy.props import BoolProperty, EnumProperty
from bpy.types import Gizmo, GizmoGroup, Panel, WindowManager

from ...paint import brush, history
from ..menus import HeaderPopover
from . import draw
from . import picker as pickers

NAVIGATION_BUTTONS = 46  # the width of the column of buttons below Blender's navigation gizmo

_place = None  # where the artist moved the window, as a fraction of the room around it, from the bottom left
_picked = {}  # the color last picked in each model, with its values. A gray does not tell which hue it was.


def _is_open(context):
    return context.mode == 'PAINT_TEXTURE' and context.window_manager.paint_system_color_window


def _picker(context):
    return pickers.make(
        context.preferences.view.color_picker_type, context.window_manager.paint_system_color_model == 'OKHSL')


def _values(picker, rgb):
    picked, values = _picked.get(picker.model, (None, (0.0, 0.0, 0.0)))
    if picked is not None and max(abs(a - b) for a, b in zip(picked, rgb)) < 1e-4:
        return values
    return pickers.values_of(picker, rgb, values)


def _visible_area(context):
    """The part of the region that the sidebar, toolbar and headers leave free: left, bottom, right and top."""
    region = context.region
    left, bottom, right, top = 0, 0, region.width, region.height
    for other in context.area.regions:
        x, y = other.x - region.x, other.y - region.y
        is_over = x < region.width and x + other.width > 0 and y < region.height and y + other.height > 0
        if other.type == 'WINDOW' or not is_over or other.width <= 1 or other.height <= 1:
            continue
        if other.alignment == 'LEFT':
            left = max(left, x + other.width)
        elif other.alignment == 'RIGHT':
            right = min(right, x)
        elif other.alignment == 'BOTTOM':
            bottom = max(bottom, y + other.height)
        elif other.alignment == 'TOP':
            top = min(top, y)
    return left, bottom, right, top


def _frame(context):
    """The left and top of the window in the region, its scale, and the room to move it in."""
    left, bottom, right, top = _visible_area(context)
    scale = context.preferences.system.ui_scale
    scale *= max(0.5, min(1.0, (right - left) / (draw.WIDTH * scale), (top - bottom) / (draw.HEIGHT * scale)))
    width, height = draw.WIDTH * scale, draw.HEIGHT * scale
    room = left, bottom, max(1.0, right - left - width), max(1.0, top - bottom - height)
    x, y = _place if _place is not None else _first_place(context, room)
    return left + x * room[2], bottom + y * room[3] + height, scale, room


def _first_place(context, room):
    """At the top right: below Blender's navigation gizmo, or beside it if there is no height for that."""
    margin = 12 * context.preferences.system.ui_scale
    right = top = margin
    if context.space_data.show_gizmo_navigate:
        gizmo = context.preferences.view.gizmo_size_navigate_v3d * context.preferences.system.ui_scale + 2 * margin
        if gizmo <= room[3]:
            right, top = NAVIGATION_BUTTONS * context.preferences.system.ui_scale, gizmo
        else:
            right = gizmo
    return max(0.0, 1.0 - right / room[2]), max(0.0, 1.0 - top / room[3])


class PAINT_SYSTEM_GT_color_window(Gizmo):
    bl_idname = "PAINT_SYSTEM_GT_color_window"
    __slots__ = ("hovered", "pressed", "start", "clicked")

    def setup(self):
        self.hovered = None
        self.pressed = None
        self.start = None  # what a cancelled drag goes back to, and where in the window the mouse took it
        self.clicked = 0.0  # when the title bar was, to notice a double click
        self.use_draw_modal = True
        self.use_tooltip = False

    def draw(self, context):
        picker = _picker(context)
        primary = brush.color(context)
        if self.is_modal:
            hovered = self.pressed
        else:
            hovered = self.hovered if self.is_highlight else None
        left, top, scale, _room = _frame(context)
        content = draw.Content(
            picker, _values(picker, primary), context.window_manager.paint_system_color_model == 'OKHSL',
            primary, brush.color(context, "secondary_color"), history.read(context.scene), hovered)
        draw.draw(content, left, top, scale)

    def test_select(self, context, location):
        self.hovered = draw.part_at(*self._point(context, *location))
        return -1 if self.hovered is None else [*draw.PARTS, "body"].index(self.hovered)

    def invoke(self, context, event):
        x, y = self._point(context, event.mouse_region_x, event.mouse_region_y)
        self.pressed = draw.part_at(x, y)
        window_manager = context.window_manager
        if self.pressed == "title":
            self._press_title(x, y)
        elif self.pressed in {"field", "bar"}:
            self.start = brush.color(context)
            self._pick(context, x, y)
        elif self.pressed in {"rgb", "okhsl"}:
            window_manager.paint_system_color_model = self.pressed.upper()
        elif self.pressed == "close":
            window_manager.paint_system_color_window = False
        elif self.pressed == "swap":
            colors = brush.color(context), brush.color(context, "secondary_color")
            brush.set_color(context, colors[1])
            brush.set_color(context, colors[0], "secondary_color")
        elif self.pressed is not None and self.pressed.startswith("history_"):
            index = int(self.pressed.removeprefix("history_"))
            for color in history.read(context.scene)[index:index + 1]:
                brush.set_color(context, color)
        _redraw(context)
        return {'RUNNING_MODAL'}

    def modal(self, context, event, _tweak):
        if event.type == 'MOUSEMOVE':
            if self.pressed == "title":
                self._move(context, event.mouse_region_x, event.mouse_region_y)
            elif self.pressed in {"field", "bar"}:
                self._pick(context, *self._point(context, event.mouse_region_x, event.mouse_region_y))
            _redraw(context)
        return {'RUNNING_MODAL'}

    def exit(self, context, cancel):
        global _place
        if self.pressed == "settings" and not cancel:
            _open_settings(context)
        elif self.pressed == "title" and cancel:
            _place = self.start[0]
        elif self.pressed in {"field", "bar"} and cancel:
            brush.set_color(context, self.start)
        self.pressed = None
        _redraw(context)

    def _point(self, context, x, y):
        left, top, scale, _room = _frame(context)
        return (x - left) / scale, (top - y) / scale

    def _press_title(self, x, y):
        global _place
        now = time.monotonic()
        if now - self.clicked < bpy.context.preferences.inputs.mouse_double_click_time / 1000:
            _place = None
        self.start = _place, x, y
        self.clicked = now

    def _move(self, context, x, y):
        global _place
        _previous, grip_x, grip_y = self.start
        _left, _top, scale, (left, bottom, width, height) = _frame(context)
        x = (x - grip_x * scale - left) / width
        y = (y + (grip_y - draw.HEIGHT) * scale - bottom) / height
        _place = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))

    def _pick(self, context, x, y):
        picker = _picker(context)
        values = _values(picker, brush.color(context))
        x, y = draw.position_in(self.pressed, x, y)
        if self.pressed == "field":
            values = pickers.field_to_values(picker, values, x, y)
        else:
            values = pickers.bar_to_values(picker, values, y)
        rgb = tuple(float(channel) for channel in picker.model.to_rgb(*values))
        brush.set_color(context, rgb)
        _picked[picker.model] = rgb, values


class PAINT_SYSTEM_GGT_color_window(GizmoGroup):
    bl_idname = "PAINT_SYSTEM_GGT_color_window"
    bl_label = "Paint System Color Window"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'PERSISTENT', 'SHOW_MODAL_ALL'}

    @classmethod
    def poll(cls, context):
        # quad view has four regions, and region_3d is only the one with the perspective view
        is_main_view = context.region_data == context.space_data.region_3d
        return _is_open(context) and is_main_view and brush.has_color(context)

    def setup(self, _context):
        self.gizmos.new(PAINT_SYSTEM_GT_color_window.bl_idname)


class PAINT_SYSTEM_PT_color_window(HeaderPopover, Panel):
    """Choose how the color window picks colors"""
    bl_label = "Color Window"

    def draw(self, context):
        layout = self.layout
        layout.label(text="Color Window")
        layout.row().prop(context.window_manager, "paint_system_color_model", expand=True)
        layout.prop(context.preferences.view, "color_picker_type", text="")
        note = layout.column(align=True)
        note.active = False
        note.label(text="All of Blender uses this picker")
        if context.window_manager.paint_system_color_model == 'OKHSL':
            note.label(text="Okhsl has lightness in place of value")


def draw_toggle(layout, context):
    """The button that opens the window, and an arrow for its settings."""
    row = layout.row(align=True)
    row.prop(context.window_manager, "paint_system_color_window", text="", icon='WINDOW')
    arrow = row.row(align=True)
    arrow.ui_units_x = 0.8
    arrow.popover("PAINT_SYSTEM_PT_color_window", text="")


def _open_settings(context):
    """Open the settings after this event, because a gizmo cannot open a popover while it handles one."""
    override = {"window": context.window, "area": context.area, "region": context.region}

    def open_panel():
        with bpy.context.temp_override(**override):
            bpy.ops.wm.call_panel(name="PAINT_SYSTEM_PT_color_window", keep_open=True)

    bpy.app.timers.register(open_panel)


def _redraw(context):
    for area in context.screen.areas:
        if area.type == 'VIEW_3D':
            area.tag_redraw()


def _on_toggle(window_manager, context):
    space = context.space_data
    if window_manager.paint_system_color_window and space is not None and space.type == 'VIEW_3D':
        space.show_gizmo = True
    _redraw(context)


classes = (PAINT_SYSTEM_GT_color_window, PAINT_SYSTEM_GGT_color_window, PAINT_SYSTEM_PT_color_window)


def register():
    WindowManager.paint_system_color_window = BoolProperty(
        name="Color Window", description="Show a color picker over the 3D View while painting", update=_on_toggle)
    WindowManager.paint_system_color_model = EnumProperty(
        name="Colors", update=lambda _self, context: _redraw(context), items=(
            ('RGB', "RGB", "Pick colors as in the rest of Blender"),
            ('OKHSL', "Okhsl", "Colors of the same lightness also look equally light")))
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    del WindowManager.paint_system_color_model
    del WindowManager.paint_system_color_window
    draw.clear()
