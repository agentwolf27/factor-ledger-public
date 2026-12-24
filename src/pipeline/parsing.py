"""What the pipeline does to a workbook, as plain Python with no Spark in it.

`melt` turns xlsx bytes into bronze's cells. `parse_release` turns one file's cells into factor
rows. `RULES` decides which rows reach silver and which are quarantined. The Spark code in
`ledger.py` only moves rows between these, so all three can be tested without a workspace.

Nothing here imports `src.checks`, and `src.checks` imports nothing from here: the checker has to
be able to disagree with the pipeline.
"""

from __future__ import annotations

import datetime as dt
import io
import itertools
import json
import re
import zipfile
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree

FACTORS_SHEET = "Factors by Category"
FRONT_SHEET = "Front page"
VALUE_HEADER_PREFIX = "GHG Conversion Factor "
PUBLISHER = "DESNZ"
FORMULA_TAG = re.compile(rb"<(?:[^\s<>/:]+:)?f[\s/>]")   # `<f>` in a part's XML, prefixed or not
ESCAPED = re.compile("_x([0-9A-Fa-f]{4})_")       # how the file stores a carriage return, say
NUMBER, BLANK = "number", "blank"                 # the two cell states, D2
END = "END"                                       # alone in its row, it closes the table

# source header -> silver column, stored as exact text and never stripped
TEXT_COLUMNS = {
    "Scope": "scope",
    "Level 1": "level_1",
    "Level 2": "level_2",
    "Level 3": "level_3",
    "Level 4": "level_4",
    "Column Text": "column_text",
    "UOM": "uom",
    "GHG/Unit": "ghg_unit",
}

# rule name -> SQL condition a good row meets. Null-safe: a condition that came out null would be
# neither kept nor quarantined, and the row would vanish.
RULES = {
    "id_present": "id IS NOT NULL",
    "value_is_number_or_blank": "coalesce(cell_state, '') IN ('number', 'blank')",
    "uom_present": "uom IS NOT NULL",
    "ghg_unit_present": "ghg_unit IS NOT NULL",
}


class SourceError(Exception):
    """The workbook is not shaped the way a DESNZ flat file is. The update must fail."""


# ---------------------------------------------------------------- bronze
def encode(value) -> tuple[str, str]:
    """(type, text) for a cell. The type comes from the cell; `repr` round-trips a float64."""
    if isinstance(value, bool):                   # before int: True is an int in Python
        return "boolean", str(value)
    if isinstance(value, (int, float)):
        return "number", repr(value)
    if isinstance(value, dt.datetime):
        return "datetime", value.isoformat()
    if isinstance(value, str):
        return "text", value
    raise SourceError(f"a cell holds a {type(value).__name__}, which bronze has no type for")


def _decode(text: str) -> str:
    """Turn each `_x000D_` back into the character it stands for. Half a surrogate pair fails."""
    if not ESCAPED.search(text):
        return text
    text = ESCAPED.sub(lambda code: chr(int(code[1], 16)), text)
    return text.encode("utf-16", "surrogatepass").decode("utf-16")


def _read_cell(cell) -> tuple[str, str]:
    value_type, value = encode(cell.value)
    return value_type, _decode(value) if value_type == "text" else value


def melt(content: bytes) -> list[dict]:
    """Every non-empty cell of every sheet, with its position."""
    import openpyxl                               # on a worker, from the pipeline's environment

    content = bytes(content)
    workbook = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
    if not workbook.worksheets:                   # as with a file saved as Strict Open XML
        raise SourceError("openpyxl finds no sheets in the file")
    stored = _stored_cells(content)
    _refuse_uncached_formulas(content, [s.title for s in workbook.worksheets], stored)
    out = []
    # paired by position: openpyxl renames a sheet whose name repeats, but not in read-only mode
    for sheet, kept in zip(workbook.worksheets, stored, strict=True):
        # the cells it holds: iter_rows would make every one between them, gigabytes for a far one
        read = {(cell.row, cell.column): _read_cell(cell)
                for cell in sheet._cells.values() if cell.value is not None}
        _refuse_changed_cells(sheet.title, kept, read)
        out += [{"sheet": sheet.title, "row": row, "column": _letters(column),
                 "value_type": value_type, "value": value}
                for (row, column), (value_type, value) in read.items()]
    return out


