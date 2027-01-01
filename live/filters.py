"""Filters, as chains of draws. Colors are linear and multiplied by alpha, so that transparent pixels add nothing."""
from . import oil, passes, strokes
from .glsl import COLOR, READ
from .seams import WALK
from .smooth import blur, half

_FILL_MARGINS = READ + WALK + """
void main() {
  vec2 size = vec2(textureSize(nearest, 0)), scale = size / vec2(textureSize(image, 0));
  vec2 place = gl_FragCoord.xy * scale;
  result = get(image, ivec2(gl_FragCoord.xy));
  vec2 away = distance_to_border(place);
  if (away.y >= 0.0) return;
  if (away.x > margin) {
    result = vec4(0.0);
    return;
  }
  vec2 at = walk(place, vec2(0.0), scale.x) / scale - 0.5;
  vec2 corner = floor(at), part = at - corner;
  vec4 sum = vec4(0.0);
  float total = 0.0;
  for (int i = 0; i < 4; i++) {
    vec2 to = vec2(i % 2, i / 2);
    vec2 weights = mix(1.0 - part, part, to);
    // The pixels of other margins can have any color.
    float weight = weights.x * weights.y * (distance_to_border((corner + to + 0.5) * scale).y >= 0.0 ? 1.0 : 0.0);
    sum += get(image, ivec2(corner + to)) * weight;
    total += weight;
  }
  if (total > 0.0) result = sum / total;
}"""
_SHARPEN = COLOR + """
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 c = texelFetch(image, p, 0);
  vec3 color = to_screen(straight(c));
  color += (color - to_screen(straight(texelFetch(blurred, p, 0)))) * amount;
  result = vec4(to_linear(color) * c.a, c.a);
}"""
_FILL = READ + """
void main() {
  vec4 c = texelFetch(image, ivec2(gl_FragCoord.xy), 0);
  vec4 around = get_between(smaller, gl_FragCoord.xy / to_size);
  result = around.a > 0.0 ? c + around / around.a * (1.0 - c.a) : c;
}"""
_STORE = COLOR + """
void main() {
  vec4 c = texelFetch(image, ivec2(gl_FragCoord.xy), 0);
  result = vec4(to_screen(straight(c)), c.a);
}"""


def apply(layer, image, size, is_data, seam_map):
    """What a filter layer makes of an image. Its settings are for the full size, and the image can be smaller."""
    image = fill_margins(image, seam_map)
    scale = image.width / size[0]
    match layer.filter:
        case 'BLUR':
            made = blur(image, layer.radius * scale, seam_map)
        case 'SHARPEN':
            made = sharpen(image, layer.amount, layer.sharpen_radius * scale, is_data, seam_map)
        case 'STROKES':
            made = strokes.paint(
                image, size, length=layer.stroke_size / 100.0 * (size[0] * size[1]) ** 0.5, steps=layer.stroke_steps,
                brush=layer.brush, turn=layer.stroke_turn, lightness=layer.stroke_lightness, seed=layer.seed,
                is_data=is_data, seam_map=seam_map)
        case 'OIL':
            made = oil.paint(
                image, size, radius=layer.oil_radius, sharpness=layer.oil_sharpness, is_data=is_data, seam_map=seam_map)
    return fill_margins(made, seam_map)


def fill_margins(image, seam_map, margin=1e9):
    """Give the pixels between the islands the color from where the surface goes on.

    Those farther away than `margin`, in pixels of the seam map, become transparent.
    """
    return passes.draw(
        _FILL_MARGINS, passes.size(image), {"image": image, **seam_map._asdict()}, margin=float(margin))


def sharpen(image, amount, radius, is_data, seam_map):
    """Push colors away from those around them. The alpha stays the same."""
    blurred = blur(image, radius, seam_map)
    return passes.draw(
        _SHARPEN, passes.size(image), {"image": image, "blurred": blurred}, amount=amount, is_data=float(is_data))


def fill_gaps(image):
    """Fill what is transparent with the colors around it."""
    levels = [image]
    while max(passes.size(levels[-1])) > 1:
        levels.append(half(levels[-1]))
    filled = levels.pop()
    for level in reversed(levels):
        size = passes.size(level)
        filled = passes.draw(_FILL, size, {"image": level, "smaller": filled}, to_size=tuple(map(float, size)))
    return filled


def stored(image, is_data):
    """The pixels as an image of Blender holds them: not multiplied by alpha, and for the screen unless it is data."""
    return passes.read(passes.draw(_STORE, passes.size(image), {"image": image}, is_data=float(is_data)))
