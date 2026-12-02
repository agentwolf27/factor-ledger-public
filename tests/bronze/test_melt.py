"""The melt, checked against the oracle and against what the workbook builder wrote.

Expected values never come from the melt: they come from `src.checks.oracle` (an independent
openpyxl read in full mode), from `tests.bronze.synthetic.WRITTEN` (what was put where), or from
hashlib run here. Comparisons go through the checker's own decoder and `compare_keyed`, the path
`verify.py bronze-counts` takes on the real table.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import shutil
from pathlib import Path

import openpyxl
import pytest

from scripts import verify
from src.bronze.melt import COLUMNS, MeltError, encode, melt_bytes, melt_file, to_csv_bytes
from src.checks.compare import Mismatch
from src.checks.oracle import Workbook
from tests.bronze import synthetic

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def workbook(tmp_path) -> Path:
    return synthetic.build(tmp_path / "synthetic-2025.xlsx")


def csv_rows(data: bytes) -> list[dict]:
    """Read the CSV back the way any RFC 4180 reader would. Everything arrives as text."""
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


def bronze_from_csv(data: bytes) -> dict:
    """The CSV as the checker would key a bronze table: (sha, sheet, row, column) -> (type, value)."""
    out = {}
    rows = csv_rows(data)
    for sha in {r["source_sha256"] for r in rows}:
        out.update(verify.bronze_rows_to_keyed(sha, [r for r in rows if r["source_sha256"] == sha]))
    return out


def oracle_cells(path: Path) -> dict:
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    return {(sha, *key): value for key, value in Workbook(path, sha).cells().items()}


def by_coordinate(rows) -> dict:
    return {(r.sheet, r.cell_row, r.cell_column): r for r in rows}


# ------------------------------------------------------------------ against the oracle
def test_every_cell_matches_the_oracle_through_the_csv(workbook):
    expected = oracle_cells(workbook)
    actual = bronze_from_csv(to_csv_bytes(melt_file(workbook)))
    assert len(expected) > 40                             # the comparison is not vacuous
    verify.compare_bronze(expected, actual)


def test_every_worksheet_is_melted_including_front_page_and_hidden(workbook):
    rows = melt_file(workbook)
    melted = {r.sheet for r in rows}
    oracle = {sheet for (_, sheet, _, _) in oracle_cells(workbook)}
    assert melted == oracle == {"Front page", "Factors by Category", "Notes"}
    assert "Empty" in openpyxl.load_workbook(workbook).sheetnames     # present, holds nothing


def test_a_wrong_dimension_tag_does_not_lose_cells(workbook, tmp_path):
    """Read-only openpyxl stops at the stored <dimension>; the melt must read to the real end."""
    lying = synthetic.with_dimension(workbook, tmp_path / "lying.xlsx",
                                     "xl/worksheets/sheet1.xml", "A1:B2")
    narrowed = openpyxl.load_workbook(lying, read_only=True)["Front page"]
    assert narrowed.max_row == 2                          # the lie is in place
    verify.compare_bronze(oracle_cells(lying),
                          bronze_from_csv(to_csv_bytes(melt_file(lying))))
    assert ("Front page", 27, "AU") in by_coordinate(melt_file(lying))


def test_the_oracle_comparison_catches_a_dropped_cell(workbook):
    """The control: the same comparison fails when the melt's output loses one cell."""
    actual = bronze_from_csv(to_csv_bytes(melt_file(workbook)))
    sha = hashlib.sha256(workbook.read_bytes()).hexdigest()
    del actual[(sha, "Notes", 300, "AB")]
    with pytest.raises(Mismatch) as caught:
        verify.compare_bronze(oracle_cells(workbook), actual)
    assert "'Notes', 300, 'AB'" in str(caught.value)


