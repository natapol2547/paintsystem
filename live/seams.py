"""Lets filters read across the seams of a UV map.

The seam map holds the nearest border of an island for every pixel. Each border knows where the surface goes on, so a
shader can walk over the surface from any place on the texture.
"""
from typing import Any, NamedTuple

import numpy as np

from . import passes

WIDTH = 1024  # borders in a row of their texture
_STEPS = 32  # between two places, at most

_BORDERS = f"""
// A part of what is known about a border: its ends, how a direction turns across it, or where its start leads.
vec4 border(int id, int part) {{ return texelFetch(borders, ivec2(id % {WIDTH} * 3 + part, id / {WIDTH}), 0); }}
// How far a place is from a border, and how far on the inner side of its line.
vec2 distance_to(int id, vec2 place) {{
  vec4 ends = border(id, 0);
  vec2 along = ends.zw - ends.xy, way = place - ends.xy;
  float part = clamp(dot(way, along) / dot(along, along), 0.0, 1.0);
  return vec2(length(way - part * along), (along.x * way.y - along.y * way.x) / length(along));
}}
"""
WALK = _BORDERS + f"""
int border_at(vec2 place) {{
  return int(texelFetch(nearest, clamp(ivec2(floor(place)), ivec2(0), textureSize(nearest, 0) - 1), 0).r) - 1;
}}
// As in `distance_to`, for the nearest border.
vec2 distance_to_border(vec2 place) {{
  int id = border_at(place);
  return id < 0 ? vec2(1e9) : distance_to(id, place);
}}
vec2 inward(int id) {{
  vec4 ends = border(id, 0);
  return normalize(vec2(ends.y - ends.w, ends.z - ends.x));
}}
// The part of a way that leads to where it crosses a border, or 2 if it doesn't.
float crossing(int id, vec2 place, vec2 way) {{
  float outward = -dot(way, inward(id));
  if (outward <= 0.0) return 2.0;
  float part = max(distance_to(id, place).y, 0.0) / outward;
  vec4 ends = border(id, 0);
  vec2 along = ends.zw - ends.xy;
  float at = dot(place + way * part - ends.xy, along) / dot(along, along);
  return at >= 0.0 && at <= 1.0 ? part : 2.0;
}}
// Move a place on either side of a border away from it, so far that the four pixels around it are on the same side.
vec2 keep_off(int id, vec2 place, float pixel) {{
  float away = distance_to(id, place).y, closest = dot(abs(inward(id)), vec2(pixel));
  return place + inward(id) * max(closest - abs(away), 0.0) * (away < -0.01 ? -1.0 : 1.0);
}}
// Where a way over the surface ends. In the gaps between islands, it starts where the nearest border leads.
// The end keeps off borders, so that a color mixed from four pixels of this size has nothing from outside in it.
// `turned` is how directions at the start look at the end.
vec2 walk(vec2 place, vec2 way, float pixel, out mat2 turned) {{
  turned = mat2(1.0);
  vec2 inside = vec2(0.0);  // from the last border to a pixel that surely belongs to the island
  for (int i = 0; i < {_STEPS}; i++) {{
    int id = border_at(place + inside);
    if (id < 0) return place + way;
    vec2 away = distance_to(id, place);
    // After the start, this can also be the border of an island that touches the right one.
    bool is_inside = away.y >= (i == 0 ? -0.01 : -0.75);
    if (is_inside) {{
      float left = length(way);
      if (left <= away.x) return keep_off(id, place + way, pixel);
      float open = max(away.x, 1.0) / left;
      float part = crossing(id, place, way);
      bool crosses = part <= min(4.0 * open, 1.0);
      part = crosses ? part : min(open, 1.0);
      place += way * part;
      way *= 1.0 - part;
      if (!crosses) continue;
    }}
    vec4 across = border(id, 1);
    mat2 turn = mat2(across.xy, across.zw);
    place = border(id, 2).xy + turn * (place - border(id, 0).xy);
    way = turn * way;
    turned = turn * turned;
    inside = -0.75 * normalize(turn * inward(id));
  }}
  return place;
}}
vec2 walk(vec2 place, vec2 way, float pixel) {{
  mat2 turned;
  return walk(place, way, pixel, turned);
}}
"""
_COUNT = "void main() { result = vec4(1.0); }"
# An edge inside of another island that lies over it isn't a border there.
_START = _BORDERS + """
float faces_at(vec2 place) {
  return texelFetch(faces, clamp(ivec2(floor(place)), ivec2(0), textureSize(faces, 0) - 1), 0).r;
}
void main() {
  vec4 ends = border(int(number) - 1, 0);
  vec2 along = normalize(ends.zw - ends.xy), inward = vec2(-along.y, along.x);
  if (faces_at(gl_FragCoord.xy) > 1.5 && faces_at(gl_FragCoord.xy - 2.0 * inward) > 0.5) discard;
  result = vec4(number);
}"""
_SPREAD = _BORDERS + """
// Two rules for borders that are equally far. Where islands touch, take the one that the place is inside of.
// At a corner, take the one whose line is farther away, because only that one tells if the place is outside.
float nearness(int id, vec2 place) {
  vec2 away = distance_to(id, place);
  return away.x - 0.01 * abs(away.y) - (away.y >= 0.0 ? 0.01 : 0.0);
}
void main() {
  float best = 1e9;
  result = vec4(0.0);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    ivec2 at = ivec2(gl_FragCoord.xy) + ivec2(x, y) * int(jump);
    if (any(lessThan(at, ivec2(0))) || any(greaterThanEqual(at, textureSize(found, 0)))) continue;
    float id = texelFetch(found, at, 0).r;
    if (id == 0.0) continue;
    float away = nearness(int(id) - 1, gl_FragCoord.xy);
    if (away < best) {
      best = away;
      result.r = id;
    }
  }
}"""

