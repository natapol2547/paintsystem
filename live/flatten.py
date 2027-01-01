"""Blends layers on the graphics card, from the same plan that their shader nodes are made from.

The plan is written out as one shader that runs for every pixel of the UV map. What a shader like that can't do,
such as a noise texture, has to be given as a picture.
"""
from functools import partial
from graphlib import TopologicalSorter
from typing import Any, NamedTuple

import gpu
import numpy as np
from mathutils import Euler, Matrix

from ..compiler.read import read_group
from ..nodes.plan import GROUP_INPUT, GROUP_OUTPUT, LayerColor, Output
from . import passes

TABLE = 1024  # samples of a curve or a color ramp

_COMPONENTS = {
    'MIX': "mix(a, b, f)",
    'DARKEN': "mix(a, min(a, b), f)",
    'MULTIPLY': "mix(a, a * b, f)",
    'BURN': "1.0 - f + f * b <= 0.0 ? 0.0 : clamp(1.0 - (1.0 - a) / (1.0 - f + f * b), 0.0, 1.0)",
    'LIGHTEN': "mix(a, max(a, b), f)",
    'SCREEN': "1.0 - (1.0 - f + f * (1.0 - b)) * (1.0 - a)",
    'DODGE': "a == 0.0 ? 0.0 : 1.0 - f * b <= 0.0 ? 1.0 : min(a / (1.0 - f * b), 1.0)",
    'ADD': "mix(a, a + b, f)",
    'OVERLAY': "a < 0.5 ? a * (1.0 - f + 2.0 * f * b) : 1.0 - (1.0 - f + 2.0 * f * (1.0 - b)) * (1.0 - a)",
    'SOFT_LIGHT': "(1.0 - f) * a + f * ((1.0 - a) * b * a + a * (1.0 - (1.0 - b) * (1.0 - a)))",
    'LINEAR_LIGHT': "a + f * 2.0 * (b - 0.5)",
    'DIFFERENCE': "mix(a, abs(a - b), f)",
    'EXCLUSION': "max(mix(a, a + b - 2.0 * a * b, f), 0.0)",
    'SUBTRACT': "mix(a, a - b, f)",
    'DIVIDE': "b == 0.0 ? a : (1.0 - f) * a + f * a / b",
}
_HSV = {
    'HUE': "y.y == 0.0 ? a : mix(a, to_rgb(vec3(y.x, x.y, x.z)), f)",
    'SATURATION': "x.y == 0.0 ? a : to_rgb(vec3(x.x, mix(x.y, y.y, f), x.z))",
    'COLOR': "y.y == 0.0 ? a : mix(a, to_rgb(vec3(y.x, y.y, x.z)), f)",
    'VALUE': "to_rgb(vec3(x.x, x.y, mix(x.z, y.z, f)))",
}
_MAPPING = ("Location", "Rotation", "Scale")
_MATH = {
    'ADD': "{} + {}", 'SUBTRACT': "{} - {}", 'MULTIPLY': "{} * {}", 'DIVIDE': "divide({}, {})"}

