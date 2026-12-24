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
from xml.etree import ElementTree

import openpyxl
from openpyxl.utils.escape import unescape
from openpyxl.xml.constants import SHARED_STRINGS

MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"     # the sheet XML's tags
FACTORS_SHEET = "Factors by Category"
FRONT_SHEET = "Front page"
VALUE_HEADER_PREFIX = "GHG Conversion Factor"
DESCRIPTION_COLUMNS = ("Scope", "Level 1", "Level 2", "Level 3", "Level 4", "Column Text")
NUMBER, BLANK = "number", "blank"          # D2


class BadRow(Exception):
    """A row with no ID, or a value cell that is neither a number nor blank."""


class StaleRelease(Exception):
    """A release at or below the newest one already processed."""


class LabelError(Exception):
    """The workbook's own labels are missing, doubled or disagreeing: `Version:`, `Year:`, a
    sheet's name, a cell's position or its text."""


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
        self._sheets = self._stored()
        self._factors = self._sheets[FACTORS_SHEET]
        self.header_row, self.last_row = self._row_range()
        self._header = {c: v for (r, c), v in self._factors.items() if r == self.header_row}
        self.columns = {v: c for c, v in self._header.items() if isinstance(v, str)}
        self.value_column = next(
            col for name, col in self.columns.items() if name.startswith(VALUE_HEADER_PREFIX)
        )
        self.header_year = int(
            next(n for n in self.columns if n.startswith(VALUE_HEADER_PREFIX)).split()[-1]
        )

    def _stored(self) -> dict:
        """{sheet: {(row, column number): value}} for the non-empty cells, as the file holds them.

        Read-only, because the ordinary load drops a value hidden by a merged range and fills a
        blank linked cell with the link's address.
        """
        sheets: dict[str, dict] = {}
        book = openpyxl.load_workbook(self.path, data_only=True, read_only=True)
        self._assert_all_sheets(book)
        self._assert_codes_kept(book)
        for sheet in book.worksheets:
            if sheet.title in sheets:
                raise LabelError(f"{self.path.name}: two sheets are named {sheet.title!r}")
            self._assert_in_order(book, sheet)
            sheet.reset_dimensions()
            sheets[sheet.title] = {(cell.row, cell.column): self._plain(cell.value)
                                   for row in sheet.iter_rows() for cell in row
                                   if cell.value is not None}
        book.close()
        return sheets

    @staticmethod
    def _plain(value):
        """The file writes some characters as codes, `_x000D_` for one; openpyxl leaves them."""
        if not isinstance(value, str) or unescape(value) == value:
            return value
        # a pair of codes can make one character, and half a pair makes none
        return unescape(value).encode("utf-16", "surrogatepass").decode("utf-16")

    @classmethod
    def _assert_codes_kept(cls, book) -> None:
        """openpyxl silently cuts `x005F_` from shared text, where it marks what is not a code."""
        types = ElementTree.fromstring(book._archive.read("[Content_Types].xml"))
        parts = [entry.get("PartName").lstrip("/") for entry in types if entry.get("PartName")
                 and entry.get("ContentType") == SHARED_STRINGS]
        for part in parts[:1]:                    # openpyxl reads the first and no other
            for text in cls._whole_texts(ElementTree.fromstring(book._archive.read(part)), "si"):
                if "x005F_" in text:
                    raise LabelError("openpyxl drops the x005F_ in this file's shared text")

    @classmethod
    def _whole_texts(cls, root, tag: str) -> list[str]:
        """Each text as openpyxl joins its runs. A code that only the joining makes is refused."""
        texts = []
        for item in root.iter(MAIN + tag):
            holders = [item, *item.findall("{*}r")]        # openpyxl takes any namespace
            pieces = [t.text or "" for holder in holders for t in holder.findall("{*}t")]
            texts.append("".join(pieces))
            if cls._plain(texts[-1]) != "".join(cls._plain(piece) for piece in pieces):
                raise LabelError(f"{texts[-1]!r} is stored in pieces that only make a code when "
                                 "joined")
        return texts

    @staticmethod
    def _assert_all_sheets(book) -> None:
        """openpyxl silently leaves out a sheet whose file it cannot find."""
        types = ElementTree.fromstring(book._archive.read("[Content_Types].xml"))
        [part] = [entry.get("PartName", "").lstrip("/") for entry in types
                  if entry.get("ContentType", "").endswith("main+xml")]
        listed = len(list(ElementTree.fromstring(book._archive.read(part)).iter(f"{MAIN}sheet")))
        if listed != len(book.sheetnames):
            raise LabelError(f"the file lists {listed} sheets and openpyxl loads "
                             f"{len(book.sheetnames)}")

    @classmethod
    def _assert_in_order(cls, book, sheet) -> None:
        """openpyxl silently drops a cell listed out of order, and keeps one of two at one place.

        It also reads a formula with no saved value as a blank.
        """
        with book._archive.open(sheet._worksheet_path) as part:
            root = ElementTree.parse(part).getroot()
        if root.tag != f"{MAIN}worksheet":
            raise LabelError(f"{sheet.title} is not in the format openpyxl reads: {root.tag}")
        cls._whole_texts(root, "is")
        unsaved = []
        reached = 0                               # the last row so far, empty or not
        for line in root.iter(f"{MAIN}row"):
            number = int(float(line.get("r") or reached + 1))
            if number <= reached:
                raise LabelError(f"{sheet.title} row {number} is stored out of order or twice")
            reached, column = number, 0
            for cell in line:
                ref = cell.get("r") or f"{openpyxl.utils.get_column_letter(column + 1)}{number}"
                letters, digits = openpyxl.utils.cell.coordinate_from_string(ref)
                before, column = column, openpyxl.utils.column_index_from_string(letters)
                if digits != number or column <= before:
                    raise LabelError(f"{sheet.title}!{ref} is stored out of order or twice")
                if cell.find(f"{MAIN}f") is not None and not cell.findtext(f"{MAIN}v"):
                    unsaved.append(ref)
        if unsaved:
            raise LabelError(f"{sheet.title}!{unsaved[0]}: the formula has no saved value")

    def _row_range(self) -> tuple[int, int]:
        """Header is the row whose first column reads `ID`; the last row is the last with an ID."""
        ids = {r: v for (r, c), v in self._factors.items() if c == 1}
        header = next((r for r in range(1, 40) if str(ids.get(r)).strip() == "ID"), None)
        if header is None:
            raise LabelError(f"{self.path.name}: no `ID` header in the first 40 rows")
        return header, max(ids)

    def _labelled(self, label: str):
        """The cells to the right of a stripped `label`. Exactly two, and they must agree."""
        front = self._sheets[FRONT_SHEET]
        found = [front.get((r, c + 1)) for (r, c), v in front.items()
                 if isinstance(v, str) and v.strip() == label]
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
        return {(title, r, openpyxl.utils.get_column_letter(c)): value
                for title, sheet in self._sheets.items() for (r, c), value in sheet.items()}

    @property
    def value_column_letter(self) -> str:
        return openpyxl.utils.get_column_letter(self.value_column)

    def factors(self) -> dict:
        """Every factor row, keyed by the publisher's own ID. Only a row that is blank, or holds
        nothing but the word END, may go without one."""
        cells, cols = self._factors, self.columns
        filled: dict[int, list] = {}
        for (r, c), value in cells.items():
            if r > self.header_row and c in self._header:
                filled.setdefault(r, []).append(value)
        out = {}
        for r, values in sorted(filled.items()):
            if values == ["END"]:
                continue
            key = cells.get((r, cols["ID"]))
            if key is None:
                raise BadRow(f"row {r} has no ID but holds {values}")
            state, number = value_state(cells.get((r, self.value_column)))
            out[str(key)] = Factor(
                row=r,
                value=number,
                cell_state=state,
                uom=cells.get((r, cols["UOM"])),
                ghg_unit=cells.get((r, cols["GHG/Unit"])),
                descriptions=tuple(cells.get((r, cols[c])) for c in DESCRIPTION_COLUMNS),
            )
        return out
