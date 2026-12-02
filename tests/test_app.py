"""Smoke tests of the Streamlit page with Streamlit's headless AppTest runner.

The browser canvas itself cannot run here, so canvas clicks are simulated by
applying the same actions to the session state object, and an "upload" is
simulated by putting the image into the session state.
"""

from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import sample_graphs as sample  # noqa: E402
from digitizer import library  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "app.py")


def run(at: AppTest) -> AppTest:
    at.run(timeout=120)
    assert not at.exception, [e.value for e in at.exception]
    return at


def _attr(element, name: str) -> str:
    value = getattr(element, name, None)
    if value is None:
        value = getattr(getattr(element, "proto", None), name, "")
    return str(value or "")


def html_text(at: AppTest) -> str:
    return " ".join(_attr(e, "body") or _attr(e, "value") for e in at.get("html"))


def with_image(key: str = "linear", name: str = "graph.png") -> AppTest:
    at = AppTest.from_file(APP)
    run(at)
    data = sample.render_sample(key)
    at.session_state["current_image"] = {"digest": library.digest_of(data), "bytes": data,
                                         "name": name, "source": "upload"}
    at.session_state["graph_name"] = name
    return run(at)


def calibrate(at: AppTest, key: str = "linear", values: bool = True) -> None:
    spec = sample.SAMPLES[key]
    ref = sample.reference_pixels(key)
    vals = {"origin": {"x0": spec.x_range[0], "y0": spec.y_range[0]},
            "x": {"x1": spec.x_range[1]}, "y": {"y1": spec.y_range[1]}}
    state = at.session_state["dz"]
    state.apply_actions([
        dict({"id": f"cal-{role}-{values}", "type": "set_calib", "role": role,
              "x": ref[role][0], "y": ref[role][1], "advance": True},
             **({"values": vals[role]} if values else {}))
        for role in ("origin", "x", "y")
    ])


def test_upload_only_start_page():
    at = run(AppTest.from_file(APP))
    assert not [b for b in at.button if b.label.startswith("Try:")]  # no sample graphs
    assert "Upload a graph to start" not in html_text(at)  # no instructions card any more
    assert len(at.main.get("file_uploader")) == 1  # the big upload button
    assert len(at.sidebar.get("file_uploader")) >= 1
    assert any(t.label == "Dark mode" for t in at.toggle)


def test_phase_two_is_locked_until_all_points_have_values():
    at = with_image()
    calibrate(at, values=False)
    at.session_state["mode"] = "digitize"
    run(at)
    assert at.session_state["mode"] == "calibrate"
    state = at.session_state["dz"]
    state.set_calibration_values({"x0": 0, "y0": 0, "x1": 10, "y1": 50})
    at.session_state["mode"] = "digitize"
    run(at)
    assert at.session_state["mode"] == "digitize"


def test_digitize_and_csv():
    at = with_image()
    calibrate(at)
    at.session_state["mode"] = "digitize"
    state = at.session_state["dz"]
    ds = state.active["id"]
    for i, x in enumerate([1, 2, 3, 4]):
        px, py = sample.data_to_pixel("linear", x, 2 * x + 5)
        state.apply_actions([{"id": f"pt{i}", "type": "add_point", "dataset": ds,
                              "point_id": f"p{i}", "x": px, "y": py}])
    run(at)
    html = html_text(at)
    assert "pd-csv" in html and "Dataset 1" in html  # the CSV preview has the points
    labels = {_attr(d, "label") for d in at.get("download_button")}
    assert {"Download CSV", "Download for Excel (.xlsx)"} <= labels
    assert not [t for t in at.sidebar.toggle if "BOM" in t.label]  # replaced by the .xlsx download
    at.session_state["y_scale"] = "Log"  # values are recomputed; still no errors
    run(at)


def test_store_and_reopen_graphs():
    at = with_image("linear", "first.png")
    calibrate(at)
    store = next(b for b in at.button if b.label == "Store this graph")
    store.click()
    run(at)
    lib = at.session_state["library"]
    assert len(lib) == 1
    first_id = next(iter(lib))
    assert lib[first_id]["calibrated"] and lib[first_id]["name"] == "first.png"
    # switch to a second graph: the first one stays in the library
    data = sample.render_sample("loglog")
    at.session_state["current_image"] = {"digest": library.digest_of(data), "bytes": data,
                                         "name": "second.png", "source": "upload"}
    at.session_state["current_graph_id"] = None
    run(at)
    assert not at.session_state["dz"].calibration_complete
    next(b for b in at.button if b.key == f"open_{first_id}").click()
    run(at)
    assert at.session_state["current_graph_id"] == first_id
    assert at.session_state["dz"].calibration_complete
    assert at.session_state["mode"] == "digitize"


def test_layout_sidebar_only_upload_library_and_export():
    at = with_image()
    assert len(at.main.get("file_uploader")) == 0  # big button only on the start page
    sidebar_inputs = [t.label for t in at.sidebar.text_input]
    assert sidebar_inputs == ["Graph name"]  # axes moved below the image
    assert not [r for r in at.sidebar.radio]
    main_inputs = [t.label for t in at.main.text_input]
    assert "X-axis name" in main_inputs and "Y-axis name" in main_inputs
    assert {r.label for r in at.main.radio} == {"X-axis scale", "Y-axis scale"}
    assert any(t.label == "Dark mode" for t in at.main.toggle)
    assert not any(t.label == "Dark mode" for t in at.sidebar.toggle)
    assert [t.value for t in at.title] == ["Plot Digitizer"]  # the header is just the name
    assert "NE 111 · Term project" not in html_text(at)


def test_no_emoji_in_the_interface():
    """The design uses words (and a few monochrome status icons), never emoji."""
    import re

    emoji = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
    root = Path(APP).parent
    files = [root / "app.py", *(root / "digitizer").glob("*.py"), *(root / "assets").glob("*.css"),
             *(root / "digitizer" / "frontend").glob("*.*")]
    found = {f.name: emoji.findall(f.read_text(encoding="utf-8")) for f in files}
    assert not {name: chars for name, chars in found.items() if chars}


def test_dark_mode_runs():
    at = with_image()
    at.session_state["dark_mode"] = True
    run(at)
