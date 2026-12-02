import base64
import json

import pytest

import sample_graphs as sample
from digitizer import image_utils, library
from digitizer.state import DigitizerState


def make_stored_graph(name="graph.png"):
    data = sample.render_sample("linear")
    loaded = image_utils.load_image(data)
    state = DigitizerState()
    state.apply_actions([
        {"id": "o", "type": "set_calib", "role": "origin", "x": 10, "y": 90, "values": {"x0": 0, "y0": 0}},
        {"id": "x", "type": "set_calib", "role": "x", "x": 90, "y": 90, "values": {"x1": 10}},
        {"id": "y", "type": "set_calib", "role": "y", "x": 10, "y": 10, "values": {"y1": 50}},
    ])
    state.add_point(state.active["id"], 50, 50)
    return library.make_entry(
        name=name, image=data, digest=library.digest_of(data),
        thumb=library.make_thumbnail(loaded.image), project=state.snapshot(),
        settings={"x_label": "Time (s)", "y_label": "Signal", "x_scale": "Linear", "y_scale": "Log"},
    )


def test_entry_summary_and_thumbnail():
    entry = make_stored_graph()
    assert entry["n_points"] == 1 and entry["n_datasets"] == 1 and entry["calibrated"]
    assert library.describe(entry) == "1 point · 1 dataset · calibrated"
    assert entry["thumb"].startswith(b"\x89PNG")
    thumb = image_utils.load_image(entry["thumb"])
    assert max(thumb.width, thumb.height) <= 240
    assert entry["settings"]["y_scale"] == "Log"


def test_export_and_import_round_trip():
    entry = make_stored_graph("my graph.png")
    data = library.export_library([entry])
    payload = json.loads(data)
    assert payload["format"] == library.FORMAT and len(payload["graphs"]) == 1
    entries, warnings = library.import_library(data)
    assert warnings == []
    (back,) = entries
    assert back["name"] == "my graph.png"
    assert back["image"] == entry["image"] and back["digest"] == entry["digest"]
    assert back["project"]["calib_values"] == entry["project"]["calib_values"]
    assert back["project"]["datasets"][0]["points"] == entry["project"]["datasets"][0]["points"]
    assert back["settings"] == entry["settings"]
    assert back["id"] != entry["id"]


def test_import_rejects_foreign_files_and_skips_bad_graphs():
    with pytest.raises(ValueError):
        library.import_library(b"not json at all")
    with pytest.raises(ValueError):
        library.import_library(json.dumps({"format": "something-else", "graphs": []}).encode())
    good = json.loads(library.export_library([make_stored_graph()]))["graphs"][0]
    bad_image = dict(good, image=base64.b64encode(b"nope").decode())
    payload = {"format": library.FORMAT, "version": 1, "graphs": [good, bad_image, "junk"]}
    entries, warnings = library.import_library(json.dumps(payload).encode())
    assert len(entries) == 1 and len(warnings) == 2


def test_clean_project_sanitises_untrusted_data():
    project = library.clean_project({
        "calib_px": {"origin": [1, 2], "x": ["a", 3], "y": [1, 2, 3]},
        "calib_values": {"x0": "5", "y0": float("nan"), "x1": True},
        "calib_target": "nonsense",
        "datasets": [
            {"id": "d1", "name": "  ", "color": "red", "points": [{"x": 1, "y": 2}, {"x": "inf", "y": 1}]},
            {"id": "d1", "name": "B" * 300, "color": "#00ff00", "points": "bad"},
            "junk",
        ],
        "active_id": "missing",
    })
    assert project["calib_px"] == {"origin": [1.0, 2.0], "x": None, "y": None}
    assert project["calib_values"] == {"x0": 5.0, "y0": None, "x1": None, "y1": None}
    assert project["calib_target"] is None
    first, second = project["datasets"]
    assert first["name"] == "Dataset 1" and first["color"].startswith("#")
    assert first["points"] == [{"id": first["points"][0]["id"], "x": 1.0, "y": 2.0}]
    assert second["id"] != first["id"] and len(second["name"]) == 100 and second["points"] == []
    assert project["active_id"] == first["id"]
    with pytest.raises(ValueError):
        library.clean_project("not a dict")
    assert library.clean_settings({"x_scale": "weird", "x_label": "t"}) == {
        "x_label": "t", "y_label": "y", "x_scale": "Linear", "y_scale": "Linear"}
