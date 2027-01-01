"""Draws the color window with the gpu module. Sizes are in units that Blender's interface scale multiplies."""
from typing import Any, NamedTuple

import gpu

from ..pen import Pen, make_texture
from . import picker as pickers

WIDTH, HEIGHT = 232, 294
BAR_HEIGHT = 30  # of the title bar
FIELD_PIXELS = 96  # enough, because the colors in between are blended
HISTORY_LENGTH = 10

# The parts, as left, top, right and bottom, from the top left of the window.
PARTS = {
    "rgb": (84, 7, 126, 23),
    "okhsl": (126, 7, 182, 23),
    "settings": (182, 7, 200, 23),
    "close": (207, 7, 223, 23),
    "title": (0, 0, WIDTH, BAR_HEIGHT),
    "field": (7, 39, 203, 235),
    "bar": (209, 39, 225, 235),
    "primary": (7, 241, 55, 265),
    "secondary": (59, 241, 107, 265),
    "swap": (111, 241, 135, 265),
    **{f"history_{i}": (7 + i * 22, 271, 27 + i * 22, 287) for i in range(HISTORY_LENGTH)},
}

BODY, TITLE, LINE, OUTLINE = 0x2C2C2C, 0x393939, 0x1A1A1A, 0x141414
TABS, SELECTED, DIVIDER = 0x1D1D1D, 0x4772B3, 0x3A3A3A
BUTTON, HOVERED = 0x3D3D3D, 0x4A4A4A
RIM, EMPTY = 0x111111, 0x242424
TEXT, DIM_TEXT, WHITE = 0xE6E6E6, 0xCFCFCF, 0xFFFFFF


class Content(NamedTuple):
    """What the window shows."""
    picker: pickers.Picker
    values: Any  # of the color, in the picker's model
    use_okhsl: bool
    primary: Any
    secondary: Any
    history: Any
    hovered: Any  # the name of a part, or None


_images = {}  # the colors of the field and of the bar, with what they were made for


def clear():
    _images.clear()


def part_at(x, y):
    """The name of the part at a point, or None outside of the window."""
    if not (0 <= x < WIDTH and 0 <= y < HEIGHT):
        return None
    return next((
        name for name, (left, top, right, bottom) in PARTS.items() if left <= x < right and top <= y < bottom), "body")


def position_in(name, x, y):
    """A point as a fraction of a part, from its bottom left."""
    left, top, right, bottom = PARTS[name]
    return (x - left) / (right - left), (bottom - y) / (bottom - top)


def draw(content, left, top, scale):
    """Draw the window with its top left corner at a pixel of the region."""
    pen = Pen(left, top, scale)
    _draw_window(pen, content)
    _draw_field(pen, content)
    _draw_bar(pen, content)
    _draw_colors(pen, content)
    gpu.state.blend_set('NONE')


def _draw_window(pen, content):
    window = (0, 0, WIDTH, HEIGHT)
    pen.box((0, 3, WIDTH, HEIGHT + 3), 0x000000, radius=8, alpha=0.4, blur=9)
    pen.box(window, BODY, radius=8)
    pen.box((0, 0, WIDTH, BAR_HEIGHT), TITLE, radius=8)
    pen.box((0, BAR_HEIGHT - 9, WIDTH, BAR_HEIGHT), TITLE)
    pen.box((0, BAR_HEIGHT - 1, WIDTH, BAR_HEIGHT), LINE)
    pen.box(window, BODY, radius=8, alpha=0.0, outline=OUTLINE)

    middle = BAR_HEIGHT / 2
    grip = WHITE if content.hovered == "title" else 0x8C8C8C
    for column in range(4):
        for row in (-1.7, 1.7):
            x = 9 + column * 3.2
            pen.box((x, middle + row - 0.75, x + 1.5, middle + row + 0.75), grip)
    pen.text("Color", 29, middle, TEXT, size=12.5)

    left, top, _right, bottom = PARTS["rgb"]
    pen.box((left - 1, top - 1, PARTS["settings"][2] + 1, bottom + 1), TABS, radius=4)
    for name, text in (("rgb", "RGB"), ("okhsl", "Okhsl")):
        is_selected = content.use_okhsl == (name == "okhsl")
        _draw_highlight(pen, content, name, is_selected)
        tab_left, _top, tab_right, _bottom = PARTS[name]
        pen.text(text, (tab_left + tab_right) / 2, middle, WHITE if is_selected else DIM_TEXT, size=11.5, align=0.5)
    _draw_highlight(pen, content, "settings")
    left, top, right, bottom = PARTS["settings"]
    pen.box((left, top + 3, left + 1, bottom - 3), DIVIDER)
    x = (left + right) / 2
    pen.line(((x - 3.4, middle - 1.8), (x, middle + 1.8), (x + 3.4, middle - 1.8)))

    _draw_highlight(pen, content, "close")
    left, _top, right, _bottom = PARTS["close"]
    x = (left + right) / 2
    pen.line(((x - 3.6, middle - 3.6), (x + 3.6, middle + 3.6)))
    pen.line(((x + 3.6, middle - 3.6), (x - 3.6, middle + 3.6)))