# ------------------------------------------------------------------ against what was written
def test_coordinates_are_absolute_sheet_row_and_letter(workbook):
    rows = by_coordinate(melt_file(workbook))
    for key in synthetic.WRITTEN:
        assert key in rows, f"{key} was written but not melted"
    assert rows[("Notes", 300, "AB")].value == "far away"
    assert rows[("Front page", 27, "AU")].value == "last corner"
    first_id = rows[("Factors by Category", synthetic.FACTORS_FIRST_ROW, "A")]
    assert first_id.value == "1_100_1000_15_1"
    assert rows[("Factors by Category", 6, "J")].value == "GHG Conversion Factor 2025"


def test_blank_is_omitted_and_zero_is_kept(workbook):
    rows = by_coordinate(melt_file(workbook))
    assert synthetic.STYLED_BLANK not in rows             # formatted, but blank
    blank_value = ("Factors by Category", synthetic.FACTORS_FIRST_ROW + 2, "J")
    assert blank_value not in rows                        # the blank factor value
    assert ("Factors by Category", synthetic.FACTORS_FIRST_ROW, "F") not in rows   # blank Level 4

    zero = rows[("Front page", 2, "F")]
    assert (zero.value_type, zero.value) == ("number", "0")
    zero_factor = rows[("Factors by Category", synthetic.FACTORS_FIRST_ROW + 1, "J")]
    assert (zero_factor.value_type, zero_factor.value) == ("number", "0")
    text_zero = rows[("Front page", 3, "F")]
    assert (text_zero.value_type, text_zero.value) == ("text", "0")

    written = {k for k, v in synthetic.WRITTEN.items()}
    assert written <= set(rows)


def test_types_come_from_the_cell_not_its_text(workbook):
    rows = by_coordinate(melt_file(workbook))

    def typed(sheet, row, column):
        cell = rows[(sheet, row, column)]
        return cell.value_type, cell.value

    assert typed("Factors by Category", synthetic.FACTORS_FIRST_ROW, "A") == \
        ("text", "1_100_1000_15_1")                       # float() would say 11001000151.0
    assert typed("Front page", 17, "B") == ("datetime", "2025-06-10T00:00:00")
    assert typed("Front page", 4, "C") == ("text", "June 2027")
    assert typed("Front page", 2, "G") == ("boolean", "TRUE")
    assert typed("Front page", 3, "G") == ("error", "#N/A")
    assert typed("Front page", 7, "F") == ("number", "12345678901234")
    assert typed("Front page", 5, "D") == ("number", "2025")
    for coordinate in [("Front page", 4, "F"), ("Front page", 5, "F"), ("Front page", 6, "F")]:
        cell = rows[coordinate]
        assert cell.value_type == "number"
        assert float(cell.value) == synthetic.WRITTEN[coordinate]   # exact float64 round trip


def test_text_survives_the_csv_exactly(workbook):
    data = to_csv_bytes(melt_file(workbook))
    read = {(r["sheet"], int(r["cell_row"]), r["cell_column"]): r["value"] for r in csv_rows(data)}
    for coordinate in [("Front page", 2, "E"), ("Front page", 3, "E"), ("Front page", 4, "E"),
                       ("Front page", 5, "E"), ("Front page", 21, "A")]:
        assert read[coordinate] == synthetic.WRITTEN[coordinate]
    padded = ("Factors by Category", synthetic.FACTORS_FIRST_ROW + 3, "E")
    assert read[padded] == " Propane"                    # never stripped


# ------------------------------------------------------------------ provenance and determinism
def test_every_row_carries_the_hash_of_the_bytes_parsed(workbook):
    sha = hashlib.sha256(workbook.read_bytes()).hexdigest()
    rows = melt_file(workbook, expected_sha256=sha)
    assert {r.source_sha256 for r in rows} == {sha}
    assert {r.source_file for r in rows} == {workbook.name}


def test_a_hash_other_than_the_manifest_fails(workbook):
    with pytest.raises(MeltError) as caught:
        melt_file(workbook, expected_sha256="0" * 64)
    assert "does not match" in str(caught.value)


