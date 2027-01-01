"""Filters, as chains of draws. Colors are linear and multiplied by alpha, so that transparent pixels add nothing."""
from . import passes, seams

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
_FILL_MARGINS = _READ + seams.WALK + """
void main() {
  vec2 size = vec2(textureSize(nearest, 0)), scale = size / vec2(textureSize(image, 0));
  vec2 place = gl_FragCoord.xy * scale;
  result = distance_to_border(place).y >= 0.0
    ? get(image, ivec2(gl_FragCoord.xy)) : get_between(image, walk(place, vec2(0.0), scale.x) / size);
}"""
_BLUR = _READ + seams.WALK + """
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec2 size = vec2(textureSize(nearest, 0)), scale = size / vec2(textureSize(image, 0));
  vec2 place = gl_FragCoord.xy * scale;
  vec2 away = distance_to_border(place);
  result = get(image, p);
  if (away.y < 0.0 && away.x > 1.5 * scale.x) return;  // only the edge of a gap mixes into the islands
  vec3 weights = vec3(beside, 1.0 - 2.0 * beside, beside);
  result *= weights.y * weights.y;
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    if (x == 0 && y == 0) continue;
    vec2 way = vec2(x, y) * space;
    result += weights[x + 1] * weights[y + 1] * (away.y > 0.0 && length(way * scale) < away.x
      ? get(image, p + ivec2(way)) : get_between(image, walk(place, way * scale, scale.x) / size));
  }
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


def apply(layer, image, scale, is_data, seam_map):
    """What a filter layer makes of an image. The scale is that of the image compared to the full size."""
    image = fill_margins(image, seam_map)
    match layer.filter:
        case 'BLUR':
            made = blur(image, layer.radius * scale, seam_map)
        case 'SHARPEN':
            made = sharpen(image, layer.amount, layer.sharpen_radius * scale, is_data, seam_map)
    return fill_margins(made, seam_map)


def fill_margins(image, seam_map):
    """Give every pixel between the islands the color from where the surface goes on."""
    return passes.draw(_FILL_MARGINS, _size(image), {"image": image, **seam_map._asdict()})


def blur(image, radius, seam_map):
    """Blurs add up, so a few small ones with growing spaces between their samples make one of any size."""
    missing, number = radius ** 2, 0
    while missing > 0.0:
        space = 2 ** (number // 2)
        beside = min(missing / space ** 2 / 2.0, 0.25)
        image = passes.draw(
            _BLUR, _size(image), {"image": image, **seam_map._asdict()}, space=float(space), beside=beside)
        missing -= 2.0 * beside * space ** 2
        number += 1
    return image


def sharpen(image, amount, radius, is_data, seam_map):
    """Push colors away from those around them. The alpha stays the same."""
    blurred = blur(image, radius, seam_map)
    return passes.draw(
        _SHARPEN, _size(image), {"image": image, "blurred": blurred}, amount=amount, is_data=float(is_data))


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