def _draw_highlight(pen, content, name, is_selected=False):
    if is_selected:
        pen.box(PARTS[name], SELECTED, radius=3.5)
    elif content.hovered == name:
        pen.box(PARTS[name], WHITE, radius=3.5, alpha=0.08)


def _draw_field(pen, content):
    picker, values = content.picker, content.values
    left, top, right, bottom = PARTS["field"]
    size = right - left
    colors = _image("field", (picker, values[picker.bar]), lambda: pickers.draw_field(picker, values, FIELD_PIXELS))
    radius = size / 2 if picker.is_circle else 3
    pen.box((left - 1, top - 1, right + 1, bottom + 1), RIM, radius=radius + 1)
    pen.box(PARTS["field"], WHITE, radius=radius, image=colors)
    x, y = pickers.values_to_field(picker, values)
    x, y = left + x * size, bottom - y * size
    for extent, color in ((6.6, RIM), (6.0, WHITE), (4.2, content.primary)):
        pen.box((x - extent, y - extent, x + extent, y + extent), color, radius=extent, is_exact=True)


def _draw_bar(pen, content):
    picker, values = content.picker, content.values
    left, top, right, bottom = PARTS["bar"]
    others = tuple(value for i, value in enumerate(values) if i != picker.bar)
    colors = _image("bar", (picker, others), lambda: pickers.draw_bar(picker, values, FIELD_PIXELS)[:, None])
    pen.box((left - 1, top - 1, right + 1, bottom + 1), RIM, radius=4)
    pen.box(PARTS["bar"], WHITE, radius=3, image=colors)
    y = bottom - values[picker.bar] * (bottom - top)
    pen.box((left - 3, y - 3, right + 3, y + 3), WHITE, radius=2.5, outline=RIM, is_exact=True)


def _draw_colors(pen, content):
    for name in ("primary", "secondary"):
        pen.box(PARTS[name], getattr(content, name), radius=4, outline=RIM)
    for i in range(HISTORY_LENGTH):
        name = f"history_{i}"
        if i < len(content.history):
            pen.box(PARTS[name], content.history[i], radius=3, outline=WHITE if content.hovered == name else RIM)
        else:
            pen.box(PARTS[name], EMPTY, radius=3)

    left, top, right, bottom = PARTS["swap"]
    pen.box(PARTS["swap"], HOVERED if content.hovered == "swap" else BUTTON, radius=4)
    x, y = (left + right) / 2, (top + bottom) / 2
    for side in (-1, 1):  # an arrow to the right above one to the left
        tip, row = x - 5.2 * side, y + 2.6 * side
        pen.line(((x + 5.2 * side, row), (tip, row)))
        pen.line(((tip, row), (tip + 2.6 * side, row + 2.6 * side)))

    text = "#" + "".join(f"{round(channel * 255):02X}" for channel in content.primary)
    if content.use_okhsl:
        hue, saturation, lightness = content.values
        pen.text(text, 224, y - 5.5, TEXT, size=11.5, align=1.0)
        text = f"{hue * 360:.0f}° {saturation * 100:.0f} {lightness * 100:.0f}"
        pen.text(text, 224, y + 6.5, DIM_TEXT, size=9.5, align=1.0)
    else:
        pen.text(text, 224, y, TEXT, size=12.5, align=1.0)


def _image(name, key, make_colors):
    """The texture of these colors. The last one is kept, because most changes need only one of the two."""
    if name not in _images or _images[name][0] != key:
        _images[name] = key, make_texture(make_colors())
    return _images[name][1]
