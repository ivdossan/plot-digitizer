"""End-to-end: render a (rotated) test scan, calibrate, 'click' points, export."""

import numpy as np
import pytest

import sample_graphs as sample
from digitizer import calibration as cal
from digitizer import export, image_utils


@pytest.mark.parametrize("key", list(sample.SAMPLES))
def test_graph_digitizes_accurately(key):
    spec = sample.SAMPLES[key]
    loaded = image_utils.load_image(sample.render_sample(key))
    assert loaded.is_greyscale == spec.greyscale
    ref = sample.reference_pixels(key)
    c = cal.Calibration(ref["origin"], ref["x"], ref["y"], spec.x_range[0], spec.y_range[0],
                        spec.x_range[1], spec.y_range[1], spec.x_log, spec.y_log)
    assert c.tilt_deg == pytest.approx(spec.rotation_deg, abs=1e-6)
    rng = np.random.default_rng(0)
    lo, hi = spec.x_range
    series = []
    for s in spec.series:
        xs = np.geomspace(lo * 1.5, hi / 1.5, 12) if spec.x_log else np.linspace(lo + 0.05 * hi, 0.95 * hi, 12)
        ys = s.func(xs)
        keep = (ys > spec.y_range[0]) & (ys < spec.y_range[1])
        xs, ys = xs[keep], ys[keep]
        clicks = np.array([sample.data_to_pixel(key, a, b) for a, b in zip(xs, ys)])
        clicks += rng.uniform(-0.5, 0.5, clicks.shape)  # half-pixel clicking error
        dx, dy = c.pixel_to_data(clicks[:, 0], clicks[:, 1])
        if spec.x_log:
            assert np.allclose(dx, xs, rtol=0.02)
        else:
            assert np.allclose(dx, xs, atol=0.01 * (hi - lo))
        if spec.y_log:
            assert np.allclose(dy, ys, rtol=0.02)
        else:
            assert np.allclose(dy, ys, atol=0.01 * (spec.y_range[1] - spec.y_range[0]))
        series.append(export.Series(s.name, dx, dy))
    rows = export.build_rows(series, spec.x_label, spec.y_label)
    assert rows[0][0] == spec.series[0].name and rows[1][:2] == [spec.x_label, spec.y_label]
    assert len(rows) == 2 + max(len(s.x) for s in series)
