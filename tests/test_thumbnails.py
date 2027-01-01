import numpy as np
from layout import Layout

from paint_system.stack import images
from paint_system.ui import thumbnails


def test_paint_is_drawn_on_a_checkerboard():
    paint = np.zeros((thumbnails.SIZE, thumbnails.SIZE, 4), dtype=np.float32)
    paint[:16] = 1.0, 0.0, 0.0, 1.0
    pixels = thumbnails._draw(paint)
    assert pixels[8, 16].tolist() == [1.0, 0.0, 0.0, 1.0]
    dark, light = pixels[20, 4], pixels[20, 12]
    assert dark[0] != light[0] and dark[3] == light[3] == 1.0
    assert not pixels[0, 0].any() and not pixels[-1, -1].any()


def test_border_goes_around_the_paint():
    white = np.ones((thumbnails.SIZE, thumbnails.SIZE, 4), dtype=np.float32)
    pixels = thumbnails._draw(white, border=(1.0, 0.5, 0.0))
    edge = thumbnails.BORDER + thumbnails.GAP
    middle = len(pixels) // 2
    assert pixels[middle, 0].tolist() == [1.0, 0.5, 0.0, 1.0]
    assert pixels[middle, edge - 1, 0] < 0.5, "a dark line keeps the border apart from a white mask"
    assert (pixels[middle, edge:-edge] == 1.0).all(), "the border covers nothing of the paint"
    assert not pixels[0, 0].any()


def test_thumbnail_follows_the_image():
    image = images.new("Paint", 32, 32)
    layout = Layout([], ())
    thumbnails.thumbnail(layout, image)
    drawn = thumbnails._previews[str(image.session_uid)]
    empty = list(drawn.icon_pixels)
    assert any(empty)
    image.preview_ensure().icon_size = (32, 32)
    image.preview.icon_pixels_float = [1.0, 0.0, 0.0, 1.0] * 1024
    thumbnails.thumbnail(layout, image)
    assert list(drawn.icon_pixels) != empty