# Where islands overlap, the nearest border can be one that the place is outside of, although it is on a face.
_LEAVE_OUT_OTHERS = _BORDERS + """
void main() {
  ivec2 p = ivec2(gl_FragCoord.xy);
  result = texelFetch(nearest, p, 0);
  bool is_outside = result.r > 0.0 && distance_to(int(result.r) - 1, gl_FragCoord.xy).y < -0.1;
  if (is_outside && texelFetch(faces, p, 0).r > 0.5) result.r = 0.0;
}"""


class Seams(NamedTuple):
    """Textures for shaders with WALK, where places are in pixels of `nearest`."""
    borders: Any
    nearest: Any


def draw(islands, size):
    """The seam map of islands that were found with the same size."""
    count = len(islands.borders)
    if not count:
        nothing = passes.texture(np.zeros((1, 1, 4), np.float32))
        return Seams(nothing, nothing)
    rows = np.zeros((-(-count // WIDTH) * WIDTH, 12), np.float32)
    rows[:count] = islands.borders
    known = passes.texture(rows.reshape(-1, WIDTH * 3, 4))
    faces = passes.draw(_COUNT, size, {}, shapes=passes.triangles(islands.triangles / size), blend='ADDITIVE')
    lines = islands.borders[:, :4].reshape(-1, 2, 2)
    along = lines[:, 1] - lines[:, 0]
    inward = (along / np.linalg.norm(along, axis=1, keepdims=True))[:, ::-1] * (-1, 1)
    lines = passes.lines((lines + inward[:, None] * 0.5) / size, np.arange(count) + 1)
    nearest = passes.draw(_START, size, {"borders": known, "faces": faces}, shapes=lines, format='R32F')
    jump = 2 ** int(np.ceil(np.log2(max(size))))
    while jump > 1:
        jump //= 2
        nearest = _spread(known, nearest, jump)
    nearest = _spread(known, nearest, 1)
    return Seams(known, passes.draw(
        _LEAVE_OUT_OTHERS, size, {"borders": known, "nearest": nearest, "faces": faces}, format='R32F'))


def _spread(known, nearest, jump):
    return passes.draw(
        _SPREAD, (nearest.width, nearest.height), {"borders": known, "found": nearest}, format='R32F', jump=float(jump))
