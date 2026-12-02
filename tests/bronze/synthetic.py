"""Synthetic DESNZ-shaped workbooks, generated at test time and never committed.

The shapes copy what PLAN.md records about the real files: a `Front page` with `Year:` and
`Version:` labels and a date cell, a `Factors by Category` sheet with its header at row 6, IDs that
`float()` would happily parse, blank value cells, a real 0, and an `END` row. A third, hidden sheet
and a sparse far-away cell make "every worksheet" and "absolute coordinates" mean something.

`WRITTEN` is the ground truth for the coordinate tests: what the builder put where, independent of
both the melt and the oracle.
"""

from __future__ import annotations

import datetime as dt
import re
import zipfile
from pathlib import Path

import openpyxl
from openpyxl.styles import Font

HEADER = ["ID", "Scope", "Level 1", "Level 2", "Level 3", "Level 4", "Column Text", "UOM",
          "GHG/Unit", "GHG Conversion Factor 2025"]

WRITTEN = {
    ("Front page", 1, "A"): "UK Government GHG Conversion Factors for Company Reporting",
    ("Front page", 4, "C"): "June 2027",                  # text under a date number format
    ("Front page", 5, "C"): "Year:",
    ("Front page", 5, "D"): 2025,
    ("Front page", 6, "C"): "Version:",
    ("Front page", 6, "D"): 1,
    ("Front page", 17, "B"): dt.datetime(2025, 6, 10),
    ("Front page", 21, "A"): "Year: ",                    # stripped only when labels are found
    ("Front page", 21, "B"): 2025,
    ("Front page", 22, "A"): "Version:",
    ("Front page", 22, "B"): 1,
    ("Front page", 2, "E"): "  padded description  ",
    ("Front page", 3, "E"): "line one\nline two",
    ("Front page", 4, "E"): 'He said "hi", then left',
    ("Front page", 5, "E"): "kg CO₂e",
    ("Front page", 2, "F"): 0,                            # a real zero
    ("Front page", 3, "F"): "0",                          # the text "0"
    ("Front page", 4, "F"): -0.5,
    ("Front page", 5, "F"): 1e-12,
    ("Front page", 6, "F"): 3033.38067,
    ("Front page", 7, "F"): 12345678901234,
    ("Front page", 2, "G"): True,
    ("Front page", 3, "G"): "#N/A",                       # an error cell
    ("Front page", 27, "AU"): "last corner",
    ("Notes", 1, "A"): "notes",
    ("Notes", 300, "C"): "near",                          # C before AB, though "AB" < "C"
    ("Notes", 300, "AB"): "far away",
}

STYLED_BLANK = ("Front page", 8, "H")                     # formatted, never given a value

FACTORS = [
    # ID, Scope, L1, L2, L3, L4, Column Text, UOM, GHG/Unit, value
    ["1_100_1000_15_1", "Scope 1", "Fuels", "Gaseous fuels", "Butane", None, "Energy",
     "tonnes", "kg CO2e", 3033.38067],
    ["1_100_1000_15_2", "Scope 1", "Fuels", "Gaseous fuels", "Butane", None, "Energy",
     "litres", "kg CO2e", 0],
    ["1_100_1000_15_3", "Scope 1", "Fuels", "Gaseous fuels", "Butane", None, None,
     "kWh (Net CV)", "kg CO2e", None],
    ["1_100_1000_15_4", "Scope 1", "Fuels", "Gaseous fuels", " Propane", "x", "Energy",
     "kWh (Gross CV)", "kg CO2e", 0.13096],
]
FACTORS_FIRST_ROW = 7                                      # header at row 6
END_ROW = FACTORS_FIRST_ROW + len(FACTORS)


def build(path: Path, overrides: dict | None = None) -> Path:
    """Write the synthetic workbook. `overrides` replaces or adds Front page / Notes cells."""
    written = {**WRITTEN, **(overrides or {})}
    wb = openpyxl.Workbook()
    front = wb.active
    front.title = "Front page"
    factors = wb.create_sheet("Factors by Category")
    notes = wb.create_sheet("Notes")
    notes.sheet_state = "hidden"
    wb.create_sheet("Empty")
    sheets = {"Front page": front, "Notes": notes}

    for (sheet, row, column), value in written.items():
        sheets[sheet][f"{column}{row}"] = value
    front["C4"].number_format = "mmmm yyyy"
    front["B17"].number_format = "dd/mm/yyyy"
    front["H8"].font = Font(bold=True)

    factors["A1"] = "Factors by Category"
    for i, name in enumerate(HEADER, start=1):
        factors.cell(6, i, name)
    for offset, values in enumerate(FACTORS):
        for i, value in enumerate(values, start=1):
            if value is not None:
                factors.cell(FACTORS_FIRST_ROW + offset, i, value)
    factors.cell(END_ROW, 2, "END")

    wb.save(path)
    return path


def with_dimension(source: Path, target: Path, sheet_xml: str, ref: str) -> Path:
    """A copy whose `<dimension>` tag claims a smaller sheet than it holds."""
    with zipfile.ZipFile(source) as zin:
        parts = {name: zin.read(name) for name in zin.namelist()}
    parts[sheet_xml], replaced = re.subn(
        rb'<dimension ref="[^"]*"', f'<dimension ref="{ref}"'.encode(), parts[sheet_xml]
    )
    assert replaced == 1, f"{sheet_xml} has no dimension tag to rewrite"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zout:
        for name, data in parts.items():
            zout.writestr(name, data)
    return target