_LIBRARY = """
float divide(float a, float b) { return b == 0.0 ? 0.0 : a / b; }
float gray(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
vec4 straight(vec4 c) { return c.a == 0.0 ? c : vec4(c.rgb / c.a, c.a); }
vec3 to_hsv(vec3 c) {
  float high = max(c.r, max(c.g, c.b)), delta = high - min(c.r, min(c.g, c.b));
  if (high == 0.0 || delta == 0.0) return vec3(0.0, 0.0, high);
  vec3 d = (vec3(high) - c) / delta;
  float h = c.r == high ? d.b - d.g : c.g == high ? 2.0 + d.r - d.b : 4.0 + d.g - d.r;
  return vec3(fract(h / 6.0), delta / high, high);
}
vec3 to_rgb(vec3 c) {
  vec3 k = clamp(abs(fract(c.x + vec3(1.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0) - 1.0, 0.0, 1.0);
  return c.z * mix(vec3(1.0), k, c.y);
}
vec3 hue_saturation(vec3 c, vec3 hsv, float f) {
  vec3 x = to_hsv(c);
  return max(mix(c, to_rgb(vec3(fract(x.x + hsv.x + 0.5), clamp(x.y * hsv.y, 0.0, 1.0), x.z * hsv.z)), f), 0.0);
}
vec3 gamma(vec3 c, float g) {
  return vec3(c.r > 0.0 ? pow(c.r, g) : c.r, c.g > 0.0 ? pow(c.g, g) : c.g, c.b > 0.0 ? pow(c.b, g) : c.b);
}
vec3 map_range(vec3 c, vec3 a, vec3 b, vec3 to_a, vec3 to_b) {
  vec3 size = b - a;
  return to_a + (to_b - to_a) * vec3(divide(c.r - a.r, size.r), divide(c.g - a.g, size.g), divide(c.b - a.b, size.b));
}
"""
_TABLES = """
vec4 table(int row, float x) {
  x = clamp(x, 0.0, 1.0) * float(textureSize(tables, 0).x - 1);
  ivec2 p = ivec2(int(x), row), next = min(p + ivec2(1, 0), textureSize(tables, 0) - 1);
  return mix(texelFetch(tables, p, 0), texelFetch(tables, next, 0), fract(x));
}
vec3 curves(int row, vec3 c) { return vec3(table(row, c.r).r, table(row, c.g).g, table(row, c.b).b); }
"""
# As Blender reads images with the settings of an Image Texture node, except for linear ones that repeat.
_IMAGES = """
const int REPEAT = 0, EXTEND = 1, CLIP = 2, MIRROR = 3;
vec4 pixel_of(sampler2D image, ivec2 p, int extension) {
  ivec2 size = textureSize(image, 0);
  ivec2 tile = ivec2(floor(vec2(p) / vec2(size))), inside = p - tile * size;
  if (extension == CLIP && tile != ivec2(0)) return vec4(0.0);
  if (extension == EXTEND) inside = clamp(p, ivec2(0), size - 1);
  if (extension == MIRROR) inside += (tile & 1) * (size - 1 - 2 * inside);
  return texelFetch(image, inside, 0);
}
vec4 closest(sampler2D image, vec2 place, int extension) {
  return pixel_of(image, ivec2(floor(place * vec2(textureSize(image, 0)))), extension);
}
vec4 linear(sampler2D image, vec2 place, int extension) {
  vec2 p = place * vec2(textureSize(image, 0)) - 0.5;
  ivec2 corner = ivec2(floor(p));
  vec2 part = fract(p);
  return mix(
    mix(pixel_of(image, corner, extension), pixel_of(image, corner + ivec2(1, 0), extension), part.x),
    mix(pixel_of(image, corner + ivec2(0, 1), extension), pixel_of(image, corner + 1, extension), part.x), part.y);
}
vec4 cubic(sampler2D image, vec2 place, int extension) {
  vec2 p = place * vec2(textureSize(image, 0)) - 0.5;
  ivec2 corner = ivec2(floor(p));
  vec2 b = fract(p), a = 1.0 - b;
  vec2 weights[4] = vec2[4](
    a * a * a / 6.0, 2.0 / 3.0 - b * b * (1.0 - b / 2.0), 2.0 / 3.0 - a * a * (1.0 - a / 2.0), b * b * b / 6.0);
  vec4 sum = vec4(0.0);
  for (int y = 0; y < 4; y++) for (int x = 0; x < 4; x++)
    sum += pixel_of(image, corner + ivec2(x, y) - 1, extension) * weights[x].x * weights[y].y;
  return sum;
}
"""
_READ = {'Linear': "linear", 'Closest': "closest", 'Cubic': "cubic", 'Smart': "cubic"}


class Unsupported(Exception):
    """Something that only Blender itself can compute."""


class Picture(NamedTuple):
    """What an output shows, as a texture over the UV map."""
    texture: Any
    part: str = "rgb"


class _Value(NamedTuple):
    code: str
    is_color: bool


class _Scope(NamedTuple):
    """A plan, or a node group in it with the writer's values for its inputs."""
    plan: Any
    given: Any = None


def images_along(plan, uv_maps):
    """The images that cover the UV map exactly, so that a picture of the same size keeps all of their pixels."""
    return {
        node.properties["image"] for key, node in plan.nodes.items()
        if node.type == "ShaderNodeTexImage" and _uv_map(plan, plan.links.get((key, "Vector"))) in uv_maps} - {None}


def missing_pictures(plan, color, contents, uv_maps):
    """The outputs that have to be given to `flatten` as pictures. Of a layer, that is everything it shows by itself."""
    writer = _Writer(plan, contents, uv_maps, {})
    writer.write(color)
    _nodes, used = _needed(plan, color, writer.missing)
    return [output for output in writer.missing if output in used]


