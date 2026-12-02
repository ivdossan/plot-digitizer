"""Plot Digitizer - NE 111 term project (single-page Streamlit app).

Extract numeric data from an image of a graph.

* Phase 1 - Calibrate: click the origin, a point on the x-axis and a point on
  the y-axis.  After each click the user types that point's value and picks a
  linear or logarithmic scale.  Phase 2 stays locked until all three points
  are placed and valued.  Tilted or slightly skewed scans are handled by an
  affine calibration.
* Phase 2 - Digitize: click on the data points of one or more named datasets.

Points appear instantly on the image and in a live, editable table and can be
downloaded as CSV.  Graphs (with all their work) can be stored in a library
and reopened later.  A dark-mode toggle sits next to the title.

Run locally with:   streamlit run app.py
"""

from __future__ import annotations

import math
import re
from html import escape
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import streamlit as st

from digitizer import calibration as cal
from digitizer import export, image_utils, library, ui
from digitizer.canvas import digitizer_canvas
from digitizer.state import ROLE_LABELS, ROLES, VALUE_LABELS, DigitizerState, new_id

APP_DIR = Path(__file__).resolve().parent
CANVAS_KEY = "pd_canvas"
WARN =":material/warning:"  # the only icon used in messages: something needs attention

st.set_page_config(
    page_title="Plot Digitizer",
    page_icon=str(APP_DIR / "assets" / "favicon.png"),
    layout="wide",
    initial_sidebar_state="expanded",
)

# --------------------------------------------------------------------------- #
# Session state                                                               #
# --------------------------------------------------------------------------- #
DEFAULTS: dict[str, Any] = {
    "x_label": "x", "y_label": "y",
    "x_scale": "Linear", "y_scale": "Linear",
    "mode": "calibrate",
    "dark_mode": False,
    "disp_grey": False, "disp_invert": False, "disp_auto": False,
    "disp_contrast": 1.0, "disp_brightness": 1.0,
    "view_straighten": False, "view_rotation": 0.0, "view_height": 640, "marker_size": 5,
    "exp_sig": 6, "exp_sort": False,
    "uploader_nonce": 0,       # changing the uploader key gives a fresh, empty uploader
    "import_nonce": 0,
    "current_image": None,     # {"digest", "bytes", "name"} of the open graph
    "current_graph_id": None,  # library entry linked to the open graph
    "graph_name": "",
    "library": {},             # stored graphs: id -> entry
    "load_error": None,
    "phase_notice": None,
}
for _key, _value in DEFAULTS.items():
    st.session_state.setdefault(_key, _value)
if "dz" not in st.session_state:
    st.session_state.dz = DigitizerState()

st.html(APP_DIR / "assets" / "styles.css")
if st.session_state.dark_mode:
    st.html(APP_DIR / "assets" / "dark.css")


def get_state() -> DigitizerState:
    return st.session_state.dz


def current_settings() -> dict[str, str]:
    return {k: st.session_state[k] for k in ("x_label", "y_label", "x_scale", "y_scale")}


def build_calibration(state: DigitizerState) -> tuple[cal.Calibration | None, str | None]:
    """The calibration, or (None, reason) if it is incomplete or invalid."""
    if not state.calibration_complete:
        return None, None
    try:
        return cal.Calibration(
            state.calib_px["origin"], state.calib_px["x"], state.calib_px["y"],
            x_log=st.session_state.x_scale == "Log", y_log=st.session_state.y_scale == "Log",
            **state.calib_values,
        ), None
    except cal.CalibrationError as exc:
        return None, str(exc)


def fmt_value(value: float | None) -> str:
    return "?" if value is None else f"{value:g}"


def slug(name: str | None) -> str:
    stem = Path(name or "graph").stem
    return re.sub(r"[^A-Za-z0-9_-]+", "-", stem).strip("-")[:60] or "graph"


# --------------------------------------------------------------------------- #
# Cached helpers                                                              #
# --------------------------------------------------------------------------- #
@st.cache_resource(show_spinner=False, max_entries=8)
def load_image_cached(digest: str, _data: bytes) -> image_utils.LoadedImage:
    return image_utils.load_image(_data)


@st.cache_resource(show_spinner=False, max_entries=12)
def display_image_cached(digest: str, grey: bool, invert: bool, auto: bool, contrast: float,
                         brightness: float, _loaded: image_utils.LoadedImage) -> tuple[str, int, int]:
    options = image_utils.DisplayOptions(greyscale=grey, invert=invert, autocontrast=auto,
                                         contrast=contrast, brightness=brightness)
    return image_utils.render_display(_loaded, options)


