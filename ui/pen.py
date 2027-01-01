"""Draws boxes, lines and text with the gpu module."""
import blf
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

_VERTEX = """
void main()
{
  float margin = shape.z + 1.0;
  pixel = mix(box.xy - margin, box.zw + margin, corner);
  gl_Position = ModelViewProjectionMatrix * vec4(pixel, 0.0, 1.0);
}
"""
# Blender takes what gizmos draw to the screen with a gamma of 2.2 instead of the sRGB curve, which would make dark
# colors lighter than the same colors in a panel. In the node editor it does use the curve, but there the difference is
# too small to see.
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


def clear():
    _resources.clear()


class Pen:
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
            _resources["white"] = make_texture(np.ones((1, 1, 3)))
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
        shader.uniform_float("fill", (*rgb(color), alpha))
        shader.uniform_float("outline", (*rgb(outline or 0), 1.0))
        line_width = self.line_width if outline is not None else 0
        shader.uniform_float("shape", (radius * self.scale, line_width, blur * self.scale, 0))
        shader.uniform_sampler("image", image or _resources["white"])
        _resources["square"].draw(shader)

    def line(self, points, color=0xE6E6E6):
        gpu.state.blend_set('ALPHA')
        shader = _resources["line"]
        shader.bind()
        shader.uniform_float("viewportSize", self.viewport)
        shader.uniform_float("lineWidth", 1.2 * self.scale)
        shader.uniform_float("color", (*rgb(color), 1.0))
        batch_for_shader(shader, 'LINE_STRIP', {"pos": [(*self._pixel(x, y), 0.0) for x, y in points]}).draw(shader)

    def text(self, text, x, y, color, size, align=0.0, width=None, has_shadow=False):
        """Draw text with its middle at a height, and with the start, middle or end of it at x.

        Text that is longer than `width` loses letters in the middle, as in Blender's buttons.
        """
        font = 0
        blf.size(font, size * self.scale)
        blf.color(font, *rgb(color), 1.0)
        if width is not None:
            text = _shorten(text, lambda text: blf.dimensions(font, text)[0] <= width * self.scale)
        length, _height = blf.dimensions(font, text)
        _length, height = blf.dimensions(font, "X")
        x, y = self._pixel(x, y)
        blf.position(font, round(x - align * length), round(y - height / 2), 0)
        if has_shadow:
            blf.enable(font, blf.SHADOW)
            blf.shadow(font, 3, 0, 0, 0, 0.5)
            blf.shadow_offset(font, 0, -1)
        blf.draw(font, text)
        blf.disable(font, blf.SHADOW)

    def _pixel(self, x, y):
        return self.left + x * self.scale, self.top - y * self.scale


def _shorten(text, fits):
    shown = text
    for letters in range(len(text) - 1, 0, -1):
        if fits(shown):
            break
        shown = f"{text[:letters - letters // 2]}…{text[len(text) - letters // 2:]}"
    return shown


def rgb(color):
    if isinstance(color, int):
        return (color >> 16) / 255, (color >> 8 & 255) / 255, (color & 255) / 255
    return color


def make_texture(colors):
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