def flatten(plan, color, uv_maps, size, pictures):
    """A texture with a color of the plan for every pixel, linear and multiplied by its alpha.

    `uv_maps` are the names of the UV map it lies along. With many images, it is made in several rounds, because one
    shader can only read 16 or 32 of them.
    """
    limit = gpu.capabilities.max_textures_frag_get() - 2  # for the values and tables
    pictures = dict(pictures)
    groups = {}
    while True:
        part = _largest_part(plan, color, pictures, limit)
        writer = _Writer(plan, set(), uv_maps, pictures, groups)
        code = writer.write(part)
        if part == color:
            return writer.draw(f"vec4({code.color} * {code.alpha}, {code.alpha})", size)
        texture = writer.draw(f"vec4({code.color}, {code.alpha})", size)
        pictures[part.color] = Picture(texture)
        if isinstance(part.alpha, Output):
            pictures[part.alpha] = Picture(texture, "a")


def _largest_part(plan, color, pictures, limit):
    """A color if one shader can read all of its images. Otherwise, the blended layers in it with the most images."""
    nodes, used = _needed(plan, color, pictures)
    images = {}  # that each node needs

    def images_of(outputs):
        return {
            image for output in outputs if isinstance(output, Output)
            for image in ([id(pictures[output].texture)] if output in pictures else images[output.node])}

    for key, sources in nodes.items():
        images[key] = images_of(sources)
        if plan.nodes[key].type == "ShaderNodeTexImage":
            images[key].add(plan.nodes[key].properties["image"])
    if len(images_of(color)) <= limit:
        return color
    parts = [part for part in map(partial(_blended, plan), nodes) if part is not None]
    sizes = {part: len(images_of(part)) for part in parts}
    found = max((part for part in parts if 1 < sizes[part] <= limit), key=sizes.get, default=None)
    if found is None:
        raise RuntimeError("The graphics card can't read this many images")
    return found


def _needed(plan, color, given):
    """The nodes that a color needs, each after those it needs itself, with the outputs they use.

    Also returns which of the given outputs are used. These stand for everything behind them.
    """
    sources = {}
    for (key, _socket), source in plan.links.items():
        sources.setdefault(key, []).append(source)
    found, used = {}, set()
    waiting = [part for part in color if isinstance(part, Output)]
    while waiting:
        output = waiting.pop()
        if output in given:
            used.add(output)
        elif output.node not in found:
            found[output.node] = sources.get(output.node, [])
            waiting += found[output.node]
    order = TopologicalSorter({
        key: {source.node for source in needed if source not in given} for key, needed in found.items()})
    return {key: found[key] for key in order.static_order()}, used


def _uv_map(plan, source):
    """The name of the UV map that an output gives, or None. An empty name is the one marked for rendering."""
    if source is None:
        return ""
    node = plan.nodes.get(source.node)
    if node is not None and node.type == "ShaderNodeTexCoord" and source.socket == "UV":
        return ""
    return node.properties["uv_map"] if node is not None and node.type == "ShaderNodeUVMap" else None


def _blended(plan, key):
    """What a node shows if it blends layers, or None."""
    node = plan.nodes[key]
    if node.type == "ShaderNodeMix":
        return LayerColor(Output(key, "Result_Color"), 1.0)
    if node.type == "ShaderNodeGroup" and ((key, "Below Color") in plan.links or "Below Color" in node.values):
        return LayerColor(Output(key, "Result Color"), Output(key, "Result Alpha"))
    return None


