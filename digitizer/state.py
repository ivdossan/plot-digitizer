"""Session model of the digitizer: calibration points, datasets and history.

Everything is stored in *original image pixel* coordinates.  Data values are
computed from the pixels whenever they are needed, so changing a calibration
value, an axis scale or a reference point instantly updates every point.

Calibration needs three reference points (origin, a point on the x-axis and a
point on the y-axis), each placed on the image *and* given its value by the
user: x0 and y0 for the origin, x1 for the x-axis point and y1 for the y-axis
point.  Only when all three are placed and valued is the calibration complete.

The browser canvas sends batches of *actions* (each with a unique id).  Ids
already processed are skipped, which makes delivery idempotent: re-sent or
duplicated batches can never add a point twice.
"""

from __future__ import annotations

import copy
import math
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any

ROLES: tuple[str, str, str] = ("origin", "x", "y")
ROLE_LABELS: dict[str, str] = {"origin": "Origin", "x": "X-axis point", "y": "Y-axis point"}
VALUE_KEYS: dict[str, tuple[str, ...]] = {"origin": ("x0", "y0"), "x": ("x1",), "y": ("y1",)}
VALUE_LABELS: dict[str, str] = {"x0": "x₀", "y0": "y₀", "x1": "x₁", "y1": "y₁"}
SCALES: tuple[str, str] = ("Linear", "Log")

# Dataset colours, in a fixed order; each new dataset gets the next unused one.
# Warm, slightly muted hues that stay distinct: every colour has >= 3:1 contrast
# on a white plot, neighbours in the list stay apart for colour-blind readers
# (OKLab delta E >= 12 under protan/deutan simulation) and the first four are
# all mutually distinct.  Green comes first to match the app's accent.
PALETTE: tuple[str, ...] = (
    "#2f7d4f",  # green
    "#6a55c2",  # violet
    "#c4547e",  # rose
    "#b07f0c",  # ochre
    "#1e9a86",  # teal
    "#d2652d",  # terracotta
    "#3a6ea5",  # slate blue
    "#c43d36",  # brick
)


def new_id(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:12]}"


def _finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _finite_pair(x: Any, y: Any) -> tuple[float, float] | None:
    fx, fy = _finite(x), _finite(y)
    if fx is None or fy is None:
        return None
    return fx, fy


def empty_values() -> dict[str, float | None]:
    return {key: None for key in ("x0", "y0", "x1", "y1")}


@dataclass
class ActionResult:
    changed: bool = False
    calibration_completed: bool = False
    scales: dict[str, str] = field(default_factory=dict)  # axis -> "Linear" / "Log"
    messages: list[str] = field(default_factory=list)


