"""Image loading and display preparation.

Supports PNG, JPG/JPEG, GIF, TIFF, BMP and WebP files in colour or greyscale,
including 16-bit and floating-point greyscale TIFFs, palette images, images
with transparency, CMYK scans and multi-frame GIF/TIFF files (first frame).
Every image is normalised to 8-bit ``RGB`` (colour) or ``L`` (greyscale).
"""

from __future__ import annotations

import base64
import io
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageEnhance, ImageOps, UnidentifiedImageError

SUPPORTED_EXTENSIONS: tuple[str, ...] = (
    "png", "jpg", "jpeg", "gif", "tif", "tiff", "bmp", "webp",
)
MAX_DISPLAY_SIDE = 2400  # longest side sent to the browser (coordinates stay in original pixels)
PNG_SIZE_LIMIT = 1_500_000  # bytes; larger PNGs are sent to the browser as JPEG instead

_HIGH_BIT_MODES = {"I;16", "I;16B", "I;16L", "I;16N", "I", "F"}


class ImageLoadError(ValueError):
    """The uploaded file could not be read as an image."""


@dataclass(frozen=True)
class LoadedImage:
    image: Image.Image  # 8-bit "RGB" (colour) or "L" (greyscale)
    width: int
    height: int
    source_format: str
    source_mode: str
    is_greyscale: bool
    frames: int

    @property
    def description(self) -> str:
        kind = "greyscale" if self.is_greyscale else "colour"
        text = f"{self.width}×{self.height} px · {kind} · {self.source_format} ({self.source_mode})"
        if self.frames > 1:
            text += f" · frame 1 of {self.frames}"
        return text


@dataclass(frozen=True)
class DisplayOptions:
    greyscale: bool = False
    invert: bool = False
    autocontrast: bool = False
    contrast: float = 1.0
    brightness: float = 1.0
    max_side: int = MAX_DISPLAY_SIDE


def _to_8bit(img: Image.Image) -> Image.Image:
    """Stretch a 16/32-bit or float greyscale image to the 0-255 range."""
    arr = np.asarray(img, dtype=np.float64)
    finite = np.isfinite(arr)
    if not finite.any():
        return Image.new("L", img.size, 255)
    lo, hi = float(arr[finite].min()), float(arr[finite].max())
    scaled = np.zeros_like(arr) if hi <= lo else (arr - lo) / (hi - lo) * 255.0
    scaled = np.nan_to_num(scaled, nan=255.0, posinf=255.0, neginf=0.0)
    return Image.fromarray(np.clip(scaled + 0.5, 0, 255).astype(np.uint8))


def _flatten_alpha(img: Image.Image) -> Image.Image:
    """Composite a transparent image onto white (graphs are drawn on white paper)."""
    rgba = img.convert("RGBA")
    background = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
    return Image.alpha_composite(background, rgba).convert("RGB")


def _looks_greyscale(rgb: Image.Image) -> bool:
    small = rgb.copy()
    small.thumbnail((256, 256))
    arr = np.asarray(small, dtype=np.int16)
    if arr.ndim < 3:
        return True
    return bool(
        np.max(np.abs(arr[..., 0] - arr[..., 1])) <= 3
        and np.max(np.abs(arr[..., 1] - arr[..., 2])) <= 3
    )


def load_image(data: bytes) -> LoadedImage:
    """Decode image bytes and normalise them to 8-bit RGB or L."""
    if not data:
        raise ImageLoadError("The file is empty.")
    try:
        img = Image.open(io.BytesIO(data))
        source_format = img.format or "image"
        frames = int(getattr(img, "n_frames", 1) or 1)
        if frames > 1:
            img.seek(0)
        source_mode = img.mode
        img.load()
    except Image.DecompressionBombError as exc:
        raise ImageLoadError("This image is too large to process safely.") from exc
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ImageLoadError(
            "Could not read this file as an image. Supported types: PNG, JPG, GIF, TIFF, BMP, WebP."
        ) from exc

    try:  # honour the camera/scanner orientation flag
        img = ImageOps.exif_transpose(img) or img
    except Exception:  # noqa: BLE001 - a broken EXIF block should not stop the app
        pass

    mode = img.mode
    if mode in _HIGH_BIT_MODES:
        img = _to_8bit(img)
    elif mode == "1":
        img = img.convert("L")
    elif mode in ("RGBA", "LA", "PA", "RGBa", "La") or (
        mode == "P" and "transparency" in img.info
    ):
        img = _flatten_alpha(img)
    elif mode != "L" and mode != "RGB":
        img = img.convert("RGB")  # P, CMYK, YCbCr, LAB, HSV, RGBX, ...

    if img.mode == "RGB" and _looks_greyscale(img):
        img = img.convert("L")

    return LoadedImage(
        image=img,
        width=img.width,
        height=img.height,
        source_format=source_format,
        source_mode=source_mode,
        is_greyscale=img.mode == "L",
        frames=frames,
    )


def encode_data_url(img: Image.Image) -> str:
    """Encode as a PNG data URL (JPEG if the PNG would be very large)."""
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=6)
    data, mime = buf.getvalue(), "image/png"
    if len(data) > PNG_SIZE_LIMIT:
        buf = io.BytesIO()
        img.convert("L" if img.mode == "L" else "RGB").save(
            buf, format="JPEG", quality=90, optimize=True
        )
        data, mime = buf.getvalue(), "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def render_display(loaded: LoadedImage, options: DisplayOptions) -> tuple[str, int, int]:
    """Apply view adjustments, downscale for the browser and encode.

    Returns ``(data_url, display_width, display_height)``.  Adjustments only
    change what the user sees; all coordinates stay in original-image pixels.
    """
    img = loaded.image
    if options.greyscale and img.mode != "L":
        img = img.convert("L")
    if options.autocontrast:
        img = ImageOps.autocontrast(img, cutoff=1)
    if abs(options.contrast - 1.0) > 1e-6:
        img = ImageEnhance.Contrast(img).enhance(options.contrast)
    if abs(options.brightness - 1.0) > 1e-6:
        img = ImageEnhance.Brightness(img).enhance(options.brightness)
    if options.invert:
        img = ImageOps.invert(img)
    longest = max(img.size)
    if longest > options.max_side:
        scale = options.max_side / longest
        size = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
        img = img.resize(size, Image.Resampling.LANCZOS)
    return encode_data_url(img), img.width, img.height
