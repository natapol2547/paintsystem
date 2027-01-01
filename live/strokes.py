"""Paints a picture again with brush strokes, from large to small ones.

Each stroke has the color of the picture at its middle and follows the edges there. One that reaches over a seam is drawn
again on the other side: every pixel walks over the surface to the middle of the stroke, to see which part of it to show.
"""
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

import bpy
import numpy as np

from ..stack import images
from . import passes
from .glsl import COLOR, EDGES, READ
from .passes import Corners
from .seams import WALK
from .smooth import blur, half, resize

_DENSITY = 3.5  # strokes side by side in the length of one
_MOST = 250_000  # strokes of one length
_WIDTH = 1024  # strokes in a row of their textures
_LOOKS = 1 + 8  # at its own place, and in directions where it could reach over a seam
_SAME = 0.1  # how close two middles of a stroke are that count as one, compared to its length
_DETAIL = 0.04  # how much the color changes where small strokes go
_CELL = 256  # pixels of a stroke in the picture of a brush

_BEYOND_SEAMS = WALK + f"""
// The middle of a stroke as seen from around it, and how the stroke is turned there: an angle and a size, which is
// negative if it is mirrored, and 0 if there is nothing new to see. A stroke that would become much larger beyond a seam
// ends there.
void main() {{
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec2 place = texelFetch(places, ivec2(p.x, p.y / {_LOOKS}), 0).xy;
  vec2 away = distance_to_border(place);
  int look = p.y % {_LOOKS};
  result = vec4(place, 0.0, look == 0 && away.y >= 0.0 ? 1.0 : 0.0);
  if (look == 0 || away.y < 0.0 || away.x > reach) return;
  float angle = radians(360.0 / {_LOOKS - 1}.0) * float(look);
  vec2 way = vec2(cos(angle), sin(angle)) * reach;
  mat2 turned;
  vec2 middle = walk(place, way, 0.0, turned) - turned * way;
  float size = length(turned[0]);
  bool is_same = distance(middle, place) < {_SAME} * reach && distance(turned[0], vec2(1.0, 0.0)) < {_SAME};
  if (is_same || size > 2.0) return;
  result = vec4(middle, atan(turned[0].y, turned[0].x), size * sign(determinant(turned)));
}}"""
_STROKE = f"""
// A part of what is known about a stroke: its middle, here and where it is drawn, how it is turned there, or chances.
vec4 stroke(int id, int part) {{ return texelFetch(strokes, ivec2(id % {_WIDTH} * 3 + part, id / {_WIDTH}), 0); }}
"""
_FOLLOW_EDGES = READ + COLOR + WALK + EDGES + _STROKE + f"""
void main() {{
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec3 edges = edges_at(stroke(p.y * {_WIDTH} + p.x, 0).xy, space, scale);
  result = vec4(along_edge(edges), sqrt(edges.x + edges.z), 1.0);
}}"""
_CORNERS = Corners(READ + COLOR + WALK + _STROKE + f"""
void main() {{
  int id = int(value);
  vec4 middles = stroke(id, 0), chance = stroke(id, 2);
  vec4 edge = texelFetch(edges, ivec2(id % {_WIDTH}, id / {_WIDTH}), 0);
  vec4 c = get_between(image, walk(middles.xy, vec2(0.0), scale) / full_size);
  float angle = edge.z > 0.001 ? atan(edge.y, edge.x) + (chance.x * 2.0 - 1.0) * turn : chance.x * radians(360.0);
  if (chance.y > 0.5) angle += radians(180.0);
  float half_length = reach * (0.75 + 0.25 * chance.z);
  middle = middles.xy;
  beyond = middles.zw;
  along = vec2(cos(angle), sin(angle)) / half_length;
  number = floor(chance.w * brushes);
  float covered = detail > 0.0 ? smoothstep(0.5, 1.5, edge.z / detail) : 1.0;
  vec3 light = to_screen(straight(c)) * (1.0 + (fract(chance.w * brushes) * 2.0 - 1.0) * lightness);
  color = vec4(to_linear(light), c.a * covered);
  vec2 corner = mat2(-along.y, along.x, along.x, along.y) * place * half_length * half_length;
  vec2 at = beyond + mat2(stroke(id, 1)) * corner;
  gl_Position = color.a > 0.004 ? vec4(at / full_size * 2.0 - 1.0, 0.0, 1.0) : vec4(2.0, 2.0, 2.0, 1.0);
}}""", (('VEC2', "middle"), ('VEC2', "beyond"), ('VEC2', "along"), ('FLOAT', "number"), ('VEC4', "color")))
_PAINT = READ + WALK + """
// Whether a place where the walk to the middle of a stroke ended is close to it, without a border in between.
bool is_seen_from(vec2 place) {
  float left = distance(place, middle);
  return left < 0.1 || left < 0.25 * reach && (left < distance_to_border(place).x
    || distance(walk(place, middle - place, 0.0), middle) < 0.1);
}
void main() {
  vec2 place = gl_FragCoord.xy * scale;
  vec2 away = distance_to_border(place);
  if (away.y < 0.0) discard;
  vec2 way = beyond - place, end = beyond;
  mat2 turned = mat2(1.0);
  if (length(way) > away.x) end = walk(place, way, 0.0, turned);
  if (!is_seen_from(end)) discard;
  vec2 from_middle = end - turned * way - middle;
  vec2 part = vec2(along.x * from_middle.y - along.y * from_middle.x, dot(along, from_middle));
  if (any(greaterThan(abs(part), vec2(1.0)))) discard;
  vec2 cells = vec2(textureSize(brush, 0)) / cell;
  vec2 corner = vec2(mod(number, cells.x), floor(number / cells.x));
  vec2 at = clamp(part * 0.5 + 0.5, 0.5 / cell, 1.0 - 0.5 / cell);
  float covered = get_between(brush, (corner + at) / cells).r * color.a;
  result = vec4(color.rgb * covered, covered);
}"""


