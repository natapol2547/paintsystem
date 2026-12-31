"""Draws the color window with the gpu module. Sizes are in units that Blender's interface scale multiplies."""
from typing import Any, NamedTuple

import blf
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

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


_VERTEX = """
void main()
{
  float margin = shape.z + 1.0;
  pixel = mix(box.xy - margin, box.zw + margin, corner);
  gl_Position = ModelViewProjectionMatrix * vec4(pixel, 0.0, 1.0);
}
"""
# Blender takes what gizmos draw to the screen with a gamma of 2.2 instead of the sRGB curve, which would make dark
# colors lighter than the same colors in a panel.
_FRAGMENT = """
void main()
{
  vec2 half_size = 0.5 * (box.zw - box.xy);
  vec2 outside = abs(pixel - 0.5 * (box.xy + box.zw)) - half_size + shape.x;
  float edge = length(max(outside, 0.0)) + min(max(outside.x, outside.y), 0.0) - shape.x;
  float blur = 0.5 + shape.z;
  float line = clamp(edge + shape.y + 0.5, 0.0, 1.0) * step(0.001, shape.y);
  vec4 color = texture(image, (pixel - box.xy) / (box.zw - box.xy)) * fill;
  color = mix(color, outline, line);
  color.a *= 1.0 - smoothstep(-blur, blur, edge);
  fragColor = vec4(pow(color.rgb, vec3(2.2)), color.a);
}
"""

_resources = {}  # made when they are first drawn, because there is no gpu module without a window
_images = {}  # the colors of the field and of the bar, with what they were made for


def clear():
    _resources.clear()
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
    pen = _Pen(left, top, scale)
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


class _Pen:
    """Draws shapes at a place and scale."""

    def __init__(self, left, top, scale):
        self.left, self.top, self.scale = left, top, scale
        self.matrix = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
        self.viewport = gpu.state.viewport_get()[2:]
        self.line_width = max(1, int(scale))
        if not _resources:
            _resources["shader"] = _make_shader()
            _resources["square"] = batch_for_shader(
                _resources["shader"], 'TRI_STRIP', {"corner": ((0, 0), (1, 0), (0, 1), (1, 1))})
            _resources["white"] = _make_texture(np.ones((1, 1, 3)))
            _resources["line"] = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')

    def box(self, box, color, radius=0, alpha=1.0, outline=None, blur=0, image=None, is_exact=False):
        """Draw a box with rounded corners. Its edges are on whole pixels unless `is_exact`."""
        left, top, right, bottom = box
        left, bottom = self._pixel(left, bottom)
        right, top = self._pixel(right, top)
        if not is_exact:
            left, top, right, bottom = round(left), round(top), round(right), round(bottom)
        gpu.state.blend_set('ALPHA')  # drawing text turns it off
        shader = _resources["shader"]
        shader.bind()
        shader.uniform_float("ModelViewProjectionMatrix", self.matrix)
        shader.uniform_float("box", (left, bottom, right, top))
        shader.uniform_float("fill", (*_rgb(color), alpha))
        shader.uniform_float("outline", (*_rgb(outline or 0), 1.0))
        line_width = self.line_width if outline is not None else 0
        shader.uniform_float("shape", (radius * self.scale, line_width, blur * self.scale, 0))
        shader.uniform_sampler("image", image or _resources["white"])
        _resources["square"].draw(shader)

    def line(self, points, color=TEXT):
        gpu.state.blend_set('ALPHA')
        shader = _resources["line"]
        shader.bind()
        shader.uniform_float("viewportSize", self.viewport)
        shader.uniform_float("lineWidth", 1.2 * self.scale)
        shader.uniform_float("color", (*_rgb(color), 1.0))
        batch_for_shader(shader, 'LINE_STRIP', {"pos": [(*self._pixel(x, y), 0.0) for x, y in points]}).draw(shader)

    def text(self, text, x, y, color, size, align=0.0):
        """Draw text with its middle at a height, and with the start, middle or end of it at x."""
        font = 0
        blf.size(font, size * self.scale)
        blf.color(font, *_rgb(color), 1.0)
        width, _height = blf.dimensions(font, text)
        _width, height = blf.dimensions(font, "X")
        x, y = self._pixel(x, y)
        blf.position(font, round(x - align * width), round(y - height / 2), 0)
        blf.draw(font, text)

    def _pixel(self, x, y):
        return self.left + x * self.scale, self.top - y * self.scale


def _rgb(color):
    if isinstance(color, int):
        return (color >> 16) / 255, (color >> 8 & 255) / 255, (color & 255) / 255
    return color


def _image(name, key, make_colors):
    """The texture of these colors. The last one is kept, because most changes need only one of the two."""
    if name not in _images or _images[name][0] != key:
        _images[name] = key, _make_texture(make_colors())
    return _images[name][1]


def _make_texture(colors):
    height, width, _channels = colors.shape
    pixels = np.ones((height, width, 4), dtype=np.float32)
    pixels[..., :3] = colors
    return gpu.types.GPUTexture(
        (width, height), format='RGBA16F', data=gpu.types.Buffer('FLOAT', pixels.size, pixels.ravel()))


def _make_shader():
    info = gpu.types.GPUShaderCreateInfo()
    interface = gpu.types.GPUStageInterfaceInfo("paint_system_box")
    interface.smooth('VEC2', "pixel")
    info.push_constant('MAT4', "ModelViewProjectionMatrix")
    info.push_constant('VEC4', "box")  # left, bottom, right and top
    info.push_constant('VEC4', "fill")
    info.push_constant('VEC4', "outline")
    info.push_constant('VEC4', "shape")  # radius of the corners, width of the outline, blur
    info.sampler(0, 'FLOAT_2D', "image")
    info.vertex_in(0, 'VEC2', "corner")
    info.vertex_out(interface)
    info.fragment_out(0, 'VEC4', "fragColor")
    info.vertex_source(_VERTEX)
    info.fragment_source(_FRAGMENT)
    return gpu.shader.create_from_info(info)