@st.cache_data(show_spinner=False, max_entries=64)
def thumbnail_cached(digest: str, _loaded: image_utils.LoadedImage) -> bytes:
    return library.make_thumbnail(_loaded.image)


# --------------------------------------------------------------------------- #
# Graph library                                                               #
# --------------------------------------------------------------------------- #
def store_current_graph(quiet: bool = False) -> str | None:
    """Store (or update) the open graph and all its work in the library."""
    cur = st.session_state.current_image
    if not cur:
        return None
    lib: dict[str, dict] = st.session_state.library
    gid = st.session_state.current_graph_id
    updating = gid in lib
    if not updating:
        if len(lib) >= library.MAX_GRAPHS:
            st.toast(f"The library is full ({library.MAX_GRAPHS} graphs). Remove one first.", icon=WARN)
            return None
        if library.total_bytes(lib) + len(cur["bytes"]) > library.MAX_TOTAL_BYTES:
            st.toast("The library is too large. Remove a stored graph first.", icon=WARN)
            return None
    loaded = load_image_cached(cur["digest"], cur["bytes"])
    name = (st.session_state.graph_name or "").strip() or cur["name"]
    entry = library.make_entry(
        name=name, image=cur["bytes"], digest=cur["digest"],
        thumb=thumbnail_cached(cur["digest"], loaded), project=get_state().snapshot(),
        settings=current_settings(), entry_id=gid if updating else None,
    )
    lib[entry["id"]] = entry
    st.session_state.current_graph_id = entry["id"]
    if not quiet:
        st.toast(f"{'Updated' if updating else 'Stored'} “{name}” in Stored graphs.")
    return entry["id"]


def keep_current_work() -> None:
    """Before switching graphs, store the open one automatically if it has work."""
    if st.session_state.current_image and get_state().has_work():
        name = (st.session_state.graph_name or "").strip() or st.session_state.current_image["name"]
        if store_current_graph(quiet=True):
            st.toast(f"“{name}” was kept in Stored graphs with its points.")


def switch_to_upload(data: bytes, name: str) -> None:
    digest = library.digest_of(data)
    try:
        load_image_cached(digest, data)
    except image_utils.ImageLoadError as exc:
        st.session_state.load_error = f"{name}: {exc}"
        return
    st.session_state.load_error = None
    cur = st.session_state.current_image
    if cur and cur["digest"] == digest:  # the same picture again: keep its work
        st.toast(f"“{name}” is already open.")
        return
    keep_current_work()
    st.session_state.current_image = {"digest": digest, "bytes": data, "name": name}
    st.session_state.current_graph_id = None
    st.session_state.graph_name = name
    get_state().reset_for_image(digest)
    st.session_state.mode = "calibrate"


def on_upload(key: str) -> None:
    """Open the image from the uploader ``key``, then give back empty uploaders.

    A fresh uploader keeps its "Upload" button visible at all times, so it is
    always clear how to bring in the next graph (the open graph is kept in the
    session, not in the uploader).  Used by the sidebar uploader and by the
    big upload button on the start page.
    """
    upload = st.session_state.get(key)
    st.session_state.uploader_nonce += 1
    if upload is not None:
        switch_to_upload(upload.getvalue(), upload.name)


def on_store() -> None:
    store_current_graph()


def on_graph_name() -> None:
    gid = st.session_state.current_graph_id
    name = (st.session_state.graph_name or "").strip()
    if name and gid in st.session_state.library:
        st.session_state.library[gid]["name"] = name


def open_graph(gid: str) -> None:
    entry = st.session_state.library.get(gid)
    if entry is None or gid == st.session_state.current_graph_id:
        return
    keep_current_work()
    state = get_state()
    state.load_project(entry["digest"], entry["project"])
    for key, value in entry["settings"].items():
        st.session_state[key] = value
    st.session_state.current_image = {"digest": entry["digest"], "bytes": entry["image"],
                                      "name": entry["name"]}
    st.session_state.current_graph_id = gid
    st.session_state.graph_name = entry["name"]
    st.session_state.load_error = None
    st.session_state.mode = "digitize" if build_calibration(state)[0] is not None else "calibrate"
    st.toast(f"Opened “{entry['name']}”.")


def remove_graph(gid: str) -> None:
    entry = st.session_state.library.pop(gid, None)
    if entry is None:
        return
    if st.session_state.current_graph_id == gid:
        st.session_state.current_graph_id = None  # the graph stays open, just no longer stored
    st.toast(f"Removed “{entry['name']}” from the library.")


