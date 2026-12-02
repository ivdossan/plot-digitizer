import io

import numpy as np
import pytest
from PIL import Image

from digitizer import image_utils


def encode(img: Image.Image, fmt: str, **kwargs) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format=fmt, **kwargs)
    return buf.getvalue()


def colour_image(size=(64, 48)) -> Image.Image:
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[..., 0] = np.linspace(0, 255, size[0], dtype=np.uint8)
    arr[..., 1] = 120
    return Image.fromarray(arr)


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "BMP", "WEBP", "TIFF"])
def test_colour_formats_load_as_rgb(fmt):
    loaded = image_utils.load_image(encode(colour_image(), fmt))
    assert loaded.image.mode == "RGB"
    assert (loaded.width, loaded.height) == (64, 48)
    assert not loaded.is_greyscale
    assert loaded.source_format == fmt


def test_gif_palette_and_multiple_frames():
    frames = [colour_image().convert("P"), Image.new("P", (64, 48), 3)]
    data = encode(frames[0], "GIF", save_all=True, append_images=frames[1:])
    loaded = image_utils.load_image(data)
    assert loaded.frames == 2
    assert loaded.image.mode in ("RGB", "L")
    assert "frame 1 of 2" in loaded.description


def test_greyscale_images_including_16_bit_tiff():
    grey = Image.fromarray(np.tile(np.arange(0, 256, 4, dtype=np.uint8), (10, 1)))
    assert image_utils.load_image(encode(grey, "PNG")).is_greyscale
    arr16 = np.tile(np.linspace(1000, 60000, 50).astype(np.uint16), (20, 1))
    loaded = image_utils.load_image(encode(Image.fromarray(arr16), "TIFF"))
    assert loaded.image.mode == "L" and loaded.is_greyscale
    pixels = np.asarray(loaded.image)
    assert pixels.min() == 0 and pixels.max() == 255  # stretched to full range


def test_rgb_that_is_really_grey_is_detected():
    grey_rgb = Image.merge("RGB", [Image.new("L", (30, 30), 90)] * 3)
    assert image_utils.load_image(encode(grey_rgb, "PNG")).is_greyscale


def test_transparency_is_flattened_onto_white():
    rgba = Image.new("RGBA", (10, 10), (255, 0, 0, 0))
    loaded = image_utils.load_image(encode(rgba, "PNG"))
    assert loaded.image.getpixel((5, 5)) in ((255, 255, 255), 255)


def test_invalid_files_raise_a_friendly_error():
    with pytest.raises(image_utils.ImageLoadError):
        image_utils.load_image(b"definitely not an image")
    with pytest.raises(image_utils.ImageLoadError):
        image_utils.load_image(b"")


def test_display_rendering_downscales_and_encodes():
    big = image_utils.load_image(encode(colour_image((3000, 1500)), "PNG"))
    url, w, h = image_utils.render_display(big, image_utils.DisplayOptions(max_side=1200))
    assert url.startswith("data:image/")
    assert (w, h) == (1200, 600)
    url2, _, _ = image_utils.render_display(
        big, image_utils.DisplayOptions(greyscale=True, invert=True, autocontrast=True,
                                        contrast=1.5, brightness=1.2, max_side=300))
    assert url2.startswith("data:image/png;base64,")
