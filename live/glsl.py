"""Functions for the shaders of filters. Colors are linear and multiplied by alpha."""

READ = """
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
COLOR = """
vec3 straight(vec4 c) { return c.a > 0.0 ? c.rgb / c.a : vec3(0.0); }
float encode(float c) { return c < 0.0031308 ? max(c, 0.0) * 12.92 : 1.055 * pow(c, 1.0 / 2.4) - 0.055; }
float decode(float c) { return c < 0.04045 ? max(c, 0.0) / 12.92 : pow((c + 0.055) / 1.055, 2.4); }
vec3 to_screen(vec3 c) { return is_data > 0.5 ? c : vec3(encode(c.r), encode(c.g), encode(c.b)); }
vec3 to_linear(vec3 c) { return is_data > 0.5 ? max(c, 0.0) : vec3(decode(c.r), decode(c.g), decode(c.b)); }
"""
# For shaders with READ, COLOR and WALK. Places are in pixels of the full size.
EDGES = """
// How the color changes around a place, as a structure tensor: xx, xy and yy.
vec3 edges_at(vec2 place, float space, float pixel) {
  bool is_near = distance_to_border(place).x < 3.0 * space;
  vec4 colors[25];
  for (int i = 0; i < 25; i++) {
    vec2 way = (vec2(i % 5, i / 5) - 2.0) * space;
    vec4 c = get_between(image, (is_near ? walk(place, way, pixel) : place + way) / full_size);
    colors[i] = vec4(to_screen(straight(c)) * c.a, c.a);
  }
  vec4 sum = vec4(0.0);
  for (int i = 0; i < 16; i++) {
    int k = i / 4 * 5 + i % 4;
    vec4 x = (colors[k + 1] - colors[k] + colors[k + 6] - colors[k + 5]) * 0.5;
    vec4 y = (colors[k + 5] - colors[k] + colors[k + 6] - colors[k + 1]) * 0.5;
    vec2 away = vec2(i % 4, i / 4) - 1.5;
    sum += exp(-0.4 * dot(away, away)) * vec4(dot(x, x), dot(x, y), dot(y, y), 1.0);
  }
  return sum.xyz / sum.w;
}
vec2 along_edge(vec3 edges) {
  float angle = 0.5 * atan(2.0 * edges.y, edges.x - edges.z);
  return vec2(-sin(angle), cos(angle));
}
"""