def on_import() -> None:
    upload = st.session_state.get(f"lib_import_{st.session_state.import_nonce}")
    st.session_state.import_nonce += 1  # clear the import box
    if upload is None:
        return
    try:
        entries, warnings = library.import_library(upload.getvalue())
    except ValueError as exc:
        st.toast(str(exc), icon=WARN)
        return
    lib = st.session_state.library
    added = 0
    for entry in entries:
        duplicate = any(e["digest"] == entry["digest"] and e["name"] == entry["name"]
                        and e["n_points"] == entry["n_points"] for e in lib.values())
        if duplicate:
            continue
        if len(lib) >= library.MAX_GRAPHS:
            warnings.append(f"The library is full ({library.MAX_GRAPHS} graphs); the rest were skipped.")
            break
        lib[entry["id"]] = entry
        added += 1
    st.toast(f"Imported {added} graph{'s' if added != 1 else ''} into Stored graphs.")
    for warning in warnings:
        st.toast(warning, icon=WARN)


# --------------------------------------------------------------------------- #
# Other callbacks (run before the script body on the next rerun)              #
# --------------------------------------------------------------------------- #
def set_target(role: str) -> None:
    get_state().set_target(role)
    st.session_state.mode = "calibrate"


def reset_calibration() -> None:
    get_state().reset_calibration()


def on_mode_change() -> None:
    if st.session_state.mode == "digitize" and build_calibration(get_state())[0] is None:
        st.session_state.mode = "calibrate"  # Phase 2 stays locked until calibration is complete
        st.session_state.phase_notice = "Phase 2 unlocks once all three reference points are placed and valued."


def go_digitize() -> None:
    if build_calibration(get_state())[0] is not None:
        st.session_state.mode = "digitize"


def on_value_edit(key: str) -> None:
    text = (st.session_state.get(f"cv_{key}") or "").strip()
    state = get_state()
    try:
        value = cal.parse_number(text) if text else None
    except ValueError:
        st.toast(f"{VALUE_LABELS[key]}: “{text}” is not a number.", icon=WARN)
        return
    if state.set_calibration_values({key: value}) and build_calibration(state)[0] is not None:
        st.session_state.mode = "digitize"
        st.toast("Calibration complete. Phase 2: click on the data points.")


def new_dataset() -> None:
    get_state().add_dataset()
    st.session_state.mode = "digitize"


def delete_dataset(ds_id: str) -> None:
    state = get_state()
    ds = state.dataset(ds_id)
    if ds is not None and state.delete_dataset(ds_id):
        st.toast(f"Deleted “{ds['name']}”. Use Undo to bring it back.")


def clear_dataset(ds_id: str) -> None:
    get_state().clear_dataset(ds_id)


def on_active_change() -> None:
    get_state().set_active(st.session_state.active_ds)


def on_rename(ds_id: str) -> None:
    get_state().rename_dataset(ds_id, st.session_state.get(f"ds_name_{ds_id}", ""))


def on_recolor(ds_id: str) -> None:
    get_state().set_color(ds_id, st.session_state.get(f"ds_color_{ds_id}", ""))


def _edited_position(point: dict, delta: dict, calib: cal.Calibration | None,
                     problems: list[str]) -> tuple[float, float] | None:
    """New pixel position for an edited table row (data or pixel columns)."""
    if calib is not None and ("x" in delta or "y" in delta):
        cur_x, cur_y = (float(v) for v in calib.pixel_to_data(point["x"], point["y"]))
        new_x, new_y = delta.get("x", cur_x), delta.get("y", cur_y)
        if new_x is None or new_y is None:
            problems.append("A value was cleared. To remove a point, delete its row instead.")
            return None
        px, py = (float(v) for v in calib.data_to_pixel(float(new_x), float(new_y)))
        if not (math.isfinite(px) and math.isfinite(py)):
            problems.append("Values on a logarithmic axis must be greater than 0.")
            return None
        return px, py
    if "px" in delta or "py" in delta:
        new_x, new_y = delta.get("px", point["x"]), delta.get("py", point["y"])
        if new_x is None or new_y is None:
            problems.append("A pixel value was cleared. To remove a point, delete its row instead.")
            return None
        return float(new_x), float(new_y)
    return None


def _added_position(row: dict, calib: cal.Calibration | None) -> tuple[float, float] | None:
    x, y = row.get("x"), row.get("y")
    if calib is not None and x is not None and y is not None:
        px, py = (float(v) for v in calib.data_to_pixel(float(x), float(y)))
        if math.isfinite(px) and math.isfinite(py):
            return px, py
    px, py = row.get("px"), row.get("py")
    if px is not None and py is not None:
        return float(px), float(py)
    return None  # incomplete row: wait until both values are typed


