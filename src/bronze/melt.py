"""Bronze: every non-empty cell of a workbook, as one row each, with where it came from.

This is pipeline code. It imports nothing from `src.checks`, and the checks import nothing from it:
`scripts/verify.py bronze-counts` and the tests compare what this writes against the oracle, which
reads the same workbook its own way. A melt that shared the oracle's code could not be caught by it.

A bronze row is (source_file, source_sha256, sheet, cell_row, cell_column, value_type, value):

- `source_sha256` is the hash of the exact bytes parsed, computed here, never copied from a manifest.
- `cell_row` is the 1-based worksheet row and `cell_column` the Excel letter (`A`, `J`, `AU`):
  absolute coordinates, never offsets into a data range.
- `value_type` comes from the cell, never from parsing its text (PLAN.md Constraints):
  `number` (int or float), `datetime`, `text`, `boolean`, `error` (`#N/A` and friends).
- `value` is text: a number as Python's shortest round-trip repr, so it reads back as the same
  float64; a datetime as `isoformat()`; text exactly as stored, never stripped.

A cell is omitted only when openpyxl reads no value at all. A real 0 is a `number` row; the text
`"0"` is a `text` row. Anything that cannot be represented faithfully raises `MeltError` naming the
cell: a formula with no cached value, a time-only or duration cell. Nothing is skipped.
"""

from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
from dataclasses import astuple, dataclass
from pathlib import Path

import openpyxl
from openpyxl.utils import column_index_from_string

COLUMNS = (
    "source_file", "source_sha256", "sheet", "cell_row", "cell_column", "value_type", "value",
)
NUMBER, DATETIME, TEXT, BOOLEAN, ERROR = "number", "datetime", "text", "boolean", "error"
VALUE_TYPES = (NUMBER, DATETIME, TEXT, BOOLEAN, ERROR)


class MeltError(Exception):
    """A workbook, or a cell in it, that cannot be turned into bronze rows faithfully."""


@dataclass(frozen=True)
class CellRow:
    source_file: str
    source_sha256: str
    sheet: str
    cell_row: int
    cell_column: str
    value_type: str
    value: str

    @property
    def key(self) -> tuple:
        return (self.source_sha256, self.sheet, self.cell_row, self.cell_column)


def encode(value, data_type: str, where: str) -> tuple[str, str]:
    """(value_type, text) for one non-empty cell. `where` names the cell in any error."""
    if isinstance(value, bool):                       # before int: True is an int in Python
        return BOOLEAN, "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)):
        if isinstance(value, float) and value != value:
            raise MeltError(f"{where}: NaN is not a value a workbook cell can hold")
        return NUMBER, str(value) if isinstance(value, int) else repr(value)
    if isinstance(value, _dt.datetime):
        return DATETIME, value.isoformat()
    if isinstance(value, str):
        if "\x00" in value:                           # the pipeline's CSV null marker (D4)
            raise MeltError(f"{where}: text holds U+0000, which bronze reserves for null")
        return (ERROR if data_type == "e" else TEXT), value
    if isinstance(value, (_dt.date, _dt.time, _dt.timedelta)):
        raise MeltError(
            f"{where}: {type(value).__name__} {value!r} has no bronze form; PLAN.md defines "
            f"datetimes only, so this needs a decision before it can be loaded"
        )
    raise MeltError(f"{where}: unsupported cell value {type(value).__name__} {value!r}")


def _open(data: bytes, *, data_only: bool):
    return openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=data_only)


def _cells(workbook):
    """Yield (sheet title, cell) for every cell holding a value, in every worksheet.

    Read-only mode trusts the sheet's stored `<dimension>`; when that tag is wrong it silently
    stops early. `reset_dimensions()` makes it read the sheet to its real end instead.
    """
    for sheet in workbook.worksheets:
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            for cell in row:
                if cell.value is not None:
                    yield sheet.title, cell


def melt_bytes(data: bytes, source_file: str) -> list[CellRow]:
    """Every non-empty cell of the workbook in `data`, ordered by sheet, row, then column."""
    sha256 = hashlib.sha256(data).hexdigest()

    formulas = _open(data, data_only=False)
    try:
        formula_cells = {
            (title, cell.row, cell.column_letter)
            for title, cell in _cells(formulas)
            if cell.data_type == "f"
        }
        sheet_order = {title: i for i, title in enumerate(formulas.sheetnames)}
    finally:
        formulas.close()

    values = _open(data, data_only=True)
    rows: list[CellRow] = []
    try:
        for title, cell in _cells(values):
            where = f"{source_file} {title}!{cell.column_letter}{cell.row}"
            value_type, text = encode(cell.value, cell.data_type, where)
            rows.append(CellRow(source_file, sha256, title, cell.row, cell.column_letter,
                                value_type, text))
    finally:
        values.close()

    found = {(r.sheet, r.cell_row, r.cell_column) for r in rows}
    uncached = sorted(formula_cells - found, key=repr)
    if uncached:
        sheet, row, column = uncached[0]
        raise MeltError(
            f"{source_file}: {len(uncached)} formula cell(s) have no cached value, first "
            f"{sheet}!{column}{row}; a blank here would be a guess, not the publisher's number"
        )

    rows.sort(key=lambda r: (sheet_order[r.sheet], r.cell_row,
                             column_index_from_string(r.cell_column)))
    keys = [r.key for r in rows]
    if len(set(keys)) != len(keys):
        raise MeltError(f"{source_file}: the same cell was read twice")
    return rows


def melt_file(path: Path, expected_sha256: str | None = None) -> list[CellRow]:
    """Melt one workbook on disk. A missing file or a hash other than `expected_sha256` fails."""
    path = Path(path)
    if not path.is_file():
        raise MeltError(f"{path} does not exist")
    data = path.read_bytes()
    actual = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and actual != expected_sha256:
        raise MeltError(
            f"{path.name}: sha256 {actual[:12]}… does not match the expected {expected_sha256[:12]}…"
        )
    return melt_bytes(data, path.name)


def to_csv_bytes(rows: list[CellRow]) -> bytes:
    """The cells CSV: UTF-8, a header, every field quoted, `\\n` line ends. Same rows, same bytes.

    Every field is quoted so leading and trailing whitespace, empty text and embedded newlines
    survive any reader that honours RFC 4180 quoting with `"` as its escape character.
    """
    if not rows:
        raise MeltError("no cells to write: an empty workbook is not a bronze source")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow(astuple(row))
    return buffer.getvalue().encode("utf-8")
