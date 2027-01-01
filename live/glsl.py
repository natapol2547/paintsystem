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
