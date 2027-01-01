"""Filters, as chains of draws. Colors are linear and multiplied by alpha, so that transparent pixels add nothing."""
from math import sqrt

from . import passes

WIDEST = 16.0  # a wider blur is made on a smaller picture, which takes less time and looks the same

_READ = """
vec4 get(sampler2D image, ivec2 p) { return texelFetch(image, clamp(p, ivec2(0), textureSize(image, 0) - 1), 0); }
vec4 get_between(sampler2D image, vec2 uv) {
  vec2 p = uv * vec2(textureSize(image, 0)) - 0.5;
  ivec2 corner = ivec2(floor(p));
  vec2 part = p - vec2(corner);
  return mix(
    mix(get(image, corner), get(image, corner + ivec2(1, 0)), part.x),
    mix(get(image, corner + ivec2(0, 1)), get(image, corner + ivec2(1, 1)), part.x), part.y);
}
"""
_COLOR = """
vec3 straight(vec4 c) { return c.a > 0.0 ? c.rgb / c.a : vec3(0.0); }
float encode(float c) { return c < 0.0031308 ? max(c, 0.0) * 12.92 : 1.055 * pow(c, 1.0 / 2.4) - 0.055; }
float decode(float c) { return c < 0.04045 ? max(c, 0.0) / 12.92 : pow((c + 0.055) / 1.055, 2.4); }
vec3 to_screen(vec3 c) { return is_data > 0.5 ? c : vec3(encode(c.r), encode(c.g), encode(c.b)); }
vec3 to_linear(vec3 c) { return is_data > 0.5 ? max(c, 0.0) : vec3(decode(c.r), decode(c.g), decode(c.b)); }
"""
_RESIZE = _READ + "void main() { result = get_between(image, gl_FragCoord.xy / to_size); }"
_BLUR = _READ + """
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 sum = vec4(0.0);
  float total = 0.0;
  int reach = int(ceil(radius * 3.0));
  for (int i = -reach; i <= reach; i++) {
    float weight = exp(-0.5 * float(i * i) / (radius * radius));
    sum += get(image, p + i * ivec2(axis)) * weight;
    total += weight;
  }
  result = sum / total;
}"""
_SHARPEN = _COLOR + """
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 c = texelFetch(image, p, 0);
  vec3 color = to_screen(straight(c));
  color += (color - to_screen(straight(texelFetch(blurred, p, 0)))) * amount;
  result = vec4(to_linear(color) * c.a, c.a);
}"""
_FILL = _READ + """
void main() {
  vec4 c = texelFetch(image, ivec2(gl_FragCoord.xy), 0);
  vec4 around = get_between(smaller, gl_FragCoord.xy / to_size);
  result = around.a > 0.0 ? c + around / around.a * (1.0 - c.a) : c;
}"""
_STORE = _COLOR + """
void main() {
  vec4 c = texelFetch(image, ivec2(gl_FragCoord.xy), 0);
  result = vec4(to_screen(straight(c)), c.a);
}"""


def apply(layer, image, scale, is_data):
    """What a filter layer makes of an image. The scale is that of the image compared to the full size."""
    match layer.filter:
        case 'BLUR':
            return blur(image, layer.radius * scale)
        case 'SHARPEN':
            return sharpen(image, layer.amount, layer.sharpen_radius * scale, is_data)


def blur(image, radius):
    size = _size(image)
    small, step = image, 1
    while radius / step > WIDEST:
        small, step = _half(small), 2 * step
    # Making the picture smaller and larger again blurs it a little too.
    radius = sqrt(radius ** 2 - (step ** 2 - 1) / 12 - (step ** 2 / 6 if step > 1 else 0)) / step
    for axis in ((1.0, 0.0), (0.0, 1.0)):
        small = passes.draw(_BLUR, _size(small), {"image": small}, radius=radius, axis=axis)
    return small if step == 1 else _resize(small, size)


def sharpen(image, amount, radius, is_data):
    """Push colors away from those around them. The alpha stays the same."""
    return passes.draw(
        _SHARPEN, _size(image), {"image": image, "blurred": blur(image, radius)}, amount=amount, is_data=float(is_data))


def fill_gaps(image):
    """Fill what is transparent with the colors around it."""
    levels = [image]
    while max(_size(levels[-1])) > 1:
        levels.append(_half(levels[-1]))
    filled = levels.pop()
    for level in reversed(levels):
        size = _size(level)
        filled = passes.draw(_FILL, size, {"image": level, "smaller": filled}, to_size=tuple(map(float, size)))
    return filled


def stored(image, is_data):
    """The pixels as an image of Blender holds them: not multiplied by alpha, and for the screen unless it is data."""
    return passes.read(passes.draw(_STORE, _size(image), {"image": image}, is_data=float(is_data)))


def _half(image):
    return _resize(image, tuple(max((side + 1) // 2, 1) for side in _size(image)))


def _resize(image, size):
    return passes.draw(_RESIZE, size, {"image": image}, to_size=tuple(map(float, size)))


def _size(image):
    return image.width, image.height