def test_two_files_keep_their_own_hashes(workbook, tmp_path):
    other = synthetic.build(tmp_path / "synthetic-2026.xlsx",
                            {("Front page", 5, "D"): 2026, ("Front page", 6, "F"): 3033.4})
    assert other.read_bytes() != workbook.read_bytes()
    rows = melt_file(workbook) + melt_file(other)
    expected = {**oracle_cells(workbook), **oracle_cells(other)}
    verify.compare_bronze(expected, bronze_from_csv(to_csv_bytes(rows)))


def test_output_is_deterministic(workbook, tmp_path):
    first = to_csv_bytes(melt_file(workbook))
    copy = shutil.copy(workbook, tmp_path / "copy.xlsx")
    second = to_csv_bytes(melt_bytes(Path(copy).read_bytes(), workbook.name))
    assert first == second
    assert first.splitlines()[0].decode() == ",".join(f'"{c}"' for c in COLUMNS)


def test_rows_are_ordered_by_sheet_then_row_then_column(workbook):
    order = openpyxl.load_workbook(workbook).sheetnames
    rows = melt_file(workbook)
    keys = [(order.index(r.sheet), r.cell_row,
             openpyxl.utils.column_index_from_string(r.cell_column)) for r in rows]
    assert keys == sorted(keys)
    # C comes before AB on the same row, which plain string order would get wrong
    letters = [r.cell_column for r in rows if r.sheet == "Notes" and r.cell_row == 300]
    assert letters == ["C", "AB"]


# ------------------------------------------------------------------ explicit failures
def test_a_formula_with_no_cached_value_fails(tmp_path):
    wb = openpyxl.Workbook()
    wb.active["A1"] = 1
    wb.active["B2"] = "=A1*2"                              # openpyxl saves no cached result
    wb.save(tmp_path / "formula.xlsx")
    with pytest.raises(MeltError) as caught:
        melt_file(tmp_path / "formula.xlsx")
    assert "B2" in str(caught.value)


def test_a_time_only_cell_fails_rather_than_guessing(tmp_path):
    import datetime as dt

    wb = openpyxl.Workbook()
    wb.active["C3"] = dt.time(10, 30)
    wb.save(tmp_path / "time.xlsx")
    with pytest.raises(MeltError) as caught:
        melt_file(tmp_path / "time.xlsx")
    assert "C3" in str(caught.value)


def test_text_holding_the_null_marker_fails():
    """U+0000 is the pipeline's CSV null marker; a cell holding it would read back as null."""
    with pytest.raises(MeltError) as caught:
        encode("a\x00b", "s", "Sheet!A1")
    assert "Sheet!A1" in str(caught.value)
    assert encode("a b", "s", "Sheet!A1") == ("text", "a b")      # the control


def test_a_missing_file_fails(tmp_path):
    with pytest.raises(MeltError):
        melt_file(tmp_path / "absent.xlsx")


def test_an_empty_workbook_writes_no_csv(tmp_path):
    wb = openpyxl.Workbook()
    wb.save(tmp_path / "empty.xlsx")
    with pytest.raises(MeltError):
        to_csv_bytes(melt_file(tmp_path / "empty.xlsx"))


# ------------------------------------------------------------------ independence
def test_pipeline_and_checker_import_nothing_from_each_other():
    melt = (ROOT / "src/bronze/melt.py").read_text(encoding="utf-8")
    cli = (ROOT / "scripts/melt_cells.py").read_text(encoding="utf-8")
    oracle = (ROOT / "src/checks/oracle.py").read_text(encoding="utf-8")
    checker = (ROOT / "scripts/verify.py").read_text(encoding="utf-8")
    def imports(source: str, package: str) -> bool:
        return re.search(rf"^\s*(from|import)\s+{re.escape(package)}\b", source, re.M) is not None

    assert not imports(melt, "src.checks") and not imports(cli, "src.checks")
    assert not imports(oracle, "src.bronze") and not imports(checker, "src.bronze")
    assert imports(checker, "src.checks")                  # the control: the pattern does match