def _stored_cells(content: bytes) -> list[dict]:
    """Each sheet's non-empty cells as the file holds them, which only read-only mode gives."""
    from openpyxl.reader.excel import ExcelReader
    from openpyxl.xml.constants import SHARED_STRINGS, SHEET_MAIN_NS

    reader = ExcelReader(io.BytesIO(content), data_only=True, read_only=True)
    reader.read()                                 # what load_workbook does, keeping the list
    listed, loaded = len(reader.parser.sheets), len(reader.wb.sheetnames)
    if listed != loaded:                          # it skips a sheet whose file it cannot find
        raise SourceError(f"the file lists {listed} sheets and openpyxl loads {loaded}")
    table = reader.package.find(SHARED_STRINGS)
    if table is not None:
        shared = ElementTree.fromstring(reader.archive.read(table.PartName[1:]))
        for entry in shared.iter(f"{{{SHEET_MAIN_NS}}}si"):
            # it drops this from shared text, where it marks a `_x000D_` that is not a code
            if "x005F_" in _refuse_split_codes(entry, "the shared text"):
                raise SourceError("the shared text holds x005F_, which openpyxl drops, so plain "
                                  "text could be read as a code")
    out = []
    for sheet in reader.wb.worksheets:
        _refuse_disorder(sheet)
        sheet.reset_dimensions()                  # the file's own dimension tag can be wrong
        out.append({(cell.row, cell.column): _read_cell(cell)
                    for row in sheet.iter_rows() for cell in row if cell.value is not None})
    return out


def _refuse_split_codes(entry, place: str) -> str:
    """The entry's text as openpyxl joins it. Fail if only the joining of its runs makes a code."""
    # `{*}` as openpyxl reads these in any namespace
    runs = [t.text or "" for path in ("{*}t", "{*}r/{*}t") for t in entry.iterfind(path)]
    joined = "".join(runs)
    if _decode(joined) != "".join(map(_decode, runs)):
        raise SourceError(f"{place} holds {joined!r} in pieces that only make a code when joined")
    return joined


def _refuse_disorder(sheet) -> None:
    """Fail unless the file lists the sheet's rows, and each row's cells, once and in order.

    openpyxl drops or overwrites a cell that is not, in either mode, without saying so. A row or
    cell may leave out its position, and is then the next one along, so an empty row counts too.
    """
    from openpyxl.utils.cell import coordinate_to_tuple
    from openpyxl.xml.constants import SHEET_MAIN_NS

    def refuse(place):
        raise SourceError(f"{sheet.title}{place} is stored out of order or twice, so openpyxl "
                          "could lose a cell")

    last_row = 0
    with sheet.parent._archive.open(sheet._worksheet_path) as part:
        for _, element in ElementTree.iterparse(part):
            if element.tag != f"{{{SHEET_MAIN_NS}}}row":
                continue
            row, last_column = int(float(element.get("r", last_row + 1))), 0
            if row <= last_row:
                refuse(f" row {row}")
            for cell in element:
                ref = cell.get("r")
                spot = coordinate_to_tuple(ref) if ref else (row, last_column + 1)
                if spot[0] != row or spot[1] <= last_column:
                    refuse(f"!{_letters(spot[1])}{spot[0]}")
                last_column = spot[1]
                for entry in cell.iterfind(f"{{{SHEET_MAIN_NS}}}is"):
                    _refuse_split_codes(entry, f"{sheet.title}!{_letters(spot[1])}{spot[0]}")
            last_row = row
            element.clear()
    if element.tag != f"{{{SHEET_MAIN_NS}}}worksheet":       # the root, which ends last
        raise SourceError(f"{sheet.title} is not in the format openpyxl reads: {element.tag}")


