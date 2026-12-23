"""The oracle: what the spreadsheets actually say, read independently of any pipeline.

Nothing here imports pipeline code, and nothing here is shared with it. A check that asks the
pipeline what the data is cannot catch the pipeline being wrong.

Every rule the plan pinned lives here: the type comes from the cell (never from parsing its text),
a blank is null, the row range is derived rather than hardcoded, and the release integer is read
beside the workbook's own `Version:` and `Year:` labels.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

import openpyxl

FACTORS_SHEET = "Factors by Category"
FRONT_SHEET = "Front page"
VALUE_HEADER_PREFIX = "GHG Conversion Factor"
DESCRIPTION_COLUMNS = ("Scope", "Level 1", "Level 2", "Level 3", "Level 4", "Column Text")
NUMBER, BLANK = "number", "blank"          # D2


class BadRow(Exception):
    """A value cell that is neither a number nor blank."""


class StaleRelease(Exception):
    """A release at or below the newest one already processed."""


class LabelError(Exception):
    """The workbook's own `Version:` or `Year:` labels are missing, doubled or disagreeing."""


def value_state(value):
    """Return (state, number) for a value cell. The state comes from the cell's type."""
    if value is None:
        return BLANK, None
    if isinstance(value, bool):
        raise BadRow(f"value cell holds a boolean ({value!r}), which is not a number")
    if isinstance(value, (int, float)):
        return NUMBER, float(value)
    raise BadRow(f"value cell holds text ({value!r}); it is a bad row, not a zero and not a blank")


def release_integer(year, version) -> int:
    """year × 1000 + version × 10, so releases sort. 2025 v1 -> 2025010, 2026 v1.2 -> 2026012."""
    v = Decimal(str(version))
    exponent = v.as_tuple().exponent
    if not isinstance(exponent, int):         # Decimal gives a letter for NaN and infinity
        raise ValueError(f"version {version!r} is not a finite number")
    if -exponent > 1:
        raise ValueError(f"version {version!r} has more than one decimal place")
    if v >= 100:
        raise ValueError(f"version {version!r} is 100 or more")
    if v < 0:
        raise ValueError(f"version {version!r} is negative")
    return int(year) * 1000 + int((v * 10).to_integral_value())


def assert_newer_release(latest: int, incoming: int) -> int:
    """Fail, never skip, when a file is not newer than what has been processed."""
    if latest is not None and incoming <= latest:
        raise StaleRelease(
            f"release {incoming} is not newer than the latest processed release {latest}"
        )
    return incoming


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class ManifestRow:
    path: str
    publisher: str
    release: int
    url: str
    licence: str
    retrieved: str
    sha256: str
    bytes: int

    @property
    def name(self) -> str:
        return Path(self.path).name


def load_manifest(root: Path, manifest_path: str = "data/manifest.csv") -> list[ManifestRow]:
    with open(root / manifest_path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        raise ValueError(f"{manifest_path} has no rows")
    return [
        ManifestRow(
            path=r["path"], publisher=r["publisher"], release=int(r["release"]), url=r["url"],
            licence=r["licence"], retrieved=r["retrieved"], sha256=r["sha256"], bytes=int(r["bytes"]),
        )
        for r in rows
    ]


@dataclass(frozen=True)
class Factor:
    row: int
    value: float | None
    cell_state: str
    uom: str
    ghg_unit: str
    descriptions: tuple


class Workbook:
    """One DESNZ flat file, read the way the plan says to read it."""

    def __init__(self, path: Path, expected_sha256: str | None = None):
        self.path = Path(path)
        self.sha256 = sha256_of(self.path)
        if expected_sha256 and self.sha256 != expected_sha256:
            raise ValueError(
                f"{self.path.name}: sha256 {self.sha256[:12]}… does not match the manifest's "
                f"{expected_sha256[:12]}…"
            )
        self._wb = openpyxl.load_workbook(self.path, data_only=True, read_only=False)
        self._factors_sheet = self._wb[FACTORS_SHEET]
        self.header_row, self.last_row = self._row_range()
        self.columns = {
            cell.value: cell.column
            for cell in self._factors_sheet[self.header_row]
            if isinstance(cell.value, str)
        }
        self.value_column = next(
            col for name, col in self.columns.items() if name.startswith(VALUE_HEADER_PREFIX)
        )
        self.header_year = int(
            next(n for n in self.columns if n.startswith(VALUE_HEADER_PREFIX)).split()[-1]
        )

    def _row_range(self) -> tuple[int, int]:
        """Header is the row whose first column reads `ID`; data ends at the last non-null ID."""
        ws = self._factors_sheet
        header = next(
            (r for r in range(1, 40) if str(ws.cell(r, 1).value).strip() == "ID"), None
        )
        if header is None:
            raise LabelError(f"{self.path.name}: no `ID` header in the first 40 rows")
        last = header
        for r in range(header + 1, ws.max_row + 1):
            if ws.cell(r, 1).value is not None:
                last = r
        return header, last

    def _labelled(self, label: str):
        """The cells to the right of a stripped `label`. Exactly two, and they must agree."""
        found = []
        ws = self._wb[FRONT_SHEET]
        for row in ws.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.strip() == label:
                    found.append(ws.cell(cell.row, cell.column + 1).value)
        if len(found) != 2:
            raise LabelError(f"{self.path.name}: found {len(found)} `{label}` labels, expected 2")
        if found[0] != found[1]:
            raise LabelError(f"{self.path.name}: `{label}` copies disagree: {found[0]!r} vs {found[1]!r}")
        return found[0]

    def release(self) -> int:
        year, version = self._labelled("Year:"), self._labelled("Version:")
        if int(year) != self.header_year:
            raise LabelError(
                f"{self.path.name}: `Year:` says {year!r} but the value column header says "
                f"{self.header_year}"
            )
        return release_integer(year, version)

    def cells(self) -> dict:
        """Every non-empty cell, keyed (sheet, row, column letter). The value keeps its type."""
        out = {}
        for sheet in self._wb.worksheets:
            for row in sheet.iter_rows():
                for cell in row:
                    if cell.value is not None:
                        out[(sheet.title, cell.row, cell.column_letter)] = cell.value
        return out

    @property
    def value_column_letter(self) -> str:
        return openpyxl.utils.get_column_letter(self.value_column)

    def factors(self) -> dict:
        """Every factor row, keyed by the publisher's own ID."""
        ws, cols = self._factors_sheet, self.columns
        out = {}
        for r in range(self.header_row + 1, self.last_row + 1):
            key = ws.cell(r, cols["ID"]).value
            if key is None:
                continue
            state, number = value_state(ws.cell(r, self.value_column).value)
            out[str(key)] = Factor(
                row=r,
                value=number,
                cell_state=state,
                uom=ws.cell(r, cols["UOM"]).value,
                ghg_unit=ws.cell(r, cols["GHG/Unit"]).value,
                descriptions=tuple(ws.cell(r, cols[c]).value for c in DESCRIPTION_COLUMNS),
            )
        return out