def apply_table_edits(editor_key: str, ds_id: str, point_ids: list[str],
                      calib: cal.Calibration | None) -> None:
    """Apply edits from the points table; markers on the canvas follow automatically."""
    state = get_state()
    ds = state.dataset(ds_id)
    changes = st.session_state.get(editor_key) or {}
    if ds is None:
        return
    by_id = {p["id"]: dict(p) for p in ds["points"]}
    rows = [by_id[pid] for pid in point_ids if pid in by_id]
    problems: list[str] = []
    for row_index, delta in (changes.get("edited_rows") or {}).items():
        i = int(row_index)
        if 0 <= i < len(rows) and isinstance(delta, dict):
            new_pos = _edited_position(rows[i], delta, calib, problems)
            if new_pos is not None:
                rows[i]["x"], rows[i]["y"] = new_pos
    deleted = {int(i) for i in changes.get("deleted_rows") or []}
    rows = [r for i, r in enumerate(rows) if i not in deleted]
    shown = set(point_ids)  # keep points clicked on the canvas after the table was drawn
    rows += [dict(p) for p in ds["points"] if p["id"] not in shown]
    for added in changes.get("added_rows") or []:
        new_pos = _added_position(added, calib) if isinstance(added, dict) else None
        if new_pos is not None:
            rows.append({"id": new_id("p"), "x": new_pos[0], "y": new_pos[1]})
    state.replace_points(ds_id, rows)
    for message in problems:
        st.toast(message, icon=WARN)


