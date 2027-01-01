"""Draws into textures on the graphics card: one shader for every pixel of a picture."""
import gpu
import numpy as np
from gpu.types import GPUBatch, GPUFrameBuffer, GPUShaderCreateInfo, GPUTexture, GPUVertBuf, GPUVertFormat

VERTEX = "void main() { gl_Position = vec4(corner, 0.0, 1.0); }"

_shaders = {}
_triangle = None


def texture(pixels):
    """A texture from rows of RGBA."""
    height, width = pixels.shape[:2]
    return GPUTexture((width, height), format='RGBA32F', data=gpu.types.Buffer('FLOAT', pixels.size, pixels.ravel()))


def draw(source, size, textures, **constants):
    """Run a fragment shader, which writes to `result`, for every pixel of a new texture."""
    target = GPUTexture(size, format='RGBA16F')
    program = _shader(source, tuple(textures), tuple((_type(value), name) for name, value in constants.items()))
    with GPUFrameBuffer(color_slots=target).bind():
        gpu.state.viewport_set(0, 0, *size)
        gpu.state.blend_set('NONE')
        program.bind()
        # Backwards, because Blender 5.3 on OpenGL gives the first sampler the texture that is bound last.
        for name, image in reversed(textures.items()):
            program.uniform_sampler(name, image)
        for name, value in constants.items():
            program.uniform_float(name, value)
        _full_triangle().draw(program)
    return target


def read(image):
    """The pixels of a texture in one row of numbers."""
    buffer = image.read()
    buffer.dimensions = image.width * image.height * 4
    return np.asarray(buffer)


def clear():
    """Forget the shaders, which belong to the window they were made in."""
    global _triangle
    _shaders.clear()
    _triangle = None


def _type(value):
    return {2: 'VEC2', 4: 'VEC4'}[len(value)] if isinstance(value, tuple) else 'FLOAT'


def _shader(source, samplers, constants):
    key = source, samplers, constants
    if key not in _shaders:
        info = GPUShaderCreateInfo()
        for kind, name in constants:
            info.push_constant(kind, name)
        for slot, name in enumerate(samplers):
            info.sampler(slot, 'FLOAT_2D', name)
        info.vertex_in(0, 'VEC2', "corner")
        info.fragment_out(0, 'VEC4', "result")
        info.vertex_source(VERTEX)
        info.fragment_source(source)
        _shaders[key] = gpu.shader.create_from_info(info)
    return _shaders[key]


def _full_triangle():
    """A triangle that is larger than the picture, so that it covers all of it."""
    global _triangle
    if _triangle is None:
        layout = GPUVertFormat()
        layout.attr_add(id="corner", comp_type='F32', len=2, fetch_mode='FLOAT')
        corners = GPUVertBuf(len=3, format=layout)
        corners.attr_fill(id="corner", data=[(-1, -1), (3, -1), (-1, 3)])
        _triangle = GPUBatch(type='TRIS', buf=corners)
    return _triangle