class _Strokes(NamedTuple):
    """Strokes of one length, in the order that they are painted in."""
    known: Any  # the texture that `stroke` reads
    rows: int
    shapes: Any


def paint(image, size, *, length, steps, brush, turn, lightness, seed, is_data, seam_map):
    """Lengths are in pixels of the full size, which is `size`."""
    scale = size[0] / image.width
    lengths = [length * 0.5 ** step for step in range(steps)]
    lengths = [length for length in lengths if size[0] * size[1] * (_DENSITY / length) ** 2 < _MOST]
    softer, radius = {}, 0.0
    for length in reversed(lengths):
        wanted = 0.06 * length / scale
        image = softer[length] = blur(image, (wanted ** 2 - radius ** 2) ** 0.5, seam_map)
        radius = wanted
    painted = resize(image, passes.size(image))
    common = {"full_size": tuple(map(float, size)), "scale": scale, "is_data": float(is_data)}
    for step, length in enumerate(lengths):
        strokes = _place(seam_map, size, length, (seed, step))
        textures = {"image": softer[length], "strokes": strokes.known, **seam_map._asdict()}
        edges = passes.draw(_FOLLOW_EDGES, (_WIDTH, strokes.rows), textures, space=0.07 * length, **common)
        masks, cell = _masks(brush, length / scale)
        passes.draw(
            _PAINT, passes.size(painted), {**textures, "edges": edges, "brush": masks}, shapes=strokes.shapes,
            corners=_CORNERS, onto=painted, blend='ALPHA_PREMULT', reach=length / 2.0, turn=turn, lightness=lightness,
            detail=0.0 if step < 2 else _DETAIL, cell=float(cell), brushes=masks.width * masks.height / cell ** 2,
            **common)
    return painted


def forget_places():
    """Give the seam maps free that the strokes were placed on."""
    _place.cache_clear()


def clear():
    forget_places()
    _mask_sizes.cache_clear()


@lru_cache(maxsize=24)
def _place(seam_map, size, length, seed):
    """Spread strokes evenly over the islands."""
    random = np.random.default_rng(seed)
    grid = [max(round(side * _DENSITY / length), 1) for side in size]
    cells = np.stack(np.meshgrid(*map(np.arange, grid)), axis=-1).reshape(-1, 2)
    places = random.permutation(cells + random.random(cells.shape)) / grid * size
    chances = random.random((len(places), 4))
    rows = -(-len(places) // _WIDTH)
    found = passes.read(passes.draw(
        _BEYOND_SEAMS, (_WIDTH, rows * _LOOKS), {"places": _table(places), **seam_map._asdict()}, format='RGBA32F',
        reach=0.55 * length))
    found = found.reshape(rows, _LOOKS, _WIDTH, 4).swapaxes(1, 2).reshape(-1, _LOOKS, 4)[:len(places)]
    middles, angles, scales = found[..., :2], found[..., 2], found[..., 3]
    sides, sizes = np.sign(scales), np.abs(scales)
    x, y = np.cos(angles) * sizes, np.sin(angles) * sizes
    turned = np.stack((x, y, -y * sides, x * sides), axis=-1)
    is_shown = scales != 0.0
    _drop_same(np.concatenate((middles / length, turned), axis=-1) / _SAME, is_shown)
    numbers, looks = np.nonzero(is_shown)
    known = np.concatenate((places[numbers], middles[numbers, looks], turned[numbers, looks], chances[numbers]), axis=1)
    corners = np.array([(0, 0), (1, 0), (1, 1), (0, 0), (1, 1), (0, 1)]).reshape(2, 3, 2)
    shapes = passes.triangles(np.tile(corners, (len(known), 1, 1)), np.arange(len(known)).repeat(2))
    table = _table(known)
    return _Strokes(table, table.height, shapes)


def _drop_same(looks, is_shown):
    """Show only the first of the looks in each row that are closer than 1 to each other."""
    rows = np.nonzero(is_shown[:, 1:].any(axis=1))[0]
    looks, shown = looks[rows], is_shown[rows]
    for number in range(2, _LOOKS):
        is_same = (np.abs(looks[:, 1:number] - looks[:, number:number + 1]) < 1.0).all(axis=-1)
        shown[:, number] &= ~(is_same & shown[:, 1:number]).any(axis=1)
    is_shown[rows] = shown


def _table(rows):
    """A texture with a row of numbers for each stroke."""
    parts = -(-rows.shape[1] // 4)
    table = np.zeros((max(-(-len(rows) // _WIDTH), 1) * _WIDTH, parts * 4), np.float32)
    table[:len(rows), :rows.shape[1]] = rows
    return passes.texture(table.reshape(-1, _WIDTH * parts, 4))


def _masks(brush, length):
    """The strokes of a brush side by side, for a length in pixels, and the size of each."""
    sizes = _mask_sizes(brush)
    return next((masks for masks in reversed(sizes) if masks[1] >= length), sizes[0])


@lru_cache
def _mask_sizes(brush):
    image = bpy.data.images.load(str(Path(__file__).parent / "brushes" / f"{brush.lower()}.png"))
    try:
        image.colorspace_settings.name = 'Non-Color'
        masks, cell = passes.texture(images.read(image)), _CELL
    finally:
        bpy.data.images.remove(image)
    sizes = [(masks, cell)]
    while cell > 8:
        masks, cell = half(masks), cell // 2
        sizes.append((masks, cell))
    return sizes
