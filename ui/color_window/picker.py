"""Where each color is in the window: a field for two of its three values and a bar for the third."""
from typing import NamedTuple

import numpy as np

from . import models
from .models import TURN

HUE, SATURATION, LIGHTNESS = range(3)  # in the values of a color. For HSV, the last one is the value.

EVEN_LIGHTNESS = 0.65  # of the hue bar in Okhsl


class Picker(NamedTuple):
    model: models.Model
    is_circle: bool
    x: int  # which of the values goes from left to right, or around the circle
    y: int  # and from bottom to top, or outwards
    bar: int


_shapes = {  # by Blender's own names of its color pickers
    'CIRCLE_HSV': (True, HUE, SATURATION, LIGHTNESS),
    'CIRCLE_HSL': (True, HUE, SATURATION, LIGHTNESS),
    'SQUARE_SV': (False, SATURATION, LIGHTNESS, HUE),
    'SQUARE_HS': (False, HUE, SATURATION, LIGHTNESS),
    'SQUARE_HV': (False, HUE, LIGHTNESS, SATURATION),
}


def make(color_picker_type, use_okhsl):
    if use_okhsl:
        model = models.OKHSL
    else:
        model = models.HSL if color_picker_type == 'CIRCLE_HSL' else models.HSV
    return Picker(model, *_shapes.get(color_picker_type, _shapes['CIRCLE_HSV']))


def values_of(picker, rgb, last):
    """The values of a color. What black, white and grays leave open stays as it was."""
    hue, saturation, lightness = picker.model.from_rgb(rgb)
    is_gray = max(rgb) - min(rgb) < 1e-5
    is_end = is_gray and (max(rgb) < 1e-5 or min(rgb) > 1.0 - 1e-5)
    return last[HUE] if is_gray else hue, last[SATURATION] if is_end else saturation, lightness


def field_to_values(picker, values, x, y):
    """The values at a point of the field, which goes from 0 to 1 from the bottom left."""
    values = list(values)
    if picker.is_circle:  # with red at the bottom and hues going clockwise, as in Blender
        x, y = 2.0 * x - 1.0, 2.0 * y - 1.0
        x, y = (-np.arctan2(y, x) / TURN - 0.25) % 1.0, np.hypot(x, y)
    values[picker.x], values[picker.y] = np.clip(x, 0.0, 1.0), np.clip(y, 0.0, 1.0)
    return values


def values_to_field(picker, values):
    x, y = values[picker.x], values[picker.y]
    if picker.is_circle:
        angle = -(x + 0.25) * TURN
        return 0.5 + 0.5 * y * np.cos(angle), 0.5 + 0.5 * y * np.sin(angle)
    return x, y


def bar_to_values(picker, values, y):
    values = list(values)
    values[picker.bar] = np.clip(y, 0.0, 1.0)
    return values


def draw_field(picker, values, size):
    """The colors of the field, with the first row at the bottom."""
    y, x = (np.mgrid[:size, :size] + 0.5) / size
    return picker.model.to_rgb(*field_to_values(picker, values, x, y))


def draw_bar(picker, values, size):
    y = (np.arange(size) + 0.5) / size
    if picker.bar == HUE:
        values = (0.0, 1.0, EVEN_LIGHTNESS if picker.model is models.OKHSL else 1.0)
    elif picker.is_circle and picker.model is not models.OKHSL:  # Blender draws this one in gray
        values = (0.0, 0.0, 0.0)
    return picker.model.to_rgb(*bar_to_values(picker, values, y))
