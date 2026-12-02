"""Synthetic test graphs (used only by the test suite, not by the app).

Each graph is drawn with Pillow, then rotated by a small angle and given a
little noise and blur so it behaves like a real scanned figure.  Because the
true curves and the exact pixel positions of the axis reference points are
known, the tests use these graphs to check the whole pipeline end to end.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SUPERSAMPLE = 2  # draw at 2x and downscale for smooth, anti-aliased lines
SIZE = (1100, 780)  # final width, height before rotation
BOX = (130, 70, 1050, 660)  # plotting area: left, top, right, bottom


@dataclass(frozen=True)
class SampleSeries:
    name: str
    color: tuple[int, int, int]
    func: Callable[[np.ndarray], np.ndarray]
    marker: str = "circle"


@dataclass(frozen=True)
class SamplePlot:
    key: str
    label: str
    title: str
    x_label: str
    y_label: str
    x_range: tuple[float, float]
    y_range: tuple[float, float]
    x_log: bool
    y_log: bool
    series: tuple[SampleSeries, ...]
    rotation_deg: float = 0.0
    greyscale: bool = False


SAMPLES: dict[str, SamplePlot] = {
    "linear": SamplePlot(
        key="linear",
        label="Linear axes · 3 curves · tilted scan",
        title="Sensor response",
        x_label="Time (s)",
        y_label="Signal (mV)",
        x_range=(0.0, 10.0),
        y_range=(0.0, 50.0),
        x_log=False,
        y_log=False,
        series=(
            SampleSeries("y = 2x + 5", (31, 119, 180), lambda x: 2.0 * x + 5.0, "circle"),
            SampleSeries("y = 0.5x^2", (214, 39, 40), lambda x: 0.5 * x**2, "square"),
            SampleSeries("y = 3e^(0.25x)", (44, 160, 44), lambda x: 3.0 * np.exp(0.25 * x), "triangle"),
        ),
        rotation_deg=2.0,
    ),
    "loglog": SamplePlot(
        key="loglog",
        label="Log–log axes · power laws",
        title="Frequency response",
        x_label="Frequency (Hz)",
        y_label="Amplitude",
        x_range=(1.0, 1000.0),
        y_range=(0.1, 1000.0),
        x_log=True,
        y_log=True,
        series=(
            SampleSeries("A = 2 f^0.8", (148, 103, 189), lambda x: 2.0 * x**0.8, "circle"),
            SampleSeries("A = 50 f^-0.5", (255, 127, 14), lambda x: 50.0 * x**-0.5, "square"),
        ),
        rotation_deg=-1.5,
    ),
    "semilog": SamplePlot(
        key="semilog",
        label="Semi-log (log y) · greyscale scan",
        title="Concentration decay",
        x_label="Time (min)",
        y_label="Concentration (mM)",
        x_range=(0.0, 50.0),
        y_range=(0.01, 100.0),
        x_log=False,
        y_log=True,
        series=(
            SampleSeries("fast: 80e^(-0.15t)", (0, 0, 0), lambda x: 80.0 * np.exp(-0.15 * x), "circle"),
            SampleSeries("slow: 5e^(-0.05t)", (95, 95, 95), lambda x: 5.0 * np.exp(-0.05 * x), "square"),
        ),
        rotation_deg=1.0,
        greyscale=True,
    ),
}


# --------------------------------------------------------------------------- #
# Geometry                                                                    #
# --------------------------------------------------------------------------- #
def _mapper(lo: float, hi: float, log: bool, p_lo: float, p_hi: float) -> Callable:
    if log:
        a, b = math.log10(lo), math.log10(hi)
        return lambda v: p_lo + (np.log10(v) - a) / (b - a) * (p_hi - p_lo)
    return lambda v: p_lo + (np.asarray(v, dtype=float) - lo) / (hi - lo) * (p_hi - p_lo)


def _rotation(width: int, height: int, angle_deg: float):
    """Rotate counter-clockwise by ``angle_deg`` with an expanded canvas.

    Returns ``(new_size, inverse_affine_coefficients, forward_map)`` where the
    forward map sends an input pixel position to its rotated position.
    """
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    new_w = int(math.ceil(width * abs(c) + height * abs(s)))
    new_h = int(math.ceil(width * abs(s) + height * abs(c)))
    cx_in, cy_in, cx_out, cy_out = width / 2, height / 2, new_w / 2, new_h / 2

    def forward(x: float, y: float) -> tuple[float, float]:
        dx, dy = x - cx_in, y - cy_in
        return cx_out + c * dx + s * dy, cy_out - s * dx + c * dy

    coeffs = (c, -s, cx_in - (c * cx_out - s * cy_out), s, c, cy_in - (s * cx_out + c * cy_out))
    return (new_w, new_h), coeffs, forward


def data_to_pixel(key: str, x: float, y: float) -> tuple[float, float]:
    """Exact pixel position of data point (x, y) in the final sample image."""
    spec = SAMPLES[key]
    left, top, right, bottom = BOX
    fx = _mapper(*spec.x_range, spec.x_log, left, right)
    fy = _mapper(*spec.y_range, spec.y_log, bottom, top)
    _, _, forward = _rotation(*SIZE, spec.rotation_deg)
    return forward(float(fx(x)), float(fy(y)))


def reference_pixels(key: str) -> dict[str, tuple[float, float]]:
    """Pixel positions of the origin, X-axis end and Y-axis end of a sample."""
    spec = SAMPLES[key]
    (x_lo, x_hi), (y_lo, y_hi) = spec.x_range, spec.y_range
    return {
        "origin": data_to_pixel(key, x_lo, y_lo),
        "x": data_to_pixel(key, x_hi, y_lo),
        "y": data_to_pixel(key, x_lo, y_hi),
    }


# --------------------------------------------------------------------------- #
# Drawing helpers                                                             #
# --------------------------------------------------------------------------- #
def _font(size: int) -> ImageFont.ImageFont:
    for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow
        return ImageFont.load_default()


def _text(draw: ImageDraw.ImageDraw, xy, text: str, font, anchor: str = "la", fill="black") -> None:
    """Draw text with an anchor without relying on FreeType-only features."""
    left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
    w, h = right - left, bottom - top
    x, y = xy
    if anchor[0] == "m":
        x -= w / 2
    elif anchor[0] == "r":
        x -= w
    if anchor[1] == "m":
        y -= h / 2
    elif anchor[1] == "b":
        y -= h
    draw.text((x - left, y - top), text, font=font, fill=fill)


def _vertical_text(img: Image.Image, center, text: str, font) -> None:
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
    layer = Image.new("L", (right - left + 8, bottom - top + 8), 0)
    ImageDraw.Draw(layer).text((4 - left, 4 - top), text, font=font, fill=255)
    layer = layer.rotate(90, expand=True)
    pos = (int(center[0] - layer.width / 2), int(center[1] - layer.height / 2))
    img.paste(Image.new("RGB", layer.size, "black"), pos, layer)


def _marker(draw: ImageDraw.ImageDraw, x: float, y: float, kind: str, color, r: float) -> None:
    w = max(2, int(r / 3))
    if kind == "square":
        draw.rectangle([x - r, y - r, x + r, y + r], fill="white", outline=color, width=w)
    elif kind == "triangle":
        pts = [(x, y - 1.25 * r), (x - 1.15 * r, y + 0.85 * r), (x + 1.15 * r, y + 0.85 * r)]
        draw.polygon(pts, fill="white", outline=color, width=w)
    else:
        draw.ellipse([x - r, y - r, x + r, y + r], fill="white", outline=color, width=w)


def _ticks(lo: float, hi: float, log: bool) -> tuple[list[float], list[float]]:
    if log:
        k0, k1 = math.ceil(math.log10(lo) - 1e-9), math.floor(math.log10(hi) + 1e-9)
        majors = [10.0**k for k in range(k0, k1 + 1)]
        minors = [m * 10.0**k for k in range(k0 - 1, k1 + 1) for m in range(2, 10)
                  if lo < m * 10.0**k < hi]
        return majors, minors
    span = hi - lo
    step = next(s for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100) if span / s <= 12)
    majors = list(np.round(np.arange(lo, hi + step / 2, step), 10))
    return majors, []


# --------------------------------------------------------------------------- #
# Rendering                                                                   #
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=8)
def render_sample(key: str) -> bytes:
    """Render a sample graph and return it as PNG bytes."""
    spec = SAMPLES[key]
    k = SUPERSAMPLE
    width, height = SIZE
    img = Image.new("RGB", (width * k, height * k), "white")
    draw = ImageDraw.Draw(img)
    left, top, right, bottom = (v * k for v in BOX)
    fx = _mapper(*spec.x_range, spec.x_log, left, right)
    fy = _mapper(*spec.y_range, spec.y_log, bottom, top)
    font, font_title = _font(15 * k), _font(19 * k)

    x_major, x_minor = _ticks(*spec.x_range, spec.x_log)
    y_major, y_minor = _ticks(*spec.y_range, spec.y_log)
    for v in x_minor:
        draw.line([(fx(v), top), (fx(v), bottom)], fill=(236, 236, 236), width=k)
    for v in y_minor:
        draw.line([(left, fy(v)), (right, fy(v))], fill=(236, 236, 236), width=k)
    for v in x_major:
        draw.line([(fx(v), top), (fx(v), bottom)], fill=(208, 208, 208), width=k)
    for v in y_major:
        draw.line([(left, fy(v)), (right, fy(v))], fill=(208, 208, 208), width=k)
    draw.rectangle([left, top, right, bottom], outline=(160, 160, 160), width=k)
    draw.line([(left, bottom), (right, bottom)], fill="black", width=2 * k)
    draw.line([(left, top), (left, bottom)], fill="black", width=2 * k)

    for v in x_major:
        X = float(fx(v))
        draw.line([(X, bottom), (X, bottom + 8 * k)], fill="black", width=2 * k)
        _text(draw, (X, bottom + 12 * k), f"{v:g}", font, anchor="mt")
    for v in y_major:
        Y = float(fy(v))
        draw.line([(left - 8 * k, Y), (left, Y)], fill="black", width=2 * k)
        _text(draw, (left - 12 * k, Y), f"{v:g}", font, anchor="rm")
    _text(draw, ((left + right) / 2, top - 16 * k), spec.title, font_title, anchor="mb")
    _text(draw, ((left + right) / 2, bottom + 44 * k), spec.x_label, font, anchor="mt")
    _vertical_text(img, (left - 92 * k, (top + bottom) / 2), spec.y_label, font)

    (x_lo, x_hi), (y_lo, y_hi) = spec.x_range, spec.y_range
    dense = np.geomspace(x_lo, x_hi, 500) if spec.x_log else np.linspace(x_lo, x_hi, 500)
    marks = np.geomspace(x_lo, x_hi, 11)[1:-1] if spec.x_log else np.linspace(x_lo, x_hi, 11)[1:-1]
    for series in spec.series:
        ys = series.func(dense)
        inside = (ys >= y_lo) & (ys <= y_hi)
        pts = [(float(fx(a)), float(fy(b))) for a, b in zip(dense[inside], ys[inside])]
        if len(pts) > 1:
            draw.line(pts, fill=series.color, width=3 * k, joint="curve")
        for a in marks:
            b = float(series.func(np.array([a]))[0])
            if y_lo <= b <= y_hi:
                _marker(draw, float(fx(a)), float(fy(b)), series.marker, series.color, 6 * k)

    # legend
    lx, ly = left + 24 * k, top + 20 * k
    row_h = 26 * k
    box_w = 230 * k
    draw.rectangle([lx - 10 * k, ly - 10 * k, lx + box_w, ly + row_h * len(spec.series)],
                   fill="white", outline=(160, 160, 160), width=k)
    for i, series in enumerate(spec.series):
        cy = ly + row_h * i + row_h / 2 - 4 * k
        draw.line([(lx, cy), (lx + 40 * k, cy)], fill=series.color, width=3 * k)
        _marker(draw, lx + 20 * k, cy, series.marker, series.color, 5 * k)
        _text(draw, (lx + 52 * k, cy), series.name, font, anchor="lm")

    img = img.resize((width, height), Image.Resampling.LANCZOS)
    size, coeffs, _ = _rotation(width, height, spec.rotation_deg)
    img = img.transform(size, Image.Transform.AFFINE, coeffs,
                        resample=Image.Resampling.BICUBIC, fillcolor="white")
    rng = np.random.default_rng(7)  # scanner noise
    arr = np.asarray(img, dtype=np.float64) + rng.normal(0.0, 3.0, (size[1], size[0], 3))
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    img = img.filter(ImageFilter.GaussianBlur(0.4))
    if spec.greyscale:
        img = img.convert("L")
    buffer = io.BytesIO()
    img.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()
