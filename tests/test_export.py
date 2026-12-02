from digitizer import export


def test_csv_matches_the_example_in_the_project_brief():
    series = [
        export.Series("Dataset 1", [0, 1, 2], [2, 4, 6]),
        export.Series("Dataset 2", [3, 2, 5], [1, 2, 2]),
        export.Series("Dataset 3", [5, 4, 3], [2, 4, 1]),
    ]
    text = export.to_csv(series, "x-label", "y-label")
    assert text == (
        "Dataset 1,,Dataset 2,,Dataset 3,\n"
        "x-label,y-label,x-label,y-label,x-label,y-label\n"
        "0,2,3,1,5,2\n"
        "1,4,2,2,4,4\n"
        "2,6,5,2,3,1\n"
    )


def test_shorter_datasets_are_padded_with_empty_cells():
    rows = export.build_rows(
        [export.Series("A", [1, 2, 3], [4, 5, 6]), export.Series("B", [7], [8])], "t", "v"
    )
    assert rows[0] == ["A", "", "B", ""]
    assert rows[1] == ["t", "v", "t", "v"]
    assert rows[2:] == [["1", "4", "7", "8"], ["2", "5", "", ""], ["3", "6", "", ""]]


def test_number_formatting_uses_significant_figures():
    assert export.format_number(2.0) == "2"
    assert export.format_number(0.5) == "0.5"
    assert export.format_number(1.23456789, sig=4) == "1.235"
    assert export.format_number(3.2e-7) == "3.2e-7"
    assert export.format_number(-0.0) == "0"
    assert export.format_number(float("nan")) == ""
    assert export.format_number(None) == ""


def test_labels_with_commas_and_quotes_are_quoted_and_bom_is_optional():
    text = export.to_csv([export.Series('Run "A", hot', [1], [2])], "Time, s", "µm", excel_bom=True)
    assert text.startswith("﻿")
    first, second, _ = text.lstrip("﻿").splitlines()
    assert first == '"Run ""A"", hot",'
    assert second == '"Time, s",µm'


def test_no_series_gives_empty_csv():
    assert export.to_csv([], "x", "y") == ""


def test_xlsx_has_the_csv_layout_with_real_numbers():
    import io

    import pytest

    openpyxl = pytest.importorskip("openpyxl")
    rows = export.build_rows(
        [export.Series("Run A", [1, 2.5, 3], [10, 1e-5, -4.25]), export.Series("=1+1", [7], [8])],
        "Time (µs)", "Velocity (m/s²)",
    )
    data = export.rows_to_xlsx(rows, ["#2f7d4f", "#6a55c2"])
    ws = openpyxl.load_workbook(io.BytesIO(data)).active
    # row 1: dataset names, each over its two columns
    assert ws["A1"].value == "Run A" and ws["C1"].value == "=1+1"
    assert ws["C1"].data_type == "s"                  # a name is never run as a formula
    assert {str(r) for r in ws.merged_cells.ranges} == {"A1:B1", "C1:D1"}
    # row 2: axis names (symbols intact)
    assert [ws.cell(2, c).value for c in range(1, 5)] == ["Time (µs)", "Velocity (m/s²)"] * 2
    # values are numbers, not text, so Excel shows them with the reader's decimal mark
    assert [ws.cell(r, 1).value for r in (3, 4, 5)] == [1, 2.5, 3]
    assert ws["B4"].value == 1e-5 and isinstance(ws["B4"].value, float)
    assert ws["B5"].value == -4.25 and ws["C3"].value == 7 and ws["D3"].value == 8
    assert ws["C4"].value is None and ws["D5"].value is None   # shorter dataset: empty cells
    assert ws.freeze_panes == "A3"
    assert all(ws.column_dimensions[c].width >= 10 for c in "ABCD")
    assert ws.column_dimensions["B"].width >= len("Velocity (m/s²)")


def test_xlsx_with_no_rows_is_an_empty_workbook():
    import io

    import pytest

    openpyxl = pytest.importorskip("openpyxl")
    ws = openpyxl.load_workbook(io.BytesIO(export.rows_to_xlsx([]))).active
    assert ws.max_row == 1 and ws["A1"].value is None