class _Writer:
    """Writes outputs of a plan as GLSL.

    Numbers are not part of the code, so that moving a slider does not make Blender compile a new shader.
    """

    def __init__(self, plan, contents, uv_maps, pictures, groups=None):
        self.top = _Scope(plan)
        self.contents = contents
        self.uv_maps = uv_maps
        self.pictures = pictures
        self.missing = []
        self.lines = []
        self.values = []
        self.tables = []
        self.images = []
        self.used_pictures = []
        self.groups = groups if groups is not None else {}  # the plans of the node groups by name
        self.scopes = {}
        self.rows = {}
        self.done = {}
        self.is_inside_layer = False

    def write(self, color):
        """The code for both parts of a color."""
        # A large stack is too deep for Python to go through from the top.
        nodes, _used = _needed(self.top.plan, color, {*self.contents, *self.pictures})
        for part in map(partial(_blended, self.top.plan), nodes):
            if part is not None:
                self._output(self.top, part.color)
        return LayerColor(self.color(self.top, color.color), self.number(self.top, color.alpha))

    def draw(self, result, size):
        textures = {}
        if self.values:
            textures["values"] = passes.texture(np.array([self.values], dtype=np.float32))
        if self.tables:
            textures["tables"] = passes.texture(np.array(self.tables, dtype=np.float32))
        for index, image in enumerate(self.images):
            textures[f"image{index}"] = gpu.texture.from_image(image)
        for index, texture in enumerate(self.used_pictures):
            textures[f"picture{index}"] = texture
        source = "\n".join([
            _LIBRARY, _IMAGES, _TABLES if self.tables else "", _blend_functions("\n".join(self.lines)), "void main() {",
            "vec2 uv = gl_FragCoord.xy / to_size;", *self.lines, f"result = {result};", "}"])
        return passes.draw(source, size, textures, to_size=tuple(map(float, size)))

    def color(self, scope, value):
        if not isinstance(value, Output):
            return self._constant(value)
        value = self._output(scope, value)
        return value.code if value.is_color else f"vec3({value.code})"

    def number(self, scope, value):
        if not isinstance(value, Output):
            return f"{self._constant((value,) * 3)}.r"
        value = self._output(scope, value)
        return f"gray({value.code})" if value.is_color else value.code

    def _constant(self, value):
        value = (*(value[:3] if isinstance(value, tuple) else (value,) * 3), 1.0)
        self.values.append(value)
        return f"texelFetch(values, ivec2({len(self.values) - 1}, 0), 0).rgb"

    def _output(self, scope, output):
        key = id(scope), output
        if key not in self.done:
            self.done[key] = self._top_output(output) if scope is self.top else self._node(scope, output)
        return self.done[key]

    def _top_output(self, output):
        if output in self.pictures:
            picture = self.pictures[output]
            pixel = self._sample(self.used_pictures, "picture", picture.texture, "uv")
            return _Value(f"{pixel}.{picture.part}", picture.part == "rgb")
        if self.is_inside_layer:
            return self._node(self.top, output)
        self.is_inside_layer = output in self.contents
        missing = len(self.missing)
        try:
            return self._node(self.top, output)
        except Unsupported:
            if not self.contents:
                raise
            self.missing[missing:] = [output]
            return _Value("vec3(0.0)", True)
        finally:
            self.is_inside_layer = False

    def _sample(self, images, name, image, place, code="texture({}, {})"):
        if image not in images:
            images.append(image)
        return self._line("vec4", code.format(f"{name}{images.index(image)}", place))

    def _line(self, type, code):
        name = f"v{len(self.lines)}"
        self.lines.append(f"{type} {name} = {code};")
        return name

    def _node(self, scope, output):
        if output.node == GROUP_INPUT and scope.given is not None:
            return scope.given(output.socket)
        node = scope.plan.nodes.get(output.node)
        write = _NODES.get(node.type) if node is not None else None
        if write is None or node.properties.get("mute", False):
            raise Unsupported(output)
        return write(self, _Node(self, scope, node), output.socket)

    def new_color(self, code):
        return _Value(self._line("vec3", code), True)

    def new_number(self, code):
        return _Value(self._line("float", code), False)

    def table(self, node, make_row):
        """The row of a node in the texture of tables."""
        key = id(node.scope), node.key
        if key not in self.rows:
            self.rows[key] = len(self.tables)
            self.tables.append([make_row(index / (TABLE - 1)) for index in range(TABLE)])
        return self.rows[key]

    def image(self, node, socket):
        image = node.properties["image"]
        if (image is None or image.source not in {'FILE', 'GENERATED'} or 0 in image.size
                or node.properties.get("projection", 'FLAT') != 'FLAT' or node.scope is not self.top):
            raise Unsupported
        read = _READ[node.properties.get("interpolation", 'Linear')]
        extension = node.properties.get("extension", 'REPEAT')
        code = "texture({}, {})" if (read, extension) == ("linear", 'REPEAT') else f"{read}({{}}, {{}}, {extension})"
        pixel = self._sample(self.images, "image", image, self._place(node), code)
        if socket == "Alpha":
            return _Value("1.0" if image.alpha_mode == 'NONE' else f"{pixel}.a", False)
        if image.colorspace_settings.is_data or image.alpha_mode in {'NONE', 'CHANNEL_PACKED'}:
            return _Value(f"{pixel}.rgb", True)
        # Blender multiplies the color by alpha, unless the alpha is used too.
        if Output(node.key, "Alpha") not in node.scope.plan.links.values():
            return _Value(f"{pixel}.rgb" if _is_multiplied(image) else f"({pixel}.rgb * {pixel}.a)", True)
        return _Value(f"straight({pixel}).rgb" if _is_multiplied(image) else f"{pixel}.rgb", True)

    def _place(self, node):
        """Where an image is read: along the UV map of the picture, which a Mapping node can move."""
        nodes, links = self.top.plan.nodes, self.top.plan.links
        source = links.get((node.key, "Vector"))
        mapping = nodes.get(source.node) if source is not None else None
        if mapping is None or mapping.type != "ShaderNodeMapping":
            mapping = None
        else:
            source = links.get((mapping.key, "Vector"))
            if (source is None or mapping.properties.get("vector_type", 'POINT') != 'POINT'
                    or mapping.properties.get("mute") or any((mapping.key, name) in links for name in _MAPPING)):
                raise Unsupported
        if _uv_map(self.top.plan, source) not in self.uv_maps:
            raise Unsupported
        if mapping is None:
            return "uv"
        location, rotation, scale = (mapping.values[name] for name in _MAPPING)
        matrix = Matrix.LocRotScale(location, Euler(rotation), scale)
        x, y = (f"dot({self._constant((row[0], row[1], row[3]))}, vec3(uv, 1.0))" for row in matrix[:2])
        return f"vec2({x}, {y})"

    def group(self, node, socket):
        tree = node.properties["node_tree"]
        if tree is None:
            raise Unsupported
        key = id(node.scope), node.key
        if key not in self.scopes:
            if tree.name_full not in self.groups:
                self.groups[tree.name_full] = read_group(tree)
            self.scopes[key] = _Scope(self.groups[tree.name_full], lambda name: self._given(node, name))
        inside = self.scopes[key]
        source = inside.plan.links.get((GROUP_OUTPUT, socket))
        if source is None:
            raise Unsupported
        return self._output(inside, source)

    def _given(self, node, name):
        value = node.input(name)
        if isinstance(value, Output):
            return self._output(node.scope, value)
        is_color = isinstance(value, tuple)
        return _Value(self._constant(value) if is_color else self.number(node.scope, value), is_color)


