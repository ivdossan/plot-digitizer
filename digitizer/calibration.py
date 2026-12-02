"""Axis calibration: convert between image pixels and data coordinates.

Phase 1 of the digitizer asks the user to click three reference points:

* **O**  - the origin, where the axes cross, with known values (x0, y0);
* **X1** - a point on the x-axis with known value x1 (it shares y0 with O);
* **Y1** - a point on the y-axis with known value y1 (it shares x0 with O).

Every axis is first mapped to *axis space*: ``u = x`` for a linear axis or
``u = log10(x)`` for a logarithmic axis (likewise ``v`` for y).  In axis space
the relation between a pixel ``p`` and the data is affine::

    [u, v]^T = A @ (p - O) + [u0, v0]^T

``A`` is solved from the two axis vectors (X1 - O) and (Y1 - O).  Because the
axis directions come from the clicked points rather than from the image
edges, scans that are rotated, mirrored or mildly skewed (axes that are not
exactly perpendicular) are digitized correctly without straightening the
image first.  Semi-log and log-log plots are handled by choosing the axis
space separately for each axis.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np

ROLES: tuple[str, str, str] = ("origin", "x", "y")
MIN_AXIS_LENGTH_PX = 3.0
MIN_AXIS_ANGLE_DEG = 10.0
PERPENDICULAR_WARN_DEG = 3.0


class CalibrationError(ValueError):
    """The calibration points/values cannot define a valid coordinate system."""


# --------------------------------------------------------------------------- #
# Number parsing                                                              #
# --------------------------------------------------------------------------- #
_NUM = r"[+-]?(?:\d+\.?\d*|\.\d+)"
_SCI_RE = re.compile(rf"^({_NUM})[x×*]10(?:\^|\*\*)([+-]?\d+)$")
_POW_RE = re.compile(rf"^({_NUM})(?:\^|\*\*)({_NUM})$")
_THOUSANDS_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")


def parse_number(text: Any) -> float:
    """Parse a number typed by the user.

    Accepts plain numbers (``2.5``, ``-3``), scientific notation (``1e-3``),
    powers (``10^3``, ``10**-2``) and ``2x10^4`` / ``2×10^4``.  A comma is read
    as a thousands separator (``1,000``) or else as a decimal comma (``2,5``).
    """
    if isinstance(text, bool):
        raise ValueError("Enter a number.")
    if isinstance(text, (int, float)):
        value = float(text)
    else:
        s = str(text).strip().replace("−", "-").replace(" ", "")
        if not s:
            raise ValueError("Enter a number.")
        if "," in s:
            s = s.replace(",", "") if _THOUSANDS_RE.match(s) else s.replace(",", ".")
        match = _SCI_RE.match(s)
        if match:
            value = float(match.group(1)) * 10.0 ** int(match.group(2))
        else:
            match = _POW_RE.match(s)
            try:
                value = (
                    float(match.group(1)) ** float(match.group(2)) if match else float(s)
                )
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                raise ValueError(f"'{text}' is not a number.") from exc
            if isinstance(value, complex):
                raise ValueError(f"'{text}' is not a real number.")
    if not math.isfinite(value):
        raise ValueError("The number must be finite.")
    return value


# --------------------------------------------------------------------------- #
# Axis-space helpers                                                          #
# --------------------------------------------------------------------------- #
def to_axis(values: Any, log: bool) -> np.ndarray:
    """Map data values to axis space (log10 for log axes; NaN where value <= 0)."""
    arr = np.asarray(values, dtype=float)
    if not log:
        return arr
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log10(np.where(arr > 0, arr, np.nan))


def from_axis(values: Any, log: bool) -> np.ndarray:
    """Inverse of :func:`to_axis`."""
    arr = np.asarray(values, dtype=float)
    if not log:
        return arr
    with np.errstate(over="ignore"):
        return np.power(10.0, arr)


def _axis_value(value: float, log: bool, name: str) -> float:
    if not math.isfinite(value):
        raise CalibrationError(f"{name} must be a finite number.")
    if log:
        if value <= 0:
            raise CalibrationError(
                f"{name} must be greater than 0 on a logarithmic axis (got {value:g})."
            )
        return math.log10(value)
    return float(value)


def axis_tilt_deg(origin_px: Any, x_px: Any, increasing: bool = True) -> float:
    """Counter-clockwise tilt (degrees, in (-90, 90]) of the x-axis on screen.

    ``increasing`` tells whether x grows from the origin towards ``x_px``.
    Rotating the view clockwise by this angle makes the x-axis horizontal.
    """
    dx = float(x_px[0]) - float(origin_px[0])
    dy = float(x_px[1]) - float(origin_px[1])
    if not increasing:
        dx, dy = -dx, -dy
    angle = math.degrees(math.atan2(-dy, dx))
    if angle > 90:
        angle -= 180
    elif angle <= -90:
        angle += 180
    return angle


def _point(value: Any, name: str) -> tuple[float, float]:
    try:
        x, y = float(value[0]), float(value[1])
    except (TypeError, ValueError, IndexError) as exc:
        raise CalibrationError(f"The {name} has not been placed yet.") from exc
    if not (math.isfinite(x) and math.isfinite(y)):
        raise CalibrationError(f"The {name} position is invalid.")
    return x, y


# --------------------------------------------------------------------------- #
# Calibration                                                                 #
# --------------------------------------------------------------------------- #
class Calibration:
    """Pixel <-> data mapping defined by three reference points (see module doc)."""

    def __init__(
        self,
        origin_px: Any,
        x_px: Any,
        y_px: Any,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        x_log: bool = False,
        y_log: bool = False,
    ) -> None:
        self.origin_px = _point(origin_px, "origin")
        self.x_px = _point(x_px, "X-axis point")
        self.y_px = _point(y_px, "Y-axis point")
        self.x0, self.y0, self.x1, self.y1 = (float(v) for v in (x0, y0, x1, y1))
        self.x_log, self.y_log = bool(x_log), bool(y_log)

        u0 = _axis_value(self.x0, self.x_log, "Origin x₀")
        u1 = _axis_value(self.x1, self.x_log, "X-axis value x₁")
        v0 = _axis_value(self.y0, self.y_log, "Origin y₀")
        v1 = _axis_value(self.y1, self.y_log, "Y-axis value y₁")
        if abs(u1 - u0) < 1e-12:
            raise CalibrationError("x₁ must be different from x₀.")
        if abs(v1 - v0) < 1e-12:
            raise CalibrationError("y₁ must be different from y₀.")

        p0 = np.array(self.origin_px, dtype=float)
        d1 = np.array(self.x_px, dtype=float) - p0
        d2 = np.array(self.y_px, dtype=float) - p0
        len1, len2 = float(np.hypot(*d1)), float(np.hypot(*d2))
        if len1 < MIN_AXIS_LENGTH_PX:
            raise CalibrationError(
                "The X-axis point is on top of the origin - place it further along the x-axis."
            )
        if len2 < MIN_AXIS_LENGTH_PX:
            raise CalibrationError(
                "The Y-axis point is on top of the origin - place it further along the y-axis."
            )
        sin_angle = abs(float(d1[0] * d2[1] - d1[1] * d2[0])) / (len1 * len2)
        if sin_angle < math.sin(math.radians(MIN_AXIS_ANGLE_DEG)):
            raise CalibrationError(
                "The X-axis and Y-axis points are almost in line with the origin. "
                "Put one point on each axis."
            )

        basis = np.column_stack([d1, d2])  # pixel offsets of X1 and Y1 from O
        self.A = np.diag([u1 - u0, v1 - v0]) @ np.linalg.inv(basis)  # pixels -> axis
        self.A_inv = np.linalg.inv(self.A)  # axis -> pixels
        self.p0 = p0
        self.uv0 = np.array([u0, v0], dtype=float)
        self._d1, self._d2 = d1, d2
        self._sign_u = 1.0 if u1 > u0 else -1.0

    # ----------------------------------------------------------- diagnostics
    @property
    def tilt_deg(self) -> float:
        """Counter-clockwise tilt of the x-axis on screen, wrapped to (-90, 90]."""
        return axis_tilt_deg(self.origin_px, self.x_px, self._sign_u > 0)

    @property
    def axes_angle_deg(self) -> float:
        """Angle between the clicked x- and y-axis directions (90 deg if square)."""
        cos = float(np.dot(self._d1, self._d2)) / (
            float(np.hypot(*self._d1)) * float(np.hypot(*self._d2))
        )
        return math.degrees(math.acos(max(-1.0, min(1.0, cos))))

    @property
    def warnings(self) -> list[str]:
        out: list[str] = []
        angle = self.axes_angle_deg
        if abs(angle - 90.0) > PERPENDICULAR_WARN_DEG:
            out.append(
                f"The clicked axes meet at {angle:.1f}° rather than 90°. The "
                "calibration compensates for skew, but check that X₁ lies on the "
                "x-axis and Y₁ on the y-axis."
            )
        return out

    # ------------------------------------------------------------ transforms
    def pixel_to_axis(self, px: Any, py: Any) -> tuple[np.ndarray, np.ndarray]:
        dx = np.asarray(px, dtype=float) - self.p0[0]
        dy = np.asarray(py, dtype=float) - self.p0[1]
        u = self.A[0, 0] * dx + self.A[0, 1] * dy + self.uv0[0]
        v = self.A[1, 0] * dx + self.A[1, 1] * dy + self.uv0[1]
        return u, v

    def axis_to_pixel(self, u: Any, v: Any) -> tuple[np.ndarray, np.ndarray]:
        du = np.asarray(u, dtype=float) - self.uv0[0]
        dv = np.asarray(v, dtype=float) - self.uv0[1]
        px = self.A_inv[0, 0] * du + self.A_inv[0, 1] * dv + self.p0[0]
        py = self.A_inv[1, 0] * du + self.A_inv[1, 1] * dv + self.p0[1]
        return px, py

    def pixel_to_data(self, px: Any, py: Any) -> tuple[np.ndarray, np.ndarray]:
        u, v = self.pixel_to_axis(px, py)
        return from_axis(u, self.x_log), from_axis(v, self.y_log)

    def data_to_pixel(self, x: Any, y: Any) -> tuple[np.ndarray, np.ndarray]:
        return self.axis_to_pixel(to_axis(x, self.x_log), to_axis(y, self.y_log))

    def to_js(self) -> dict[str, Any]:
        """Parameters the browser canvas needs to show live data coordinates."""
        return {
            "A": [[float(v) for v in row] for row in self.A],
            "A_inv": [[float(v) for v in row] for row in self.A_inv],
            "p0": [float(v) for v in self.p0],
            "uv0": [float(v) for v in self.uv0],
            "xlog": self.x_log,
            "ylog": self.y_log,
        }


# --------------------------------------------------------------------------- #
# Calibrated grid (drawn over the image as "coordinates on the picture")      #
# --------------------------------------------------------------------------- #
def _nice_step(span: float, target: int) -> float:
    if span <= 0 or not math.isfinite(span):
        return 1.0
    raw = span / max(target, 1)
    mag = 10.0 ** math.floor(math.log10(raw))
    for mult in (1.0, 2.0, 2.5, 5.0, 10.0):
        if raw <= mult * mag * (1 + 1e-9):
            return mult * mag
    return 10.0 * mag


def tick_values(lo: float, hi: float, log: bool, target: int = 8) -> list[tuple[float, bool]]:
    """Grid positions in axis space as ``(u, is_major)`` pairs."""
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return []
    if log:
        span = hi - lo
        ticks: list[tuple[float, bool]] = []
        if span >= 1:
            every = max(1, math.ceil(span / 10))
            for d in range(math.ceil(lo), math.floor(hi) + 1):
                if d % every == 0:
                    ticks.append((float(d), True))
            if span <= 6:
                for d in range(math.floor(lo), math.ceil(hi) + 1):
                    for m in range(2, 10):
                        u = d + math.log10(m)
                        if lo <= u <= hi:
                            ticks.append((u, False))
            if any(major for _, major in ticks):
                return ticks
        # Less than a decade visible: nice linear steps in value space.
        vlo, vhi = 10.0**lo, 10.0**hi
        step = _nice_step(vhi - vlo, target)
        k0, k1 = math.ceil(vlo / step - 1e-9), math.floor(vhi / step + 1e-9)
        return [(math.log10(k * step), True) for k in range(k0, k1 + 1) if k > 0][:60]
    step = _nice_step(hi - lo, target)
    k0, k1 = math.ceil(lo / step - 1e-9), math.floor(hi / step + 1e-9)
    if k1 - k0 > 200:
        return []
    return [(k * step, True) for k in range(k0, k1 + 1)]


def tick_label(u: float, log: bool) -> str:
    value = 10.0**u if log else u
    if abs(value) < 1e-12:
        return "0"
    if log and abs(u - round(u)) < 1e-9:
        k = int(round(u))
        return f"{10.0**k:g}" if -3 <= k <= 4 else f"1e{k}"
    text = f"{value:.6g}"
    if "e" in text:
        mantissa, exponent = text.split("e")
        text = f"{mantissa}e{int(exponent)}"
    return text


def clip_segment(
    p: Any, q: Any, xmin: float, ymin: float, xmax: float, ymax: float
) -> tuple[list[float], list[float]] | None:
    """Liang-Barsky clipping of segment p-q to a rectangle (None if outside)."""
    p0x, p0y = float(p[0]), float(p[1])
    dx, dy = float(q[0]) - p0x, float(q[1]) - p0y
    t0, t1 = 0.0, 1.0
    for pk, qk in ((-dx, p0x - xmin), (dx, xmax - p0x), (-dy, p0y - ymin), (dy, ymax - p0y)):
        if pk == 0:
            if qk < 0:
                return None
            continue
        r = qk / pk
        if pk < 0:
            if r > t1:
                return None
            t0 = max(t0, r)
        else:
            if r < t0:
                return None
            t1 = min(t1, r)
    return [p0x + t0 * dx, p0y + t0 * dy], [p0x + t1 * dx, p0y + t1 * dy]


def grid_lines(cal: Calibration, width: int, height: int, target: int = 8) -> dict[str, list]:
    """Gridlines of constant x and constant y, clipped to the image, with labels."""
    cx = np.array([0.0, width, 0.0, width])
    cy = np.array([0.0, 0.0, height, height])
    u, v = cal.pixel_to_axis(cx, cy)
    if not (np.all(np.isfinite(u)) and np.all(np.isfinite(v))):
        return {"x": [], "y": []}
    ulo, uhi, vlo, vhi = float(u.min()), float(u.max()), float(v.min()), float(v.max())
    out: dict[str, list] = {"x": [], "y": []}
    for t, major in tick_values(ulo, uhi, cal.x_log, target):
        a = [float(c) for c in cal.axis_to_pixel(t, vlo)]
        b = [float(c) for c in cal.axis_to_pixel(t, vhi)]
        seg = clip_segment(a, b, 0, 0, width, height)
        if seg:
            out["x"].append(
                {"p1": seg[0], "p2": seg[1], "major": major,
                 "label": tick_label(t, cal.x_log) if major else ""}
            )
    for t, major in tick_values(vlo, vhi, cal.y_log, target):
        a = [float(c) for c in cal.axis_to_pixel(ulo, t)]
        b = [float(c) for c in cal.axis_to_pixel(uhi, t)]
        seg = clip_segment(a, b, 0, 0, width, height)
        if seg:
            out["y"].append(
                {"p1": seg[0], "p2": seg[1], "major": major,
                 "label": tick_label(t, cal.y_log) if major else ""}
            )
    return out
