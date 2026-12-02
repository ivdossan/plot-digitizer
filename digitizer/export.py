"""CSV export in the layout required by the project brief.

Datasets sit side by side, two columns each::

    Dataset 1,,Dataset 2,,Dataset 3,
    x-label,y-label,x-label,y-label,x-label,y-label
    0,2,3,1,5,2
    1,4,2,2,4,4
    2,6,5,2,3,1

Row 1 holds the dataset names, row 2 the axis names, and every following row
the (x, y) values in the order the points were clicked.  Shorter datasets are
padded with empty cells.  The same table can also be written as an Excel
workbook (``rows_to_xlsx``), which opens correctly whatever the computer's
regional settings.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Series:
    name: str
    x: Sequence[float]
    y: Sequence[float]


def format_number(value: float | None, sig: int = 6) -> str:
    """Format with ``sig`` significant figures (``1.5``, ``0.002``, ``3.2e-07``)."""
    if value is None:
        return ""
    v = float(value)
    if not math.isfinite(v):
        return ""
    if v == 0:
        return "0"
    text = f"{v:.{max(1, int(sig))}g}"
    if "e" in text:
        mantissa, exponent = text.split("e")
        text = f"{mantissa}e{int(exponent)}"
    return text


def build_rows(
    series: Sequence[Series], x_label: str, y_label: str, sig: int = 6
) -> list[list[str]]:
    """Rows of the export table (header row 1, header row 2, then values)."""
    if not series:
        return []
    names: list[str] = []
    labels: list[str] = []
    for s in series:
        names += [s.name, ""]
        labels += [x_label, y_label]
    rows = [names, labels]
    for i in range(max(len(s.x) for s in series)):
        row: list[str] = []
        for s in series:
            if i < len(s.x):
                row += [format_number(s.x[i], sig), format_number(s.y[i], sig)]
            else:
                row += ["", ""]
        rows.append(row)
    return rows


def rows_to_csv(rows: Sequence[Sequence[str]], excel_bom: bool = False) -> str:
    """Serialise rows as CSV text (optionally with a UTF-8 BOM for Excel)."""
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    text = buffer.getvalue()
    return "﻿" + text if excel_bom else text


def to_csv(
    series: Sequence[Series], x_label: str, y_label: str, sig: int = 6, excel_bom: bool = False
) -> str:
    return rows_to_csv(build_rows(series, x_label, y_label, sig), excel_bom)


# --------------------------------------------------------------------------- #
# Excel workbook                                                              #
# --------------------------------------------------------------------------- #
# Excel reads a CSV with the computer's regional settings: where the list
# separator is ";" and the decimal mark "," (e.g. Brazil, much of Europe) every
# row of a comma-separated file lands in column A as text.  A workbook stores
# real numbers instead, so it opens the same way everywhere and shows each
# value with the reader's own decimal mark.
_XLSX_INK = "26231D"     # same warm ink, muted text and hairlines as the app
_XLSX_MUTED = "6B6457"
_XLSX_RULE = "C9BEA9"
_XLSX_HAIR = "E6DFD1"


def _hex6(color: str | None, fallback: str = _XLSX_RULE) -> str:
    text = (color or "").lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    try:
        int(text, 16)
    except ValueError:
        return fallback
    return text.upper() if len(text) == 6 else fallback


def _cell_value(text: str) -> float | str | None:
    """Numbers become real numbers; empty cells stay empty."""
    if text == "":
        return None
    try:
        value = float(text)
    except ValueError:
        return text
    return value if math.isfinite(value) else text


def rows_to_xlsx(rows: Sequence[Sequence[str]], colors: Sequence[str] = ()) -> bytes:
    """The export table as an Excel workbook (.xlsx) in the same layout as the CSV.

    Row 1 holds the dataset names, each merged over its x and y columns and
    underlined in the dataset's colour; row 2 the axis names; then the values
    as numbers.  Columns are sized to their contents and rows 1-2 stay visible
    while scrolling.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Digitized data"
    wb.properties.creator = "Plot Digitizer"

    def put(row: int, col: int, value: float | str | None):
        cell = ws.cell(row=row, column=col, value=value)
        if isinstance(value, str):
            cell.data_type = "s"      # text stays text: a name like "=1+1" is never a formula
        return cell

    if rows:
        names, labels = list(rows[0]), list(rows[1]) if len(rows) > 1 else []
        n_cols = max(len(row) for row in rows)
        hair, rule = Side(style="thin", color=_XLSX_HAIR), Side(style="thin", color=_XLSX_RULE)

        for i in range((n_cols + 1) // 2):           # row 1: dataset names
            col = 2 * i + 1
            accent = Side(style="medium", color=_hex6(colors[i] if i < len(colors) else None))
            cell = put(1, col, names[col - 1] if col - 1 < len(names) else "")
            cell.font = Font(bold=True, color=_XLSX_INK)
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.border = Border(bottom=accent, left=hair if i else Side())
            if col + 1 <= n_cols:
                ws.cell(row=1, column=col + 1).border = Border(bottom=accent)
                ws.merge_cells(start_row=1, start_column=col, end_row=1, end_column=col + 1)

        for col, text in enumerate(labels, start=1):  # row 2: axis names
            cell = put(2, col, text)
            cell.font = Font(color=_XLSX_MUTED)
            cell.alignment = Alignment(horizontal="center")
            cell.border = Border(bottom=rule, left=hair if col % 2 and col > 1 else Side())

        for r, row in enumerate(rows[2:], start=3):  # values
            for col, text in enumerate(row, start=1):
                cell = put(r, col, _cell_value(text))
                if col % 2 and col > 1:
                    cell.border = Border(left=hair)

        for col in range(1, n_cols + 1):              # fit the columns to their contents
            longest = max((len(str(row[col - 1])) for row in rows[1:] if col - 1 < len(row)), default=0)
            name = names[(col - 1) // 2 * 2] if (col - 1) // 2 * 2 < len(names) else ""
            width = max(10, longest + 3, len(name) / 2 + 3)   # a name spans two columns
            ws.column_dimensions[get_column_letter(col)].width = min(width, 45)
        ws.freeze_panes = "A3"

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