class _Node:
    """A node that is being written."""

    def __init__(self, writer, scope, node):
        self.writer = writer
        self.scope = scope
        self.key = node.key
        self.properties = node.properties
        self.values = node.values

    def input(self, name, default=None):
        source = self.scope.plan.links.get((self.key, name))
        value = source if source is not None else self.values.get(name, default)
        if value is None:
            raise Unsupported
        return value

    def color(self, name, default=None):
        return self.writer.color(self.scope, self.input(name, default))

    def number(self, name, default=None):
        return self.writer.number(self.scope, self.input(name, default))


def _is_multiplied(image):
    """Whether the texture that Blender makes of an image has colors multiplied by alpha."""
    return image.alpha_mode != 'STRAIGHT' if image.is_float else image.alpha_mode == 'PREMUL'


def _mix(writer, node, _socket):
    mode = node.properties["blend_type"]
    if node.properties["data_type"] != 'RGBA' or node.properties.get("clamp_result") or not (
            mode in _COMPONENTS or mode in _HSV):
        raise Unsupported
    factor = node.number("Factor_Float", 0.5)
    if node.properties.get("clamp_factor", True):
        factor = f"clamp({factor}, 0.0, 1.0)"
    return writer.new_color(f"mix_{mode.lower()}({factor}, {node.color('A_Color')}, {node.color('B_Color')})")


def _math(writer, node, _socket):
    operation = _MATH.get(node.properties["operation"])
    if operation is None or node.properties.get("use_clamp"):
        raise Unsupported
    return writer.new_number(operation.format(node.number("Value"), node.number("Value_001")))


def _clamp(writer, node, _socket):
    if node.properties.get("clamp_type", 'MINMAX') != 'MINMAX':
        raise Unsupported
    return writer.new_number(f"clamp({node.number('Value')}, {node.number('Min', 0.0)}, {node.number('Max', 1.0)})")