def _refuse_changed_cells(title: str, kept: dict, read: dict) -> None:
    """Fail where openpyxl's ordinary load and its read-only one disagree about a cell.

    The ordinary load drops a value hidden by a merged range, which would read as blank, and
    fills a blank linked cell with the link's address.
    """
    if kept != read:
        row, column = min(spot for spot in kept.keys() | read.keys()
                          if kept.get(spot) != read.get(spot))
        raise SourceError(f"{title}!{_letters(column)}{row}: openpyxl gives "
                          f"{kept.get((row, column))} read-only and {read.get((row, column))} "
                          "otherwise. A merged range hides the value, or a link stands in "
                          "for a blank")


def _refuse_uncached_formulas(content: bytes, titles: list[str], stored: list[dict]) -> None:
    """Fail on a formula with no saved result: it would read as blank, or as its cell's link.

    Finding them takes another load, so it happens only when some part of the zip holds a formula
    tag. The DESNZ files hold none. It is read-only, as the ordinary load misses a formula under a
    merged range. Every part is read for the tag, so a damaged one is refused even if openpyxl
    never opens it.
    A placeholder 0 that another tool saved as the result cannot be told from a real 0.
    """
    import openpyxl
    from openpyxl.worksheet.cell_range import CellRange

    with zipfile.ZipFile(io.BytesIO(content)) as parts:     # dropping NULs reads UTF-16 too
        tagged = [bool(FORMULA_TAG.search(parts.read(n).replace(b"\0", b"")))
                  for n in parts.namelist()]
    if not any(tagged):
        return
    written = openpyxl.load_workbook(io.BytesIO(content), read_only=True).worksheets
    for title, sheet, saved in zip(titles, written, stored, strict=True):
        sheet.reset_dimensions()                  # the file's own dimension tag can be wrong
        formulas = [c for row in sheet.iter_rows() for c in row if c.data_type == "f"]
        for cell in formulas:
            # an array formula or data table fills a range, but only its first cell holds it
            ref = getattr(cell.value, "ref", None) or cell.coordinate
            try:
                filled = itertools.chain([(cell.row, cell.column)], CellRange(ref).cells)
                empty = next((spot for spot in filled if spot not in saved), None)
            except (TypeError, ValueError) as error:
                raise SourceError(f"{title}!{cell.coordinate}: the formula's range "
                                  f"{ref!r} cannot be read") from error
            if empty:
                raise SourceError(f"{title}!{_letters(empty[1])}{empty[0]}: the "
                                  "formula has no saved value or an empty one, so the cell "
                                  "would read as blank or as its link")


# ---------------------------------------------------------------- silver
def column_number(letters: str) -> int:
    number = 0
    for letter in letters:
        number = number * 26 + ord(letter) - ord("A") + 1
    return number


def release_number(year: int, version: str) -> int:
    """year × 1000 + version × 10: 2025 v1 -> 2025010, 2026 v1.2 -> 2026012."""
    tenths = Decimal(version) * 10
    if tenths != tenths.to_integral_value() or not 0 <= tenths < 1000:
        raise SourceError(f"version {version} does not fit the release integer")
    return year * 1000 + int(tenths)


def _beside(cells: dict, label: str) -> str:
    """The number to the right of a stripped label: exactly two labels, both agreeing."""
    found = []
    for (row, column), (_, value) in cells.items():
        if value.strip() == label:
            found.append(cells.get((row, column + 1)))
    if len(found) != 2:
        raise SourceError(f"{len(found)} `{label}` labels, expected 2")
    if found[0] != found[1] or found[0] is None or found[0][0] != "number":
        raise SourceError(f"the `{label}` labels do not agree on one number: {found}")
    return found[0][1]


