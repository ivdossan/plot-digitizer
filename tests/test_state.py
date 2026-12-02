from digitizer.state import PALETTE, DigitizerState


def act(state, **action):
    return state.apply_actions([action])


def calibrate(state, values=True):
    """Place the three reference points (with their values unless values=False)."""
    vals = {"origin": {"x0": 0, "y0": 0}, "x": {"x1": 10}, "y": {"y1": 50}}
    pos = {"origin": (0, 100), "x": (100, 100), "y": (0, 0)}
    result = None
    for i, role in enumerate(("origin", "x", "y")):
        action = {"id": f"cal{i}{values}", "type": "set_calib", "role": role,
                  "x": pos[role][0], "y": pos[role][1], "advance": True}
        if values:
            action["values"] = vals[role]
        result = state.apply_actions([action])
    return result


def test_points_undo_redo():
    s = DigitizerState()
    ds = s.active["id"]
    s.add_point(ds, 10, 20)
    s.add_point(ds, 30, 40)
    assert [(p["x"], p["y"]) for p in s.active["points"]] == [(10, 20), (30, 40)]
    assert s.undo() and len(s.active["points"]) == 1
    assert s.redo() and len(s.active["points"]) == 2
    pid = s.active["points"][0]["id"]
    s.move_point(ds, pid, 11, 21)
    s.delete_point(ds, s.active["points"][1]["id"])
    assert [(p["x"], p["y"]) for p in s.active["points"]] == [(11, 21)]
    s.undo()
    s.undo()
    assert [(p["x"], p["y"]) for p in s.active["points"]] == [(10, 20), (30, 40)]


def test_actions_are_idempotent_and_acknowledged():
    s = DigitizerState()
    ds = s.active["id"]
    batch = [{"id": "a1", "type": "add_point", "dataset": ds, "point_id": "p1", "x": 1, "y": 2}]
    s.apply_actions(batch)
    s.apply_actions(batch)  # re-sent batch must not duplicate the point
    assert len(s.active["points"]) == 1
    assert "a1" in s.recent_acks
    s.apply_actions([{"type": "add_point"}, "junk", {"id": "a2", "type": "add_point",
                                                    "dataset": ds, "x": "nan", "y": 1}])
    assert len(s.active["points"]) == 1


def test_calibration_needs_points_and_values():
    s = DigitizerState()
    result = calibrate(s, values=False)
    assert s.points_placed and not s.values_entered
    assert not s.calibration_complete and not result.calibration_completed
    assert s.calib_target == "origin"  # the first point without a value is the next target
    assert s.missing_steps() == ["enter x₀ and y₀", "enter x₁", "enter y₁"]
    s2 = DigitizerState()
    result = calibrate(s2)
    assert result.calibration_completed and s2.calibration_complete
    assert s2.calib_values == {"x0": 0.0, "y0": 0.0, "x1": 10.0, "y1": 50.0}
    assert s2.calib_target is None and s2.missing_steps() == []


def test_values_can_be_typed_later_and_completion_is_reported_once():
    s = DigitizerState()
    calibrate(s, values=False)
    assert not s.set_calibration_values({"x0": 0, "y0": 0, "x1": 10})
    assert s.set_calibration_values({"y1": "50"})  # completes the calibration
    assert not s.set_calibration_values({"y1": 50})  # unchanged -> nothing to do
    assert not s.set_calibration_values({"y1": "abc"})
    assert s.calib_values["y1"] == 50.0


def test_scales_are_reported_and_dragging_keeps_values():
    s = DigitizerState()
    result = act(s, id="o", type="set_calib", role="origin", x=0, y=100,
                 values={"x0": 1, "y0": 0.1}, scales={"x": "Log", "y": "Log", "z": "Log"}, advance=True)
    assert result.scales == {"x": "Log", "y": "Log"}
    act(s, id="o2", type="set_calib", role="origin", x=5, y=105, advance=False)
    assert s.calib_px["origin"] == [5, 105]
    assert s.calib_values["x0"] == 1 and s.calib_values["y0"] == 0.1


def test_clearing_a_point_clears_its_values_and_undo_restores_them():
    s = DigitizerState()
    calibrate(s)
    act(s, id="c", type="clear_calib", role="y")
    assert s.calib_px["y"] is None and s.calib_values["y1"] is None
    assert s.calib_target == "y" and not s.calibration_complete
    act(s, id="u", type="undo")
    assert s.calibration_complete and s.calib_values["y1"] == 50.0
    s.reset_calibration()
    assert not any(s.calib_px.values()) and all(v is None for v in s.calib_values.values())


def test_snapshot_and_load_project_round_trip():
    s = DigitizerState()
    calibrate(s)
    s.add_point(s.active["id"], 3, 4)
    snap = s.snapshot()
    other = DigitizerState()
    other.load_project("img2", snap)
    assert other.image_key == "img2" and other.calibration_complete
    assert other.total_points() == 1 and not other.can_undo
    snap["datasets"][0]["points"].clear()  # the snapshot is a deep copy
    assert other.total_points() == 1


def test_datasets_get_distinct_colours_and_one_always_remains():
    s = DigitizerState()
    for _ in range(4):
        s.add_dataset()
    colours = [ds["color"] for ds in s.datasets]
    assert len(set(colours)) == 5 and colours == list(PALETTE[:5])
    names = [ds["name"] for ds in s.datasets]
    assert names == [f"Dataset {i}" for i in range(1, 6)]
    for ds in list(s.datasets):
        s.delete_dataset(ds["id"])
    assert len(s.datasets) == 1 and s.active_id == s.datasets[0]["id"]


def test_rename_is_unique_and_undoable():
    s = DigitizerState()
    second = s.add_dataset()
    s.rename_dataset(second["id"], "Dataset 1")
    assert second["name"] == "Dataset 1 (2)"
    s.undo()
    assert s.dataset(second["id"])["name"] == "Dataset 2"


def test_new_image_resets_the_project_and_has_work():
    s = DigitizerState()
    assert not s.has_work()
    s.add_point(s.active["id"], 1, 1)
    act(s, id="x1", type="set_calib", role="origin", x=0, y=0, values={"x0": 0, "y0": 0})
    assert s.has_work()
    s.reset_for_image("abc")
    assert s.total_points() == 0 and not any(s.calib_px.values())
    assert all(v is None for v in s.calib_values.values())
    assert not s.can_undo and s.image_key == "abc" and not s.has_work()
