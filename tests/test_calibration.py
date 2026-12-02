import math

import numpy as np
import pytest

from digitizer import calibration as cal


def rotate(points, angle_deg, center=(500.0, 400.0)):
    """Rotate pixel points counter-clockwise on screen (image y axis points down)."""
    a = math.radians(angle_deg)
    c, s = math.cos(a), math.sin(a)
    out = []
    for x, y in points:
        dx, dy = x - center[0], y - center[1]
        out.append((center[0] + c * dx + s * dy, center[1] - s * dx + c * dy))
    return out


@pytest.mark.parametrize(
    "text, expected",
    [("2.5", 2.5), ("-3", -3.0), ("1e-3", 1e-3), ("10^3", 1000.0), ("10**-2", 0.01),
     ("2x10^4", 2e4), ("2×10^-3", 2e-3), ("1,000", 1000.0), ("2,5", 2.5), (" 7 ", 7.0),
     ("−4", -4.0), (3, 3.0)],
)
def test_parse_number_accepts_common_formats(text, expected):
    assert cal.parse_number(text) == pytest.approx(expected)


@pytest.mark.parametrize("text", ["", "abc", "1e400", "nan", "inf", True])
def test_parse_number_rejects_bad_input(text):
    with pytest.raises(ValueError):
        cal.parse_number(text)


def test_linear_axes_on_a_rotated_scan_are_exact():
    # Axes 0..10 (x) and 0..50 (y) drawn on a scan rotated by 7 degrees.
    origin, xend, yend = rotate([(100, 700), (900, 700), (100, 100)], 7.0)
    c = cal.Calibration(origin, xend, yend, 0, 0, 10, 50)
    assert c.tilt_deg == pytest.approx(7.0, abs=1e-9)
    assert c.axes_angle_deg == pytest.approx(90.0, abs=1e-9)
    assert c.warnings == []
    # The plot point (4, 20) sits at 40 % along x and 40 % up y before rotation.
    (px, py), = rotate([(100 + 0.4 * 800, 700 - 0.4 * 600)], 7.0)
    x, y = c.pixel_to_data(px, py)
    assert float(x) == pytest.approx(4.0, abs=1e-9)
    assert float(y) == pytest.approx(20.0, abs=1e-9)
    bx, by = c.data_to_pixel(4.0, 20.0)
    assert (float(bx), float(by)) == pytest.approx((px, py), abs=1e-9)


def test_semilog_and_loglog_axes():
    semi = cal.Calibration((0, 100), (100, 100), (0, 0), 0, 1, 10, 1000, x_log=False, y_log=True)
    x, y = semi.pixel_to_data(50, 50)  # halfway up a 1..1000 log axis = 10^1.5
    assert float(x) == pytest.approx(5.0)
    assert float(y) == pytest.approx(10**1.5)
    loglog = cal.Calibration((0, 100), (100, 100), (0, 0), 1, 0.1, 1000, 1000, x_log=True, y_log=True)
    x, y = loglog.pixel_to_data(np.array([0, 100 / 3, 100]), np.array([100, 75, 0]))
    assert np.allclose(x, [1, 10, 1000])
    assert np.allclose(y, [0.1, 1, 1000])
    px, py = loglog.data_to_pixel(10, 1)
    assert (float(px), float(py)) == pytest.approx((100 / 3, 75))


def test_skewed_axes_still_map_reference_points_and_warn():
    c = cal.Calibration((100, 500), (600, 500), (160, 100), 0, 0, 5, 4)
    for (px, py), (ex, ey) in (((100, 500), (0, 0)), ((600, 500), (5, 0)), ((160, 100), (0, 4))):
        x, y = c.pixel_to_data(px, py)
        assert (float(x), float(y)) == pytest.approx((ex, ey), abs=1e-9)
    assert c.axes_angle_deg < 87
    assert c.warnings and "rather than 90" in c.warnings[0]


def test_reversed_axis_direction_is_supported():
    # x decreases to the right (origin value 10 on the left, 0 on the right)
    c = cal.Calibration((0, 100), (100, 100), (0, 0), 10, 0, 0, 1)
    x, _ = c.pixel_to_data(25, 100)
    assert float(x) == pytest.approx(7.5)
    assert c.tilt_deg == pytest.approx(0.0, abs=1e-9)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(x0=1, x1=1), "x₁ must be different"),
        (dict(y0=2, y1=2), "y₁ must be different"),
        (dict(x0=0, x_log=True), "greater than 0"),
        (dict(y1=-5, y_log=True), "greater than 0"),
    ],
)
def test_invalid_values_raise(kwargs, message):
    base = dict(x0=0, y0=0, x1=10, y1=10, x_log=False, y_log=False)
    base.update(kwargs)
    with pytest.raises(cal.CalibrationError, match=message):
        cal.Calibration((0, 100), (100, 100), (0, 0), **base)


def test_degenerate_points_raise():
    with pytest.raises(cal.CalibrationError, match="on top of the origin"):
        cal.Calibration((10, 10), (11, 10), (10, 0), 0, 0, 1, 1)
    with pytest.raises(cal.CalibrationError, match="in line"):
        cal.Calibration((0, 0), (100, 0), (200, 5), 0, 0, 1, 1)
    with pytest.raises(cal.CalibrationError, match="not been placed"):
        cal.Calibration(None, (100, 0), (0, 100), 0, 0, 1, 1)


def test_axis_tilt_helper_matches_calibration():
    origin, xend, yend = rotate([(100, 700), (900, 700), (100, 100)], -12.5)
    assert cal.axis_tilt_deg(origin, xend) == pytest.approx(-12.5)
    assert cal.axis_tilt_deg(xend, origin, increasing=False) == pytest.approx(-12.5)


def test_grid_lines_cover_the_image_with_labels():
    c = cal.Calibration((100, 700), (900, 700), (100, 100), 0, 0, 10, 50)
    grid = cal.grid_lines(c, 1000, 800)
    labels_x = [g["label"] for g in grid["x"] if g["major"]]
    labels_y = [g["label"] for g in grid["y"] if g["major"]]
    assert {"0", "2", "4", "6", "8", "10"} <= set(labels_x)
    assert {"0", "10", "20", "30", "40", "50"} <= set(labels_y)
    for g in grid["x"] + grid["y"]:
        for px, py in (g["p1"], g["p2"]):
            assert -1e-6 <= px <= 1000 + 1e-6 and -1e-6 <= py <= 800 + 1e-6


def test_log_ticks_include_decades_and_minors():
    ticks = cal.tick_values(-1, 3, log=True)
    majors = [u for u, major in ticks if major]
    assert majors == [-1.0, 0.0, 1.0, 2.0, 3.0]
    assert any(not major for _, major in ticks)
    assert cal.tick_label(2.0, log=True) == "100"
    assert cal.tick_label(-6.0, log=True) == "1e-6"


def test_clip_segment():
    start, end = cal.clip_segment((-10, 5), (20, 5), 0, 0, 10, 10)
    assert start == pytest.approx([0.0, 5.0]) and end == pytest.approx([10.0, 5.0])
    assert cal.clip_segment((-10, -5), (-1, -1), 0, 0, 10, 10) is None
