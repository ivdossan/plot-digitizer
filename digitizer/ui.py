"""HTML building blocks for the page (styled by ``assets/styles.css``).

All user-provided text (dataset names, axis labels, graph names) is escaped.
"""

from __future__ import annotations

import re
from html import escape
from typing import Iterable, Sequence

_HEX = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$")


def _color(value: str) -> str:
    return value if isinstance(value, str) and _HEX.match(value) else "#6b6457"


_STATE_TEXT = {"done": "done", "current": "current step", "todo": "to do", "locked": "locked"}


def stepper(steps: Sequence[tuple[str, str, str]]) -> str:
    """``steps`` = (title, detail, state) with state in {"done", "current", "todo", "locked"}.

    The marker is drawn in CSS: a check when done, a dot when current, an
    empty ring to do and a dashed ring when locked.  (No numbers, so the
    steps never clash with the "Phase 1 / Phase 2" names.)
    """
    items = []
    for i, (title, detail, state) in enumerate(steps, 1):
        current = ' aria-current="step"' if state == "current" else ""
        items.append(
            f'<li class="pd-step pd-step--{escape(state)}"{current} '
            f'title="Step {i}: {escape(title)} ({_STATE_TEXT.get(state, escape(state))})">'
            f'<span class="pd-step-icon" aria-hidden="true"></span>'
            f'<span class="pd-step-body"><b>{escape(title)}</b><small>{escape(detail)}</small></span></li>'
        )
    return (f'<div class="pd-stepper-wrap"><ol class="pd-stepper" aria-label="Progress">'
            f'{"".join(items)}</ol></div>')


def dataset_chips(datasets: Iterable[dict], active_id: str | None) -> str:
    chips = []
    for ds in datasets:
        color = _color(ds["color"])
        cls = "pd-chip pd-chip--active" if ds["id"] == active_id else "pd-chip"
        chips.append(
            f'<span class="{cls}" style="border-color:{color}">'
            f'<span class="pd-dot" style="background:{color}"></span>{escape(ds["name"])}'
            f'<small>{len(ds["points"])}</small></span>'
        )
    return f'<div class="pd-chips">{"".join(chips)}</div>'


def calibration_message(message: str, kind: str) -> str:
    """One status line under the reference-point buttons (kind: ok / warn / info / error)."""
    role = "alert" if kind == "error" else "status"
    return f'<div class="pd-calib-msg pd-calib-msg--{escape(kind)}" role="{role}">{escape(message)}</div>'


def how_it_works() -> str:
    """One quiet line under the start page's upload button."""
    steps = (
        ("Upload", "a graph image"),
        ("Calibrate", "the axes with three reference points"),
        ("Digitize", "the data and download a CSV"),
    )
    items = "".join(f"<li><b>{escape(a)}</b> {escape(b)}</li>" for a, b in steps)
    return f'<ol class="pd-howto" aria-label="How it works">{items}</ol>'


def library_item(name: str, details: str, saved_at: str, current: bool) -> str:
    badge = '<div class="pd-lib-meta"><span class="pd-lib-current">open now</span></div>' if current else ""
    return (
        f'<div class="pd-lib-item"><div class="pd-lib-name" title="{escape(name)}">{escape(name)}</div>'
        f'{badge}<div class="pd-lib-meta">{escape(details)}</div>'
        f'<div class="pd-lib-meta">stored {escape(saved_at)}</div></div>'
    )


def csv_preview(rows: Sequence[Sequence[str]], colors: Sequence[str], max_rows: int = 250) -> str:
    """HTML version of the export table (dataset names span their two columns)."""
    if not rows or not rows[0]:
        return '<div class="pd-empty">No points yet – click on the graph to add some.</div>'
    n_sets = len(rows[0]) // 2
    head1 = "".join(
        f'<th colspan="2" class="pd-ds-head" style="border-bottom-color:{_color(colors[i])}">'
        f'<span class="pd-dot" style="background:{_color(colors[i])}"></span>{escape(rows[0][2 * i])}</th>'
        for i in range(n_sets)
    )
    head2 = "".join(f"<th>{escape(v)}</th>" for v in rows[1])
    body_rows = rows[2:2 + max_rows]
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(v)}</td>" for v in row) + "</tr>" for row in body_rows
    )
    if not body:
        body = f'<tr><td colspan="{len(rows[1])}" class="pd-muted">no values yet</td></tr>'
    note = ""
    if len(rows) - 2 > max_rows:
        note = f'<div class="pd-muted pd-note">Showing the first {max_rows} of {len(rows) - 2} rows – the download contains all of them.</div>'
    return (
        f'<div class="pd-csv"><table><thead><tr>{head1}</tr><tr class="pd-sub">{head2}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>{note}"
    )


def footer() -> str:
    return (
        '<div class="pd-footer">Plot Digitizer · NE 111 term project · built with Streamlit, '
        "NumPy, pandas and Pillow</div>"
    )
