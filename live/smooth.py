"""Makes pictures softer or smaller."""
from . import passes
from .glsl import READ
from .seams import WALK

_RESIZE = READ + "void main() { result = get_between(image, gl_FragCoord.xy / to_size); }"
_BLUR = READ + WALK + """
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


def blur(image, radius, seam_map):
    """Blurs add up, so a few small ones with growing spaces between their samples make one of any size."""
    missing, number = radius ** 2, 0
    while missing > 0.0:
        space = 2 ** (number // 2)
        beside = min(missing / space ** 2 / 2.0, 0.25)
        image = passes.draw(
            _BLUR, passes.size(image), {"image": image, **seam_map._asdict()}, space=float(space), beside=beside)
        missing -= 2.0 * beside * space ** 2
        number += 1
    return image


def half(image):
    return resize(image, tuple(max((side + 1) // 2, 1) for side in passes.size(image)))


def resize(image, size):
    return passes.draw(_RESIZE, size, {"image": image}, to_size=tuple(map(float, size)))