def _hue_saturation(writer, node, _socket):
    change = ", ".join(node.number(name) for name in ("Hue", "Saturation", "Value"))
    return writer.new_color(f"hue_saturation({node.color('Color')}, vec3({change}), {node.number('Fac', 1.0)})")


def _brightness_contrast(writer, node, _socket):
    contrast = node.number("Contrast")
    return writer.new_color(
        f"max((1.0 + {contrast}) * {node.color('Color')} + {node.number('Bright')} - 0.5 * {contrast}, 0.0)")


def _gamma(writer, node, _socket):
    return writer.new_color(f"gamma({node.color('Color')}, {node.number('Gamma')})")


def _invert(writer, node, _socket):
    color = writer.new_color(node.color("Color")).code
    return writer.new_color(f"mix({color}, 1.0 - {color}, {node.number('Fac', 1.0)})")


def _gray(writer, node, _socket):
    return writer.new_number(f"gray({node.color('Color')})")


def _map_range(writer, node, _socket):
    if (node.properties["data_type"] != 'FLOAT_VECTOR'
            or node.properties.get("interpolation_type", 'LINEAR') != 'LINEAR'):
        raise Unsupported
    limits = [node.color(f"{name}_FLOAT3") for name in ("From_Min", "From_Max", "To_Min", "To_Max")]
    color = writer.new_color(f"map_range({node.color('Vector')}, {', '.join(limits)})")
    if not node.properties["clamp"]:
        return color
    low, high = limits[2:]
    return writer.new_color(f"clamp({color.code}, min({low}, {high}), max({low}, {high}))")


def _curves(writer, node, _socket):
    mapping = node.properties["mapping"]
    mapping.initialize()
    red, green, blue, combined = mapping.curves

    def evaluate(x):
        x = mapping.evaluate(combined, x)
        return *(mapping.evaluate(curve, x) for curve in (red, green, blue)), 1.0

    row = writer.table(node, evaluate)
    color = writer.new_color(node.color("Color")).code
    return writer.new_color(f"mix({color}, curves({row}, {color}), {node.number('Fac', 1.0)})")


def _ramp(writer, node, socket):
    ramp = node.properties["color_ramp"]
    row = writer.table(node, lambda x: tuple(ramp.evaluate(x)))
    found = f"table({row}, {node.number('Fac')})"
    return writer.new_color(f"{found}.rgb") if socket == "Color" else writer.new_number(f"{found}.a")


def _constant_number(writer, node, _socket):
    return writer.new_number(node.number("Value"))


def _constant_color(writer, node, _socket):
    return writer.new_color(node.color("Value"))


_NODES = {
    "ShaderNodeTexImage": _Writer.image,
    "ShaderNodeGroup": _Writer.group,
    "ShaderNodeMix": _mix,
    "ShaderNodeMath": _math,
    "ShaderNodeClamp": _clamp,
    "ShaderNodeHueSaturation": _hue_saturation,
    "ShaderNodeBrightContrast": _brightness_contrast,
    "ShaderNodeGamma": _gamma,
    "ShaderNodeInvert": _invert,
    "ShaderNodeRGBToBW": _gray,
    "ShaderNodeMapRange": _map_range,
    "ShaderNodeRGBCurve": _curves,
    "ShaderNodeValToRGB": _ramp,
    "ShaderNodeValue": _constant_number,
    "ShaderNodeRGB": _constant_color,
}


def _blend_functions(code):
    """The functions of the blend modes that the code uses."""
    functions = []
    for mode, component in _COMPONENTS.items():
        name = f"mix_{mode.lower()}"
        if f"{name}(" in code:
            functions += [
                f"float {name}_1(float f, float a, float b) {{ return {component}; }}",
                f"vec3 {name}(float f, vec3 a, vec3 b) {{ return vec3("
                + ", ".join(f"{name}_1(f, a.{part}, b.{part})" for part in "rgb") + "); }"]
    for mode, color in _HSV.items():
        name = f"mix_{mode.lower()}"
        if f"{name}(" in code:
            functions.append(
                f"vec3 {name}(float f, vec3 a, vec3 b) {{ vec3 x = to_hsv(a), y = to_hsv(b); return {color}; }}")
    return "\n".join(functions)
