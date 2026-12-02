"""Library of stored graphs.

Each stored graph keeps the original image, a thumbnail, the axis settings
and the whole digitizing project (reference points and their values, all
datasets), so it can be reopened later exactly as it was left.

The library lives in the browser session.  It can also be downloaded as one
``.json`` file and imported again, to keep graphs between visits.  Imported
files are validated and sanitised before use.
"""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import io
import json
import math
import re
from datetime import datetime
from typing import Any

from PIL import Image

from .image_utils import ImageLoadError, load_image
from .state import PALETTE, ROLES, SCALES, empty_values, new_id

FORMAT = "plot-digitizer-library"
VERSION = 1
MAX_GRAPHS = 30
MAX_TOTAL_BYTES = 250 * 1024 * 1024  # keep the session's memory use reasonable
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def digest_of(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def make_thumbnail(img: Image.Image, max_side: int = 240) -> bytes:
    thumb = img.copy()
    thumb.thumbnail((max_side, max_side))
    if thumb.mode not in ("RGB", "L"):
        thumb = thumb.convert("RGB")
    buffer = io.BytesIO()
    thumb.save(buffer, format="PNG")
    return buffer.getvalue()


def summarize(project: dict[str, Any]) -> dict[str, Any]:
    datasets = project.get("datasets") or []
    calib_px = project.get("calib_px") or {}
    values = project.get("calib_values") or {}
    calibrated = all(calib_px.get(r) for r in ROLES) and all(
        values.get(k) is not None for k in ("x0", "y0", "x1", "y1"))
    return {
        "n_points": sum(len(ds.get("points") or []) for ds in datasets),
        "n_datasets": len(datasets),
        "calibrated": bool(calibrated),
    }


def make_entry(*, name: str, image: bytes, digest: str, thumb: bytes, project: dict[str, Any],
               settings: dict[str, Any], entry_id: str | None = None) -> dict[str, Any]:
    return {
        "id": entry_id or new_id("g"),
        "name": name,
        "digest": digest,
        "image": image,
        "thumb": thumb,
        "project": copy.deepcopy(project),
        "settings": clean_settings(settings),
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        **summarize(project),
    }


def total_bytes(entries: dict[str, dict[str, Any]]) -> int:
    return sum(len(e["image"]) for e in entries.values())


def describe(entry: dict[str, Any]) -> str:
    pts = entry["n_points"]
    parts = [f"{pts} point{'s' if pts != 1 else ''}", f"{entry['n_datasets']} dataset{'s' if entry['n_datasets'] != 1 else ''}"]
    parts.append("calibrated" if entry["calibrated"] else "not calibrated")
    return " · ".join(parts)


# --------------------------------------------------------------------------- #
# Validation of stored / imported data                                        #
# --------------------------------------------------------------------------- #
def _num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def clean_settings(settings: Any) -> dict[str, str]:
    s = settings if isinstance(settings, dict) else {}
    return {
        "x_label": str(s.get("x_label") or "x")[:60],
        "y_label": str(s.get("y_label") or "y")[:60],
        "x_scale": s.get("x_scale") if s.get("x_scale") in SCALES else "Linear",
        "y_scale": s.get("y_scale") if s.get("y_scale") in SCALES else "Linear",
    }


def clean_project(project: Any) -> dict[str, Any]:
    """Return a safe, complete project dict (raises ValueError if unusable)."""
    if not isinstance(project, dict):
        raise ValueError("missing digitizing data")
    raw_px = project.get("calib_px") if isinstance(project.get("calib_px"), dict) else {}
    calib_px: dict[str, list[float] | None] = {}
    for role in ROLES:
        p = raw_px.get(role)
        pair = (_num(p[0]), _num(p[1])) if isinstance(p, (list, tuple)) and len(p) == 2 else (None, None)
        calib_px[role] = [pair[0], pair[1]] if None not in pair else None

    raw_values = project.get("calib_values") if isinstance(project.get("calib_values"), dict) else {}
    values = empty_values()
    for key in values:
        values[key] = _num(raw_values.get(key))

    datasets: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for ds in project.get("datasets") or []:
        if not isinstance(ds, dict):
            continue
        points = []
        for p in ds.get("points") or []:
            if isinstance(p, dict) and _num(p.get("x")) is not None and _num(p.get("y")) is not None:
                pid = str(p.get("id") or "")[:40] or new_id("p")
                points.append({"id": pid, "x": _num(p["x"]), "y": _num(p["y"])})
        ds_id = str(ds.get("id") or "")[:40]
        if not ds_id or ds_id in seen_ids:
            ds_id = new_id("d")
        seen_ids.add(ds_id)
        color = ds.get("color") if isinstance(ds.get("color"), str) and _HEX.match(ds["color"]) \
            else PALETTE[len(datasets) % len(PALETTE)]
        name = str(ds.get("name") or "").strip()[:100] or f"Dataset {len(datasets) + 1}"
        datasets.append({"id": ds_id, "name": name, "color": color, "points": points})
    if not datasets:
        datasets = [{"id": new_id("d"), "name": "Dataset 1", "color": PALETTE[0], "points": []}]
    active = project.get("active_id")
    if active not in {ds["id"] for ds in datasets}:
        active = datasets[0]["id"]
    target = project.get("calib_target")
    if target not in ROLES:
        target = None
    return {"calib_px": calib_px, "calib_values": values, "calib_target": target,
            "datasets": datasets, "active_id": active}


# --------------------------------------------------------------------------- #
# Export / import                                                             #
# --------------------------------------------------------------------------- #
def export_library(entries: list[dict[str, Any]]) -> bytes:
    payload = {
        "format": FORMAT,
        "version": VERSION,
        "exported_at": datetime.now().isoformat(timespec="seconds"),
        "graphs": [
            {
                "name": e["name"],
                "saved_at": e["saved_at"],
                "settings": e["settings"],
                "project": e["project"],
                "image": base64.b64encode(e["image"]).decode("ascii"),
            }
            for e in entries
        ],
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def import_library(data: bytes) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse a library file. Returns (entries, warnings about skipped graphs)."""
    try:
        payload = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("This file is not a Plot Digitizer library (.json).") from exc
    if not isinstance(payload, dict) or payload.get("format") != FORMAT:
        raise ValueError("This file is not a Plot Digitizer library (.json).")
    graphs = payload.get("graphs")
    if not isinstance(graphs, list):
        raise ValueError("The library file contains no graphs.")
    entries: list[dict[str, Any]] = []
    warnings: list[str] = []
    for i, graph in enumerate(graphs, 1):
        try:
            if not isinstance(graph, dict):
                raise ValueError("unreadable entry")
            image = base64.b64decode(str(graph.get("image") or ""), validate=True)
            loaded = load_image(image)
            entry = make_entry(
                name=str(graph.get("name") or f"Graph {i}").strip()[:120] or f"Graph {i}",
                image=image,
                digest=digest_of(image),
                thumb=make_thumbnail(loaded.image),
                project=clean_project(graph.get("project")),
                settings=clean_settings(graph.get("settings")),
            )
            if isinstance(graph.get("saved_at"), str):
                entry["saved_at"] = graph["saved_at"][:20]
            entries.append(entry)
        except (ValueError, TypeError, binascii.Error, ImageLoadError) as exc:
            warnings.append(f"Graph {i} was skipped ({exc}).")
    return entries, warnings
