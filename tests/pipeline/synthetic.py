"""DESNZ-shaped workbooks, generated at test time and never committed.

The real spreadsheets are not in git, so a fresh clone and CI need something to read. A workbook
is described by a dict of the cells to write, (sheet, row, column letter) -> value. That dict is
the ground truth: it comes from neither the pipeline nor the oracle, and a test changes it to
change the file.

openpyxl cannot write some things a real file can hold (a cached formula value, every digit of a
float, empty text), so `rewrite` and `set_cell` edit the saved XML.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.utils import get_column_letter

FRONT, FACTORS, NOTES = "Front page", "Factors by Category", "Notes"
FRONT_XML, FACTORS_XML = "xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"
NOTES_XML = "xl/worksheets/sheet3.xml"
HEADER_ROW = 6
HEADER = ["ID", "Scope", "Level 1", "Level 2", "Level 3", "Level 4", "Column Text", "UOM",
          "GHG/Unit", "GHG Conversion Factor 2025"]
ROWS: list[list] = [
    ["1_100_1000_15_1", "Scope 1", "Fuels", "Gaseous fuels", "Butane", None, "Energy",
     "tonnes", "kg CO2e", 3033.38067],
    ["1_100_1000_15_2", "Scope 1", "Fuels", "Gaseous fuels", "Butane", None, "Energy",
     "litres", "kg CO₂e", 0],
    ["1_100_1000_15_3", "Scope 1", "Fuels", "  padded  ", "Bütane — ≤5%", None, None,
     "kWh (Net CV)", "kg CO2e", None],
    ["1_100_1000_15_4", "Scope 1", "Fuels", "line one\nline two", 'He said "hi", then left',
     "x", " leading", "kWh (Gross CV)", "kg CO2e", 0.13096],
]


def cells(header_row: int = HEADER_ROW, order: list[int] | None = None, end: bool = True) -> dict:
    """A well-formed 2025 v1 workbook. `order` permutes the factor columns (0 = ID)."""
    out = {
        (FRONT, 1, "A"): "UK Government GHG Conversion Factors",
        (FRONT, 5, "C"): "Year:",
        (FRONT, 5, "D"): 2025,
        (FRONT, 6, "C"): "Version:",
        (FRONT, 6, "D"): 1,
        (FRONT, 17, "B"): dt.datetime(2025, 6, 10, 13, 45),
        (FRONT, 21, "A"): "Year: ",               # stripped only to find the label
        (FRONT, 21, "B"): 2025,
        (FRONT, 22, "A"): "Version:",
        (FRONT, 22, "B"): 1,
        (FACTORS, 1, "A"): FACTORS,
        (FACTORS, 300, "AB"): "far away",
        (NOTES, 3, "C"): "hidden note",
        (NOTES, 5000, "AU"): "last corner",
    }
    order = order or list(range(len(HEADER)))
    table: list[list] = [HEADER, *ROWS]
    for offset, values in enumerate(table):
        for column, source in enumerate(order, start=1):
            if values[source] is not None:
                out[FACTORS, header_row + offset, get_column_letter(column)] = values[source]
    if end:
        out[FACTORS, header_row + len(table), "B"] = "END"
    return out


def build(path: Path, written: dict) -> Path:
    """Write the cells. Only sheets that have cells are made, plus one empty one."""
    workbook = openpyxl.Workbook()
    workbook.remove(workbook.active)
    for name in (FRONT, FACTORS, NOTES):
        if any(sheet == name for sheet, _, _ in written):
            workbook.create_sheet(name)
    workbook.create_sheet("Empty")
    if NOTES in workbook.sheetnames:
        workbook[NOTES].sheet_state = "hidden"
    for (sheet, row, column), value in written.items():
        workbook[sheet][f"{column}{row}"] = value
    workbook.save(path)
    return path


def rewrite(path: Path, part: str, change) -> Path:
    """Replace one part of the zip with `change(bytes)`, in place."""
    with zipfile.ZipFile(path) as source:
        parts = {name: source.read(name) for name in source.namelist()}
    parts[part] = change(parts[part])
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as target:
        for name, data in parts.items():
            target.writestr(name, data)
    return path


def substitute(path: Path, part: str, pattern: str, replacement: str) -> Path:
    """One regex replacement in one part, failing if it did not happen."""
    return substitute_match(path, part, pattern, lambda _: replacement)


def substitute_match(path: Path, part: str, pattern: str, change_match) -> Path:
    """As `substitute`, with the replacement worked out from the match."""
    def change(data: bytes) -> bytes:
        text, count = re.subn(pattern, change_match, data.decode("utf-8"), flags=re.S)
        assert count == 1, f"{pattern!r} matched {count} times in {part}"
        return text.encode("utf-8")

    return rewrite(path, part, change)


def set_cell(path: Path, part: str, ref: str, xml: str) -> Path:
    """Replace the `<c>` element at `ref`, which must already exist."""
    return substitute(path, part, rf'<c r="{ref}"[^>]*?(?:/>|>.*?</c>)', xml)