def md_escape(text: str) -> str:
    """Escape Markdown so a file name is shown literally."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|>~])", r"\\\1", text)


# Widgets that only exist once a graph is open (they are not on the start page).
GRAPH_WIDGET_KEYS = (
    "mode", "x_label", "y_label", "x_scale", "y_scale",
    "disp_grey", "disp_invert", "disp_auto", "disp_contrast", "disp_brightness",
    "view_straighten", "view_rotation", "view_height", "marker_size",
)


def keep_widget_values(keys: tuple[str, ...]) -> None:
    """Re-assert session-state values for widgets that were not on the page last run.

    Streamlit only pushes a session-state value into a widget in the run where
    the value was set.  Widgets that first appear in a later run (for example
    after the start page) would otherwise show their own defaults - a slider
    would jump to its minimum - and overwrite the stored value.
    """
    for key in keys:
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]


# =========================================================================== #
# Sidebar: upload, stored graphs and export options                           #
# =========================================================================== #
state = get_state()
with st.sidebar:
    st.markdown("### Upload a graph")
    st.file_uploader(
        "Upload a graph image",           # the heading above says it; the label stays for screen readers
        type=list(image_utils.SUPPORTED_EXTENSIONS),
        key=f"uploader_{st.session_state.uploader_nonce}",
        on_change=on_upload,
        args=(f"uploader_{st.session_state.uploader_nonce}",),
        label_visibility="collapsed",
    )
    cur = st.session_state.current_image
    lib = st.session_state.library
    if cur is not None:
        st.caption(f"Open now: **{md_escape(cur['name'])}**. Uploading another image switches to "
                   "it; a graph with points is kept in Stored graphs.")
    else:
        st.caption("Click **Upload** or drop a graph image on the box. Colour and greyscale "
                   "images both work.")
    is_stored = cur is not None and st.session_state.current_graph_id in lib
    st.text_input("Graph name", key="graph_name", disabled=cur is None, max_chars=120,
                  on_change=on_graph_name, placeholder="upload a graph first")
    st.button("Update stored graph" if is_stored else "Store this graph", on_click=on_store,
              disabled=cur is None, width="stretch",
              help="Keep this graph with its reference points and data points so you can reopen "
                   "it later from Stored graphs.")
    with st.expander(f"Stored graphs ({len(lib)})", expanded=bool(lib)):
        if not lib:
            st.caption("No stored graphs yet. Press **Store this graph** to keep the current "
                       "graph and its points. Graphs are also stored automatically when you "
                       "switch to another graph.")
        for entry in sorted(lib.values(), key=lambda e: e["saved_at"], reverse=True):
            is_current = entry["id"] == st.session_state.current_graph_id
            c_img, c_info = st.columns([1, 1.6], vertical_alignment="center")
            c_img.image(entry["thumb"], width="stretch")
            with c_info:
                st.html(ui.library_item(entry["name"], library.describe(entry), entry["saved_at"],
                                        is_current))
                with st.container(horizontal=True, gap="small"):
                    st.button("Open", key=f"open_{entry['id']}", on_click=open_graph,
                              args=(entry["id"],), disabled=is_current,
                              help="Open this graph with its saved work.")
                    st.button("Remove", key=f"remove_{entry['id']}", on_click=remove_graph,
                              args=(entry["id"],), help="Remove from the library.")
        if lib:
            entries_snapshot = list(lib.values())
            st.download_button(
                "Download library (.json)",
                data=lambda: library.export_library(entries_snapshot),
                file_name="plot-digitizer-library.json",
                mime="application/json",
                on_click="ignore",
                width="stretch",
                help="Stored graphs last while this browser tab is open. Download them to keep "
                     "them, and import the file next time.",
            )
        st.file_uploader("Import a library file (.json)", type=["json"],
                         key=f"lib_import_{st.session_state.import_nonce}", on_change=on_import)

    with st.expander("Export options"):
        st.slider("Significant figures", 3, 10, key="exp_sig")
        st.toggle("Sort each dataset by x", key="exp_sort",
                  help="Off: points are exported in the order they were clicked.")
        st.caption("Both downloads use these settings. For Excel, use **Download for Excel "
                   "(.xlsx)** under the CSV preview: it opens correctly whatever the "
                   "computer's regional settings.")

cur = st.session_state.current_image
loaded: image_utils.LoadedImage | None = None
if cur is not None:
    try:
        loaded = load_image_cached(cur["digest"], cur["bytes"])
    except image_utils.ImageLoadError as exc:  # should not happen: images are checked on upload
        st.session_state.load_error = str(exc)
        st.session_state.current_image = cur = None
if loaded is not None and state.image_key != cur["digest"]:
    state.reset_for_image(cur["digest"])

# --------------------------------------------------------------------------- #
# Apply the clicks sent by the canvas (before the widgets below are created)  #
# --------------------------------------------------------------------------- #
if loaded is not None:
    canvas_value = st.session_state.get(CANVAS_KEY)
    if isinstance(canvas_value, dict):
        outcome = state.apply_actions(canvas_value.get("actions"))
        for axis, scale in outcome.scales.items():
            st.session_state[f"{axis}_scale"] = scale
        if outcome.calibration_completed:
            _cal, _err = build_calibration(state)
            if _cal is not None:
                st.session_state.mode = "digitize"
                st.toast("Calibration complete. Phase 2: click on the data points.")
            else:
                st.toast(f"All three points have values, but: {_err}", icon=WARN)
        for _message in outcome.messages:
            st.toast(_message)

# =========================================================================== #
# Main area                                                                   #
# =========================================================================== #
with st.container(key="pd_header", horizontal=True, horizontal_alignment="distribute",
                  vertical_alignment="center"):
    st.title("Plot Digitizer", anchor=False, width="content")
    st.toggle("Dark mode", key="dark_mode")
if st.session_state.load_error:
    st.error(st.session_state.load_error, icon=":material/error:")

if loaded is None:
    # Start page: just one big upload button (the sidebar uploader works too).
    with st.container(key="start_upload"):
        start_key = f"start_uploader_{st.session_state.uploader_nonce}"
        st.file_uploader(
            "Upload a graph image",
            type=list(image_utils.SUPPORTED_EXTENSIONS),
            key=start_key,
            on_change=on_upload,
            args=(start_key,),
            label_visibility="collapsed",
        )
    st.html(ui.how_it_works())
    st.html(ui.footer())
    st.stop()

keep_widget_values(GRAPH_WIDGET_KEYS)  # before any of these widgets is created

x_label = st.session_state.x_label.strip() or "x"
y_label = st.session_state.y_label.strip() or "y"
x_log = st.session_state.x_scale == "Log"
y_log = st.session_state.y_scale == "Log"
values = state.calib_values
calibration, calib_error = build_calibration(state)
if st.session_state.mode == "digitize" and calibration is None:
    st.session_state.mode = "calibrate"  # Phase 2 needs a complete, valid calibration

# ----------------------------------------------------------- derived data ---
data_xy: dict[str, tuple[np.ndarray, np.ndarray]] = {}
for ds in state.datasets:
    if calibration is not None and ds["points"]:
        px = np.array([p["x"] for p in ds["points"]], dtype=float)
        py = np.array([p["y"] for p in ds["points"]], dtype=float)
        xv, yv = calibration.pixel_to_data(px, py)
        data_xy[ds["id"]] = (np.asarray(xv, dtype=float), np.asarray(yv, dtype=float))
    else:
        data_xy[ds["id"]] = (np.array([]), np.array([]))

rotation = float(st.session_state.view_rotation)
if st.session_state.view_straighten:
    origin_px, x_px = state.calib_px["origin"], state.calib_px["x"]
    if origin_px and x_px:
        x0, x1 = values["x0"], values["x1"]
        rotation = cal.axis_tilt_deg(origin_px, x_px, x0 is None or x1 is None or x1 >= x0)

# --------------------------------------------------------------- stepper ---
mode = st.session_state.get("mode") or "calibrate"
placed = sum(state.calib_px[r] is not None for r in ROLES)
valued = sum(v is not None for v in values.values())
total = state.total_points()
calib_detail = ("axes calibrated" if calibration is not None
                else "check the values" if calib_error else f"{placed}/3 points · {valued}/4 values")
st.html(ui.stepper([
    ("Upload", f"{loaded.width}×{loaded.height} px · {'greyscale' if loaded.is_greyscale else 'colour'}", "done"),
    ("Calibrate", calib_detail,
     "done" if calibration is not None else "current"),
    ("Digitize", f"{total} point{'s' if total != 1 else ''} · {len(state.datasets)} dataset{'s' if len(state.datasets) != 1 else ''}"
     if calibration is not None else "unlocks after calibration",
     "locked" if calibration is None else ("current" if mode == "digitize" else ("done" if total else "todo"))),
    ("Export CSV", "CSV ready" if calibration is not None and total else "after digitizing",
     "done" if calibration is not None and total else "todo"),
]))

# ---------------------------------------------------------- phase controls --
# Undo / Redo live in the canvas toolbar (one set, next to the image).
st.segmented_control(
    "Phase",
    options=["calibrate", "digitize"],
    format_func=lambda m: "Phase 1 · Calibrate axes" if m == "calibrate" else "Phase 2 · Digitize data",
    key="mode",
    required=True,
    label_visibility="collapsed",
    on_change=on_mode_change,
)
mode = st.session_state.get("mode") or "calibrate"
if st.session_state.phase_notice:
    st.warning(st.session_state.phase_notice, icon=":material/lock:")
    st.session_state.phase_notice = None

if mode == "calibrate":
    # One button per reference point: it names the point (with the same tag as
    # on the image), shows its value once placed, and gets a check when done.
    log = {axis: " · log" if st.session_state[f"{axis}_scale"] == "Log" else "" for axis in ("x", "y")}
    labels = {
        "origin": f"O · origin ({fmt_value(values['x0'])}, {fmt_value(values['y0'])})",
        "x": f"X₁ · x = {fmt_value(values['x1'])}{log['x']}",
        "y": f"Y₁ · y = {fmt_value(values['y1'])}{log['y']}",
    }
    unplaced = {"origin": "O · origin", "x": "X₁ · on the x-axis", "y": "Y₁ · on the y-axis"}
    with st.container(horizontal=True, vertical_alignment="center", key="pd_refs_row"):
        for role in ROLES:
            st.button(
                labels[role] if state.calib_px[role] else unplaced[role],
                icon=":material/check:" if state.role_done(role) else None,
                key=f"target_{role}",
                type="primary" if state.calib_target == role else "secondary",
                on_click=set_target, args=(role,),
                help=f"Click here, then click the {ROLE_LABELS[role].lower()} on the image and type its value.",
            )
        st.button("Reset calibration", on_click=reset_calibration,
                  disabled=not any(state.calib_px.values()))
    if calibration is not None:
        tilt = calibration.tilt_deg if abs(calibration.tilt_deg) >= 0.005 else 0.0  # no "-0.00°"
        message = (f"Calibrated. Scan tilt {tilt:+.2f}°, axes meet at "
                   f"{calibration.axes_angle_deg:.1f}° – rotation is corrected automatically. "
                   "Phase 2 is unlocked.")
        kind = "warn" if calibration.warnings else "ok"
        if calibration.warnings:
            message += " " + calibration.warnings[0]
    elif calib_error:
        message, kind = f"{calib_error} Click the reference point on the image to change its value.", "error"
    else:
        steps = state.missing_steps()
        message = ("Still needed before Phase 2: " + "; ".join(steps) + ". Click each point on the "
                   "image, then type its value in the box that opens.")
        kind = "info"
    st.html(ui.calibration_message(message, kind))
    if any(state.calib_px.values()):
        with st.expander("Edit the reference values"):
            vcols = st.columns(4)
            for vcol, key in zip(vcols, ("x0", "y0", "x1", "y1")):
                st.session_state[f"cv_{key}"] = "" if values[key] is None else f"{values[key]:.12g}"
                vcol.text_input(VALUE_LABELS[key], key=f"cv_{key}", on_change=on_value_edit, args=(key,),
                                placeholder="value")
            st.caption("Values accept 2.5, 1e-3, 10^4 or 2×10^-3. Log-scale values must be greater "
                       "than 0. Change the axis scales under Axes & image options below the image.")
    if calibration is not None:
        st.button("Continue to Phase 2: digitize the data", type="primary", on_click=go_digitize)
else:
    active = state.active
    st.session_state.active_ds = state.active_id  # keep the widgets in sync with the state
    for _wkey, _wval in ((f"ds_name_{active['id']}", active["name"]),
                         (f"ds_color_{active['id']}", active["color"])):
        if st.session_state.get(_wkey) != _wval:
            st.session_state[_wkey] = _wval
    # One row that wraps on narrow screens (columns would squeeze the buttons).
    with st.container(horizontal=True, vertical_alignment="bottom", key="pd_dataset_row"):
        # Streamlit stores a selectbox value as its label, so labels must not change
        # while the widget lives (no point counts here - they are shown in the chips).
        st.selectbox(
            "Active dataset",
            options=[d["id"] for d in state.datasets],
            format_func=lambda i: state.dataset(i)["name"],
            key="active_ds",
            on_change=on_active_change,
            width=230,
        )
        st.text_input("Dataset name", key=f"ds_name_{active['id']}", on_change=on_rename,
                      args=(active["id"],), max_chars=60, width=230)
        st.color_picker("Colour", key=f"ds_color_{active['id']}", on_change=on_recolor,
                        args=(active["id"],))
        st.button("New dataset", on_click=new_dataset,
                  help="Start a new line/series; it gets the next colour.")
        # A new key after every change re-creates the popover closed, so it never
        # stays open over the next dataset after a delete.
        with st.popover("Delete", key=f"del_pop_{state.revision}"):
            st.markdown(f"**{escape(active['name'])}** · {len(active['points'])} point(s)")
            st.button("Clear its points", on_click=clear_dataset, args=(active["id"],),
                      width="stretch", disabled=not active["points"])
            st.button("Delete dataset", type="primary", on_click=delete_dataset,
                      args=(active["id"],), width="stretch")
            st.caption("Both can be undone.")
    st.html(ui.dataset_chips(state.datasets, state.active_id))

# ------------------------------------------------------------------ canvas --
image_url, _disp_w, _disp_h = display_image_cached(
    cur["digest"], st.session_state.disp_grey, st.session_state.disp_invert,
    st.session_state.disp_auto, float(st.session_state.disp_contrast),
    float(st.session_state.disp_brightness), loaded,
)
display_key = (f"{cur['digest']}:{int(st.session_state.disp_grey)}{int(st.session_state.disp_invert)}"
               f"{int(st.session_state.disp_auto)}:{st.session_state.disp_contrast}:"
               f"{st.session_state.disp_brightness}")
digitizer_canvas(
    key=CANVAS_KEY,
    image=image_url,
    image_key=display_key,
    image_digest=cur["digest"],
    width=loaded.width,
    height=loaded.height,
    mode=mode,
    calib_target=state.calib_target,
    calib=state.calib_px,
    calib_values=state.calib_values,
    x_scale=st.session_state.x_scale,
    y_scale=st.session_state.y_scale,
    datasets=[{"id": d["id"], "name": d["name"], "color": d["color"], "points": d["points"]}
              for d in state.datasets],
    active=state.active_id,
    transform=calibration.to_js() if calibration is not None else None,
    grid=cal.grid_lines(calibration, loaded.width, loaded.height) if calibration is not None else None,
    rotation=rotation,
    acked=list(state.recent_acks),
    can_undo=state.can_undo,
    can_redo=state.can_redo,
    marker_size=int(st.session_state.marker_size),
    x_label=x_label,
    y_label=y_label,
    view_height=int(st.session_state.view_height),
    sig=int(st.session_state.exp_sig),
    dark=bool(st.session_state.dark_mode),
)

# ============================================== axes and image options ==
st.markdown("### Axes & image options")
with st.container(border=True):
    a1, a2, a3, a4 = st.columns([1.3, 1.3, 1, 1], vertical_alignment="bottom")
    a1.text_input("X-axis name", key="x_label", max_chars=60)
    a2.text_input("Y-axis name", key="y_label", max_chars=60)
    a3.radio("X-axis scale", ["Linear", "Log"], key="x_scale", horizontal=True)
    a4.radio("Y-axis scale", ["Linear", "Log"], key="y_scale", horizontal=True)
    st.caption("The names head the table and the CSV. Reference values are typed on the image "
               "in Phase 1, where the scales can be set too.")
    with st.expander("Image & view options"):
        v1, v2, v3 = st.columns(3)
        with v1:
            st.toggle("Show as greyscale", key="disp_grey")
            st.toggle("Invert colours", key="disp_invert")
            st.toggle("Auto-contrast", key="disp_auto", help="Stretch faint scans to the full range.")
        with v2:
            st.slider("Contrast", 0.5, 3.0, step=0.1, key="disp_contrast")
            st.slider("Brightness", 0.5, 2.0, step=0.05, key="disp_brightness")
            st.slider("Marker size", 3, 10, key="marker_size")
        with v3:
            st.toggle("Straighten view using the x-axis", key="view_straighten",
                      help="Rotates the view so the calibrated x-axis is horizontal. Purely visual: "
                           "the calibration already corrects for the tilt.")
            st.slider("Rotate view (°)", -45.0, 45.0, step=0.5, key="view_rotation",
                      disabled=st.session_state.view_straighten,
                      help="Purely visual – coordinates are not affected.")
            st.slider("Canvas height (px)", 420, 1000, step=20, key="view_height")

# ==================================================================== data ==
st.markdown("### Data")
series: list[export.Series] = []
series_colors: list[str] = []
for ds in state.datasets:
    xs, ys = data_xy[ds["id"]]
    if len(xs) == 0:
        continue
    if st.session_state.exp_sort:
        order = np.argsort(xs, kind="stable")
        xs, ys = xs[order], ys[order]
    series.append(export.Series(ds["name"], xs.tolist(), ys.tolist()))
    series_colors.append(ds["color"])
rows = export.build_rows(series, x_label, y_label, int(st.session_state.exp_sig))

left, right = st.columns([1.25, 1], gap="large")
with left:
    active = state.active
    st.html(f'<div class="pd-section-title"><span class="pd-dot" style="background:{escape(active["color"])}"></span>'
            f'Points of “{escape(active["name"])}” <small>editable</small></div>')
    pts = active["points"]
    px = np.array([p["x"] for p in pts], dtype=float)
    py = np.array([p["y"] for p in pts], dtype=float)
    if calibration is not None and len(pts):
        tx, ty = (np.asarray(v, dtype=float) for v in calibration.pixel_to_data(px, py))
    else:
        tx = ty = np.full(len(pts), np.nan)
    table = pd.DataFrame({"n": np.arange(1, len(pts) + 1), "x": tx, "y": ty, "px": px, "py": py})
    editor_key = f"editor_{active['id']}_{state.revision}"
    st.data_editor(
        table,
        key=editor_key,
        on_change=apply_table_edits,
        args=(editor_key, active["id"], [p["id"] for p in pts], calibration),
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        height=min(420, 38 + 35 * (len(table) + 2)),
        column_config={
            "n": st.column_config.NumberColumn("#", disabled=True, width="small"),
            "x": st.column_config.NumberColumn(x_label, format="%.6g", disabled=calibration is None,
                                               help="Data value – edit to move the marker."),
            "y": st.column_config.NumberColumn(y_label, format="%.6g", disabled=calibration is None,
                                               help="Data value – edit to move the marker."),
            "px": st.column_config.NumberColumn("x (px)", format="%.1f",
                                                help="Horizontal pixel position in the original image."),
            "py": st.column_config.NumberColumn("y (px)", format="%.1f",
                                                help="Vertical pixel position (downwards) in the original image."),
        },
    )
    st.caption("Edit a value to move its marker on the image · select rows and press Delete to "
               "remove them · use the empty bottom row to add a point by its values.")

with right:
    st.html('<div class="pd-section-title">CSV preview <small>exactly what is downloaded</small></div>')
    if calibration is None:
        st.info("Complete the calibration (Phase 1) to see data values here.")
    st.html(ui.csv_preview(rows, series_colors))
    file_stem = f"{slug(st.session_state.graph_name or cur['name'])}_digitized"
    st.download_button(
        "Download CSV",
        data=export.rows_to_csv(rows).encode("utf-8"),
        file_name=f"{file_stem}.csv",
        mime="text/csv",
        type="primary",
        on_click="ignore",
        disabled=not series,
        width="stretch",
        help="The required format: comma-separated, with decimal points.",
    )
    # Excel opens a CSV with the PC's regional settings (on a ";" / decimal-comma
    # system every row lands in column A), so offer a real workbook as well.
    xlsx_rows, xlsx_colors = [list(row) for row in rows], list(series_colors)
    st.download_button(
        "Download for Excel (.xlsx)",
        data=lambda: export.rows_to_xlsx(xlsx_rows, xlsx_colors),
        file_name=f"{file_stem}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        on_click="ignore",
        disabled=not series,
        width="stretch",
        help="The same table as an Excel workbook: values are real numbers, dataset names "
             "sit over their two columns and the columns are sized to fit.",
    )

st.html(ui.footer())
