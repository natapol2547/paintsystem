"""Draws into textures on the graphics card: one shader for every pixel of a picture."""
from contextlib import suppress
from typing import NamedTuple

import bpy
import gpu
import numpy as np
from gpu.types import (
    GPUBatch, GPUFrameBuffer, GPUShaderCreateInfo, GPUStageInterfaceInfo, GPUTexture, GPUVertBuf, GPUVertFormat)


class Corners(NamedTuple):
    """A shader that puts the corners of shapes in their place, and what it hands on for every pixel in them."""
    source: str
    hands_on: tuple = ()


_AS_THEY_ARE = Corners("void main() { gl_Position = vec4(place, 0.0, 1.0); number = value; }", (('FLOAT', "number"),))
# Blender 5.3 on OpenGL writes the slot of every texture to the uniform at location 0. Without this one, that can be a
# sampler, which then reads another texture.
_OVERWRITTEN = """
#ifdef GPU_OPENGL
layout(location = 0) uniform int overwritten;
#endif
"""

_shaders = {}
_everywhere = None


def texture(pixels):
    """A texture from rows of RGBA."""
    height, width = pixels.shape[:2]
    return GPUTexture((width, height), format='RGBA32F', data=gpu.types.Buffer('FLOAT', pixels.size, pixels.ravel()))


def size(image):
    return image.width, image.height


def triangles(places, numbers=None):
    """Triangles to draw. Places go from 0 to 1."""
    return _batch('TRIS', places, np.zeros(len(places)) if numbers is None else numbers)


def lines(places, numbers):
    """Lines to draw, each with its own `number` in the shader. Places go from 0 to 1."""
    return _batch('LINES', places, numbers)


def draw(source, size, textures, *, shapes=None, corners=_AS_THEY_ARE, onto=None, blend='NONE', format='RGBA16F',
         **constants):
    """Run a fragment shader, which writes to `result`, for every pixel of a texture, or only those of shapes.

    The texture is a new one, or `onto`.
    """
    target = onto or GPUTexture(size, format=format)
    program = _shader(
        source, corners, tuple(textures), tuple((_type(value), name) for name, value in constants.items()))
    framebuffer = GPUFrameBuffer(color_slots=target)
    with framebuffer.bind():
        gpu.state.viewport_set(0, 0, *size)
        gpu.state.blend_set(blend)
        if shapes is not None and onto is None:
            framebuffer.clear(color=(0.0,) * 4)
        program.bind()
        for name, image in textures.items():
            with suppress(ValueError):  # the graphics card's compiler removes what the shader doesn't need
                program.uniform_sampler(name, image)
        for name, value in constants.items():
            with suppress(ValueError):
                program.uniform_float(name, value)
        (shapes or _whole_picture()).draw(program)
        gpu.state.blend_set('NONE')
    return target


def read(image):
    """The pixels of a texture in one row of numbers."""
    buffer = image.read()
    buffer.dimensions = image.width * image.height * 4
    return np.asarray(buffer)


def clear():
    """Forget the shaders, which belong to the window they were made in."""
    global _everywhere
    _shaders.clear()
    _everywhere = None


def _batch(kind, places, numbers):
    count, corners = places.shape[:2]
    layout = GPUVertFormat()
    layout.attr_add(id="place", comp_type='F32', len=2, fetch_mode='FLOAT')
    layout.attr_add(id="value", comp_type='F32', len=1, fetch_mode='FLOAT')
    points = GPUVertBuf(len=count * corners, format=layout)
    points.attr_fill(id="place", data=(places.reshape(-1, 2) * 2.0 - 1.0).astype(np.float32))
    points.attr_fill(id="value", data=np.repeat(numbers, corners).astype(np.float32))
    return GPUBatch(type=kind, buf=points)


def _type(value):
    return {2: 'VEC2', 4: 'VEC4'}[len(value)] if isinstance(value, tuple) else 'FLOAT'


def _shader(source, corners, samplers, constants):
    key = source, corners, samplers, constants
    if key not in _shaders:
        info = GPUShaderCreateInfo()
        for kind, name in constants:
            info.push_constant(kind, name)
        for slot, name in enumerate(samplers):
            info.sampler(slot, 'FLOAT_2D', name)
        between = GPUStageInterfaceInfo("between")
        for kind, name in corners.hands_on:
            between.flat(kind, name)
        info.vertex_in(0, 'VEC2', "place")
        info.vertex_in(1, 'FLOAT', "value")
        info.vertex_out(between)
        info.fragment_out(0, 'VEC4', "result")
        info.vertex_source(corners.source)
        info.fragment_source(_OVERWRITTEN + source if bpy.app.version >= (5, 3, 0) else source)
        _shaders[key] = gpu.shader.create_from_info(info)
    return _shaders[key]


def _whole_picture():
    """A triangle that is larger than the picture, so that it covers all of it."""
    global _everywhere
    if _everywhere is None:
        _everywhere = triangles(np.array([[(0.0, 0.0), (2.0, 0.0), (0.0, 2.0)]]))
    return _everywhere