class DigitizerState:
    """Mutable digitizer state kept in ``st.session_state`` (one per browser tab)."""

    MAX_HISTORY = 200
    MAX_REMEMBERED_ACTIONS = 5000
    ACK_WINDOW = 200

    def __init__(self) -> None:
        self.image_key: str | None = None
        self.calib_px: dict[str, list[float] | None] = {r: None for r in ROLES}
        self.calib_values: dict[str, float | None] = empty_values()
        self.calib_target: str | None = "origin"
        self.datasets: list[dict[str, Any]] = []
        self.active_id: str | None = None
        self.revision = 0  # bumps on every change (used to refresh the table editor)
        self._undo: list[dict[str, Any]] = []
        self._redo: list[dict[str, Any]] = []
        self._seen: set[str] = set()
        self._seen_order: deque[str] = deque()
        self.recent_acks: deque[str] = deque(maxlen=self.ACK_WINDOW)
        self.add_dataset(record=False)

    # ------------------------------------------------------------------ history
    def snapshot(self) -> dict[str, Any]:
        """Deep copy of the project (calibration + datasets), e.g. for the library."""
        return copy.deepcopy(
            {
                "calib_px": self.calib_px,
                "calib_values": self.calib_values,
                "calib_target": self.calib_target,
                "datasets": self.datasets,
                "active_id": self.active_id,
            }
        )

    def _restore(self, snap: dict[str, Any]) -> None:
        self.calib_px = snap["calib_px"]
        self.calib_values = snap.get("calib_values") or empty_values()
        self.calib_target = snap["calib_target"]
        self.datasets = snap["datasets"]
        self.active_id = snap["active_id"]
        if not self.datasets:
            self.add_dataset(record=False)
        if self.dataset(self.active_id) is None:
            self.active_id = self.datasets[0]["id"]

    def _checkpoint(self) -> None:
        self._undo.append(self.snapshot())
        if len(self._undo) > self.MAX_HISTORY:
            del self._undo[0]
        self._redo.clear()

    def _touch(self) -> None:
        self.revision += 1

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self.snapshot())
        self._restore(self._undo.pop())
        self._touch()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self.snapshot())
        self._restore(self._redo.pop())
        self._touch()
        return True

    def has_work(self) -> bool:
        """True if anything was placed (worth keeping when switching graphs)."""
        return self.total_points() > 0 or any(self.calib_px.values())

    # ----------------------------------------------------------------- datasets
    def dataset(self, ds_id: str | None) -> dict[str, Any] | None:
        for ds in self.datasets:
            if ds["id"] == ds_id:
                return ds
        return None

    @property
    def active(self) -> dict[str, Any]:
        ds = self.dataset(self.active_id)
        if ds is None:
            ds = self._ensure_dataset()
        return ds

    def _ensure_dataset(self) -> dict[str, Any]:
        if not self.datasets:
            return self.add_dataset(record=False)
        self.active_id = self.datasets[0]["id"]
        return self.datasets[0]

    def next_color(self) -> str:
        used = {ds["color"].lower() for ds in self.datasets}
        for color in PALETTE:
            if color not in used:
                return color
        return PALETTE[len(self.datasets) % len(PALETTE)]

    def _unique_name(self, base: str, exclude_id: str | None = None) -> str:
        names = {ds["name"] for ds in self.datasets if ds["id"] != exclude_id}
        if base not in names:
            return base
        n = 2
        while f"{base} ({n})" in names:
            n += 1
        return f"{base} ({n})"

    def add_dataset(self, name: str | None = None, record: bool = True) -> dict[str, Any]:
        if record:
            self._checkpoint()
        if not name:
            n = len(self.datasets) + 1
            while any(ds["name"] == f"Dataset {n}" for ds in self.datasets):
                n += 1
            name = f"Dataset {n}"
        ds = {
            "id": new_id("d"),
            "name": self._unique_name(name.strip() or "Dataset"),
            "color": self.next_color(),
            "points": [],
        }
        self.datasets.append(ds)
        self.active_id = ds["id"]
        self._touch()
        return ds

    def delete_dataset(self, ds_id: str) -> bool:
        ds = self.dataset(ds_id)
        if ds is None:
            return False
        self._checkpoint()
        index = self.datasets.index(ds)
        self.datasets.remove(ds)
        if not self.datasets:
            self.add_dataset(record=False)
        elif self.active_id == ds_id:
            self.active_id = self.datasets[min(index, len(self.datasets) - 1)]["id"]
        self._touch()
        return True

    def rename_dataset(self, ds_id: str, name: str) -> bool:
        ds = self.dataset(ds_id)
        clean = (name or "").strip()
        if ds is None or not clean or clean == ds["name"]:
            return False
        self._checkpoint()
        ds["name"] = self._unique_name(clean, exclude_id=ds_id)
        self._touch()
        return True

    def set_color(self, ds_id: str, color: str) -> bool:
        ds = self.dataset(ds_id)
        if ds is None or not isinstance(color, str) or not color.startswith("#"):
            return False
        if color.lower() == ds["color"].lower():
            return False
        self._checkpoint()
        ds["color"] = color
        self._touch()
        return True

    def set_active(self, ds_id: str) -> None:
        if self.dataset(ds_id) is not None and ds_id != self.active_id:
            self.active_id = ds_id
            self._touch()

    def clear_dataset(self, ds_id: str) -> bool:
        ds = self.dataset(ds_id)
        if ds is None or not ds["points"]:
            return False
        self._checkpoint()
        ds["points"] = []
        self._touch()
        return True

    # ------------------------------------------------------------------- points
    def _find_point(self, ds_id: str, point_id: str) -> tuple[dict | None, dict | None]:
        ds = self.dataset(ds_id)
        if ds is None:
            return None, None
        for pt in ds["points"]:
            if pt["id"] == point_id:
                return ds, pt
        return ds, None

    def add_point(self, ds_id: str, x: float, y: float, point_id: str | None = None) -> bool:
        ds = self.dataset(ds_id)
        pair = _finite_pair(x, y)
        if ds is None or pair is None:
            return False
        if not point_id or any(p["id"] == point_id for p in ds["points"]):
            point_id = new_id("p")
        self._checkpoint()
        ds["points"].append({"id": point_id, "x": pair[0], "y": pair[1]})
        self._touch()
        return True

    def move_point(self, ds_id: str, point_id: str, x: float, y: float) -> bool:
        _, pt = self._find_point(ds_id, point_id)
        pair = _finite_pair(x, y)
        if pt is None or pair is None:
            return False
        self._checkpoint()
        pt["x"], pt["y"] = pair
        self._touch()
        return True

    def delete_point(self, ds_id: str, point_id: str) -> bool:
        ds, pt = self._find_point(ds_id, point_id)
        if ds is None or pt is None:
            return False
        self._checkpoint()
        ds["points"].remove(pt)
        self._touch()
        return True

    def replace_points(self, ds_id: str, points: list[dict[str, Any]]) -> bool:
        """Replace all points of a dataset (used by the editable table)."""
        ds = self.dataset(ds_id)
        if ds is None:
            return False
        clean = []
        for p in points:
            pair = _finite_pair(p.get("x"), p.get("y"))
            if pair is not None:
                clean.append({"id": p.get("id") or new_id("p"), "x": pair[0], "y": pair[1]})
        if clean == ds["points"]:
            return False
        self._checkpoint()
        ds["points"] = clean
        self._touch()
        return True

    def total_points(self) -> int:
        return sum(len(ds["points"]) for ds in self.datasets)

    # -------------------------------------------------------------- calibration
    @property
    def points_placed(self) -> bool:
        return all(self.calib_px[r] is not None for r in ROLES)

    @property
    def values_entered(self) -> bool:
        return all(v is not None for v in self.calib_values.values())

    @property
    def calibration_complete(self) -> bool:
        """All three reference points are placed *and* have their values."""
        return self.points_placed and self.values_entered

    def role_done(self, role: str) -> bool:
        return self.calib_px[role] is not None and all(
            self.calib_values[k] is not None for k in VALUE_KEYS[role]
        )

    def missing_steps(self) -> list[str]:
        """What is still needed before the calibration is complete."""
        steps = []
        for role in ROLES:
            if self.calib_px[role] is None:
                steps.append(f"place the {ROLE_LABELS[role].lower()}")
            else:
                missing = [VALUE_LABELS[k] for k in VALUE_KEYS[role] if self.calib_values[k] is None]
                if missing:
                    steps.append(f"enter {' and '.join(missing)}")
        return steps

    def _next_target(self) -> str | None:
        return next((r for r in ROLES if not self.role_done(r)), None)

    def set_target(self, role: str | None) -> None:
        if role is None or role in ROLES:
            self.calib_target = role
            self._touch()

    def set_calibration_point(
        self, role: str, x: float, y: float, advance: bool = True,
        values: dict[str, Any] | None = None,
    ) -> bool:
        """Place (or move) a reference point, optionally with its value(s).

        Returns True if this completed the calibration.
        """
        pair = _finite_pair(x, y)
        if role not in ROLES or pair is None:
            return False
        was_complete = self.calibration_complete
        self._checkpoint()
        self.calib_px[role] = [pair[0], pair[1]]
        for key in VALUE_KEYS[role]:
            if values and key in values:
                self.calib_values[key] = _finite(values[key])
        if advance:
            self.calib_target = self._next_target()
        self._touch()
        return not was_complete and self.calibration_complete

    def set_calibration_values(self, updates: dict[str, Any]) -> bool:
        """Change typed reference values. Returns True if this completed the calibration."""
        changes = {}
        for key, value in updates.items():
            if key in self.calib_values:
                v = None if value is None else _finite(value)
                if (value is None or v is not None) and v != self.calib_values[key]:
                    changes[key] = v
        if not changes:
            return False
        was_complete = self.calibration_complete
        self._checkpoint()
        self.calib_values.update(changes)
        if self.calib_target is None or self.role_done(self.calib_target):
            self.calib_target = self._next_target()
        self._touch()
        return not was_complete and self.calibration_complete

    def clear_calibration_point(self, role: str) -> bool:
        if role not in ROLES or self.calib_px[role] is None:
            return False
        self._checkpoint()
        self.calib_px[role] = None
        for key in VALUE_KEYS[role]:
            self.calib_values[key] = None
        self.calib_target = role
        self._touch()
        return True

    def reset_calibration(self) -> None:
        if any(self.calib_px.values()) or any(v is not None for v in self.calib_values.values()):
            self._checkpoint()
        self.calib_px = {r: None for r in ROLES}
        self.calib_values = empty_values()
        self.calib_target = "origin"
        self._touch()

    # ------------------------------------------------------------ graph switch
    def reset_for_image(self, image_key: str) -> None:
        """Start a fresh project for a newly uploaded image."""
        self.image_key = image_key
        self.calib_px = {r: None for r in ROLES}
        self.calib_values = empty_values()
        self.calib_target = "origin"
        self.datasets = []
        self._undo.clear()
        self._redo.clear()
        self.add_dataset(record=False)

    def load_project(self, image_key: str, project: dict[str, Any]) -> None:
        """Replace the current project with a stored one (from the graph library)."""
        self.image_key = image_key
        self._undo.clear()
        self._redo.clear()
        self._restore(copy.deepcopy(project))
        if self.calib_target is not None and self.calib_target not in ROLES:
            self.calib_target = self._next_target()
        self._touch()

    # ------------------------------------------------------------ canvas events
    def _remember(self, action_id: str) -> None:
        self._seen.add(action_id)
        self._seen_order.append(action_id)
        self.recent_acks.append(action_id)
        while len(self._seen_order) > self.MAX_REMEMBERED_ACTIONS:
            self._seen.discard(self._seen_order.popleft())

    def apply_actions(self, actions: Any) -> ActionResult:
        """Apply a batch of canvas actions; ids seen before are ignored."""
        result = ActionResult()
        if not isinstance(actions, list):
            return result
        for action in actions[:1000]:
            if not isinstance(action, dict):
                continue
            action_id = action.get("id")
            if not isinstance(action_id, str) or not action_id or action_id in self._seen:
                continue
            self._remember(action_id)
            kind = action.get("type")
            ds_id = action.get("dataset")
            if kind == "add_point":
                result.changed |= self.add_point(
                    ds_id, action.get("x"), action.get("y"), action.get("point_id")
                )
            elif kind == "move_point":
                result.changed |= self.move_point(
                    ds_id, action.get("point_id"), action.get("x"), action.get("y")
                )
            elif kind == "delete_point":
                result.changed |= self.delete_point(ds_id, action.get("point_id"))
            elif kind == "set_calib":
                values = action.get("values") if isinstance(action.get("values"), dict) else None
                advance = action.get("advance")
                if advance is None:
                    advance = not action.get("drag", False)
                done = self.set_calibration_point(
                    action.get("role"), action.get("x"), action.get("y"),
                    advance=bool(advance), values=values,
                )
                result.changed = True
                result.calibration_completed |= done
                scales = action.get("scales")
                if isinstance(scales, dict):
                    for axis in ("x", "y"):
                        if scales.get(axis) in SCALES:
                            result.scales[axis] = scales[axis]
            elif kind == "clear_calib":
                result.changed |= self.clear_calibration_point(action.get("role"))
            elif kind == "undo":
                if self.undo():
                    result.changed = True
                else:
                    result.messages.append("Nothing to undo.")
            elif kind == "redo":
                if self.redo():
                    result.changed = True
                else:
                    result.messages.append("Nothing to redo.")
        return result
