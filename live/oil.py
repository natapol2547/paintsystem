"""Turns a picture into dabs of oil paint that follow its edges.

This is an anisotropic Kuwahara filter, after Kyprianidis et al.: every pixel looks at the eight sectors of an ellipse along
the nearest edge, and takes its color mostly from those with the least detail. Samples past a seam come from where the
surface goes on.
"""
from . import passes
from .glsl import COLOR, EDGES, READ
from .seams import WALK
from .smooth import blur

_SAMPLES = 6  # from the middle of the ellipse to its edge

_OIL = READ + COLOR + WALK + EDGES + f"""
const float OVERLAP = 0.33, NARROW = (OVERLAP + cos(radians(22.5))) / (sin(radians(22.5)) * sin(radians(22.5)));
void main() {{
  vec2 place = gl_FragCoord.xy * scale;
  vec2 away = distance_to_border(place);
  if (away.y < 0.0) {{
    result = vec4(0.0);  // the margins are filled afterwards
    return;
  }}
  vec3 edges = edges_at(place, radius * 0.25, scale);
  float detail = edges.x + edges.z;
  float stretch = detail > 1e-6 ? length(vec2(edges.x - edges.z, 2.0 * edges.y)) / detail : 0.0;
  vec2 along = along_edge(edges), across = vec2(-along.y, along.x);
  along *= radius * (1.0 + stretch);
  across *= radius / (1.0 + stretch);
  vec4 sums[8];
  vec3 squares[8];
  float clear = 0.0, covered = 0.0;
  for (int k = 0; k < 8; k++) {{
    sums[k] = vec4(0.0);
    squares[k] = vec3(0.0);
  }}
  for (int y = -{_SAMPLES}; y <= {_SAMPLES}; y++) for (int x = -{_SAMPLES}; x <= {_SAMPLES}; x++) {{
    vec2 at = vec2(x, y) / {_SAMPLES}.0;
    if (dot(at, at) > 1.0) continue;
    vec2 way = across * at.x + along * at.y;
    vec4 c = get_between(image, (length(way) < away.x ? place + way : walk(place, way, scale)) / full_size);
    vec3 color = to_screen(straight(c));
    float weights[8], total = 0.0;
    vec2 turned = at;
    for (int k = 0; k < 2; k++) {{
      vec2 bent = OVERLAP - NARROW * turned * turned;
      vec4 parts = max(vec4(turned.y + bent.x, -turned.x + bent.y, -turned.y + bent.x, turned.x + bent.y), 0.0);
      parts *= parts;
      for (int quarter = 0; quarter < 4; quarter++) weights[2 * quarter + k] = parts[quarter];
      total += dot(parts, vec4(1.0));
      turned = vec2(turned.x - turned.y, turned.x + turned.y) * sqrt(0.5);
    }}
    float weight = exp(-3.125 * dot(at, at)) / max(total, 1e-6);
    covered += weight * c.a;
    clear += weight * (1.0 - c.a);
    for (int k = 0; k < 8; k++) {{
      float part = weights[k] * weight * c.a;
      sums[k] += vec4(color, 1.0) * part;
      squares[k] += color * color * part;
    }}
  }}
  vec4 sum = vec4(0.0);
  for (int k = 0; k < 8; k++) {{
    if (sums[k].a <= 1e-6) continue;
    vec3 mean = sums[k].rgb / sums[k].a;
    float spread = dot(abs(squares[k] / sums[k].a - mean * mean), vec3(1.0));
    sum += vec4(mean, 1.0) / (1.0 + pow(1000.0 * spread, 0.5 * sharpness));
  }}
  float alpha = covered / (covered + clear);
  result = vec4(to_linear(sum.rgb / max(sum.a, 1e-12)) * alpha, alpha);
}}"""


def paint(image, size, *, radius, sharpness, is_data, seam_map):
    """The radius is in pixels of the full size, which is `size`."""
    scale = size[0] / image.width
    image = blur(image, radius / scale / (2.0 * _SAMPLES), seam_map)  # for what lies between the samples
    return passes.draw(
        _OIL, passes.size(image), {"image": image, **seam_map._asdict()}, full_size=tuple(map(float, size)),
        scale=scale, radius=radius, sharpness=sharpness, is_data=float(is_data))
