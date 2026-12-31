"""Colors as hue, saturation and value or lightness, all from 0 to 1. Takes numbers or numpy arrays.

HSV and HSL are what Blender's color picker uses. In Okhsl, colors of the same lightness also look equally light. It is
Björn Ottosson's, see https://bottosson.github.io/posts/colorpicker/. That part follows his ok_color.h, which has this
license:

Copyright (c) 2021 Björn Ottosson

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
import colorsys
from typing import Callable, NamedTuple

import numpy as np

TURN = 2.0 * np.pi


class Model(NamedTuple):
    to_rgb: Callable  # from (hue, saturation, value or lightness) to sRGB, in the last axis
    from_rgb: Callable  # of one color


def _full(hue):
    """The most colorful sRGB color of each hue."""
    return np.clip(np.abs((np.asarray(hue)[..., None] * 6.0 + (0.0, 4.0, 2.0)) % 6.0 - 3.0) - 1.0, 0.0, 1.0)


def _hsv_to_rgb(hue, saturation, value):
    saturation, value = np.asarray(saturation)[..., None], np.asarray(value)[..., None]
    return value * (1.0 - saturation + saturation * _full(hue))


def _hsl_to_rgb(hue, saturation, lightness):
    saturation, lightness = np.asarray(saturation)[..., None], np.asarray(lightness)[..., None]
    return lightness + saturation * (1.0 - np.abs(2.0 * lightness - 1.0)) * (_full(hue) - 0.5)


def _rgb_to_hsl(rgb):
    hue, lightness, saturation = colorsys.rgb_to_hls(*rgb)
    return hue, saturation, lightness


# OKLab, the color space below Okhsl, from https://bottosson.github.io/posts/oklab/
_CONES_FROM_RGB = np.array((
    (0.4122214708, 0.5363325363, 0.0514459929),
    (0.2119034982, 0.6806995451, 0.1073969566),
    (0.0883024619, 0.2817188376, 0.6299787005)))
_LAB_FROM_CONES = np.array((
    (0.2104542553, 0.7936177850, -0.0040720468),
    (1.9779984951, -2.4285922050, 0.4505937099),
    (0.0259040371, 0.7827717662, -0.8086757660)))
_RGB_FROM_CONES = np.linalg.inv(_CONES_FROM_RGB)
_CONES_FROM_LAB = np.linalg.inv(_LAB_FROM_CONES)


def _to_linear(srgb):
    srgb = np.asarray(srgb, dtype=float)
    return np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)


def _to_srgb(linear):
    linear = np.clip(linear, 0.0, 1.0)
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1.0 / 2.4) - 0.055)


def _rgb_to_lab(rgb):
    return np.cbrt(_to_linear(rgb) @ _CONES_FROM_RGB.T) @ _LAB_FROM_CONES.T


def _find_cusps(steps=256):
    """The hue, lightness and chroma of the most colorful sRGB colors, sorted by hue."""
    lab = _rgb_to_lab(_full(np.arange(6 * steps) / (6 * steps)))
    hue = np.arctan2(lab[:, 2], lab[:, 1]) / TURN % 1.0
    order = np.argsort(hue)
    hue, lightness, chroma = hue[order], lab[order, 0], np.hypot(lab[order, 1], lab[order, 2])
    return np.r_[hue[-1] - 1.0, hue, hue[0] + 1.0], np.r_[lightness[-1], lightness, lightness[0]], np.r_[
        chroma[-1], chroma, chroma[0]]


_CUSPS = _find_cusps()

_K1, _K2 = 0.206, 0.03
_K3 = (1.0 + _K1) / (1.0 + _K2)


def _lightness_to_lab(lightness):
    return (lightness * lightness + _K1 * lightness) / (_K3 * (lightness + _K2))


def _lightness_from_lab(lab_lightness):
    k = _K3 * lab_lightness - _K1
    return 0.5 * (k + np.sqrt(k * k + 4.0 * _K2 * _K3 * lab_lightness))


def _highest_chroma(lightness, cone_slopes, cusp_lightness, cusp_chroma):
    """Where sRGB ends for a hue and lightness."""
    dark = cusp_chroma * lightness / cusp_lightness
    is_dark = lightness < cusp_lightness
    lightness = np.maximum(lightness, cusp_lightness)
    chroma = cusp_chroma * (1.0 - lightness) / (1.0 - cusp_lightness)
    for _step in range(2):  # of Halley's method, to the point where a channel reaches 1
        cones = lightness[..., None] + chroma[..., None] * cone_slopes
        over = cones * cones * cones @ _RGB_FROM_CONES.T - 1.0
        slope = 3.0 * cone_slopes * cones * cones @ _RGB_FROM_CONES.T
        bend = 6.0 * cone_slopes * cone_slopes * cones @ _RGB_FROM_CONES.T
        step = slope / (slope * slope - 0.5 * over * bend)
        chroma = chroma + np.where(step >= 0.0, -over * step, np.inf).min(axis=-1)
    return np.where(is_dark, dark, chroma)


def _okhsl_chromas(lab_lightness, hue):
    """The chroma at a saturation of 0 (how fast it rises), 0.8 and 1."""
    a, b = np.cos(TURN * hue), np.sin(TURN * hue)
    cusp_lightness, cusp_chroma = np.interp(hue, _CUSPS[0], _CUSPS[1]), np.interp(hue, _CUSPS[0], _CUSPS[2])
    cone_slopes = np.stack((a, b), axis=-1) @ _CONES_FROM_LAB[:, 1:].T
    highest = _highest_chroma(lab_lightness, cone_slopes, cusp_lightness, cusp_chroma)

    darkness = 1.0 - lab_lightness
    triangle = np.minimum(
        lab_lightness * cusp_chroma / cusp_lightness, darkness * cusp_chroma / (1.0 - cusp_lightness))
    middle_s = 0.11516993 + 1.0 / (
        7.44778970 + 4.15901240 * b + a * (-2.19557347 + 1.75198401 * b + a * (
            -2.13704948 - 10.02301043 * b + a * (-4.24894561 + 5.38770819 * b + 4.69891013 * a))))
    middle_t = 0.11239642 + 1.0 / (
        1.61320320 - 0.68124379 * b + a * (0.40370612 + 0.90148123 * b + a * (
            -0.27087943 + 0.61223990 * b + a * (0.00299215 - 0.45399568 * b - 0.14661872 * a))))
    middle = 0.9 * highest / triangle * ((lab_lightness * middle_s) ** -4 + (darkness * middle_t) ** -4) ** -0.25
    lowest = ((lab_lightness * 0.4) ** -2 + (darkness * 0.8) ** -2) ** -0.5
    return lowest, middle, highest


def _okhsl_to_rgb(hue, saturation, lightness):
    hue, saturation, lightness = np.broadcast_arrays(hue, saturation, lightness)
    lab_lightness = _lightness_to_lab(np.clip(lightness, 1e-4, 1.0 - 1e-4))
    lowest, middle, highest = _okhsl_chromas(lab_lightness, hue)
    inner, outer = saturation / 0.8, (saturation - 0.8) / 0.2
    inner_slope, outer_slope = 0.8 * lowest, 0.2 * middle * middle / (0.64 * lowest)
    chroma = np.where(
        saturation < 0.8,
        inner * inner_slope / (1.0 - (1.0 - inner_slope / middle) * inner),
        middle + outer * outer_slope / (1.0 - (1.0 - outer_slope / (highest - middle)) * outer))
    lab = np.stack((lab_lightness, chroma * np.cos(TURN * hue), chroma * np.sin(TURN * hue)), axis=-1)
    rgb = _to_srgb((lab @ _CONES_FROM_LAB.T) ** 3 @ _RGB_FROM_CONES.T)
    lightness = lightness[..., None]
    return np.where((lightness <= 0.0) | (lightness >= 1.0), lightness, rgb)


def _rgb_to_okhsl(rgb):
    lab_lightness, a, b = _rgb_to_lab(rgb)
    lightness = float(_lightness_from_lab(lab_lightness))
    chroma = np.hypot(a, b)
    if chroma < 1e-5:
        return 0.0, 0.0, lightness
    hue = np.arctan2(b, a) / TURN % 1.0
    lowest, middle, highest = _okhsl_chromas(lab_lightness, hue)
    inner_slope, outer_slope = 0.8 * lowest, 0.2 * middle * middle / (0.64 * lowest)
    if chroma < middle:
        saturation = 0.8 * chroma / (inner_slope + (1.0 - inner_slope / middle) * chroma)
    else:
        outer = chroma - middle
        saturation = 0.8 + 0.2 * outer / (outer_slope + (1.0 - outer_slope / (highest - middle)) * outer)
    return float(hue), float(np.clip(saturation, 0.0, 1.0)), lightness


HSV = Model(_hsv_to_rgb, lambda rgb: colorsys.rgb_to_hsv(*rgb))
HSL = Model(_hsl_to_rgb, _rgb_to_hsl)
OKHSL = Model(_okhsl_to_rgb, _rgb_to_okhsl)