def parse_release(cells) -> list[dict]:
    """One file's bronze cells -> one row per factor, good or bad.

    A bad row keeps what its value cell said (`value_text`, `value_type`) and has no cell state,
    so a rule catches it. It is never turned into 0, and its null value never reaches silver.
    """
    sheets: dict[str, dict] = {}
    for c in cells:
        position = (c["row"], column_number(c["column"]))
        sheets.setdefault(c["sheet"], {})[position] = (c["value_type"], c["value"])
    if FACTORS_SHEET not in sheets or FRONT_SHEET not in sheets:
        raise SourceError(f"expected `{FRONT_SHEET}` and `{FACTORS_SHEET}`, found {sorted(sheets)}")
    front, factors = sheets[FRONT_SHEET], sheets[FACTORS_SHEET]

    headers = [row for (row, column), (_, v) in factors.items() if column == 1 and v == "ID"]
    if len(headers) != 1:
        raise SourceError(f"{len(headers)} `ID` headers in column A, expected 1")
    header_row = headers[0]
    names = {}
    for (row, column), (_, value) in factors.items():
        if row == header_row:
            if value in names:
                raise SourceError(f"two columns are headed {value!r}")
            names[value] = column
    value_headers = [n for n in names if n.startswith(VALUE_HEADER_PREFIX)]
    missing = [n for n in TEXT_COLUMNS if n not in names]
    if len(value_headers) != 1 or missing:
        raise SourceError(f"value headers {value_headers}, missing headers {missing}")
    value_column = names[value_headers[0]]

    year = _beside(front, "Year:")
    if value_headers[0][len(VALUE_HEADER_PREFIX):].strip() != year:
        raise SourceError(f"`Year:` says {year}, the value header says {value_headers[0]!r}")
    release = release_number(int(year), _beside(front, "Version:"))

    # any filled column counts, so a last row that lost its ID is quarantined and not dropped
    rows: dict[int, list] = {}
    for (row, column), (_, value) in factors.items():
        if row > header_row and column in names.values():
            rows.setdefault(row, []).append(value)
    ends = {row for row, values in rows.items() if values == [END]}
    table = sorted(rows.keys() - ends)
    if not any((row, 1) in factors for row in table):
        raise SourceError("no factor rows under the header")

    out = []
    for row in table:
        def text(column):
            cell = factors.get((row, column))
            return None if cell is None else cell[1]

        value_type, value_text = factors.get((row, value_column), (None, None))
        state = {None: BLANK, "number": NUMBER}.get(value_type)
        out.append({
            "publisher": PUBLISHER,
            "release": release,
            "id": text(1),
            "value": float(value_text) if state == NUMBER else None,
            "cell_state": state,
            "value_type": value_type,
            "value_text": value_text,
            "gas": None,                          # the DESNZ file names neither
            "gwp_basis": None,
            **{column: text(names[header]) for header, column in TEXT_COLUMNS.items()},
            "sheet": FACTORS_SHEET,
            "row": row,
            "value_column": _letters(value_column),
        })
    return out


def _letters(number: int) -> str:
    letters = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


# ---------------------------------------------------------------- the expectations fixture
FIXTURE = Path(__file__).parent / "fixtures" / "expectations.json"


def fixture_cells() -> list[dict]:
    """The committed fixture, as bronze-shaped cells. It is never written to the volume."""
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out = []

    def put(sheet, row, column, value):
        if value is not None:
            value_type, text = encode(value)
            out.append({"sheet": sheet, "row": row, "column": column,
                        "value_type": value_type, "value": text})

    for row in (1, 2):
        put(FRONT_SHEET, row, "A", "Version:")
        put(FRONT_SHEET, row, "B", fixture["version"])
        put(FRONT_SHEET, row, "C", "Year:")
        put(FRONT_SHEET, row, "D", fixture["year"])
    header = ["ID", *TEXT_COLUMNS, f"{VALUE_HEADER_PREFIX}{fixture['year']}"]
    for number, name in enumerate(header, start=1):
        put(FACTORS_SHEET, 1, _letters(number), name)
    for index, record in enumerate(fixture["rows"], start=2):
        for number, value in enumerate(record["cells"], start=1):
            put(FACTORS_SHEET, index, _letters(number), value)
    return out
