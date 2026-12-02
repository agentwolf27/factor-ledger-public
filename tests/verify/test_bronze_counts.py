"""The pieces of `verify.py bronze-counts` and the manifest rules that can run without a workspace.

The bronze comparison's generic known-bad cases (one altered value, a missing row, an extra row, a
null turned into 0 or '') come from test_known_bad.py, generated from the dispatch table. These
are the failures particular to bronze: how a cell's text is decoded, a cell read twice, a type tag
that lies while the value reads back the same, and a warehouse result arriving in chunks.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from scripts import verify
from src.checks.compare import Mismatch
from src.checks.oracle import ManifestRow, load_manifest

ROOT = Path(__file__).resolve().parents[2]
SHA = "8bfdb45b81ec4a88e3bdf4584637330f62e6bd09ce1940e654c5d7b7f736de94"


# ------------------------------------------------------------------ decoding a bronze value
@pytest.mark.parametrize("text, number", [
    ("0", 0.0), ("-0.5", -0.5), ("3033.38067", 3033.38067), ("1e-12", 1e-12),
    ("12345678901234", 12345678901234.0),
])
def test_numbers_decode_as_float64(text, number):
    assert verify.decode_bronze_value("number", text) == number


@pytest.mark.parametrize("text", ["1_100_1000_15_1", "inf", "nan", "", " 1", "1,000", "0x10"])
def test_a_number_not_written_as_a_decimal_fails(text):
    with pytest.raises(verify.CheckFailed):
        verify.decode_bronze_value("number", text)


def test_a_null_value_fails_for_every_type():
    """Bronze holds no blanks. A null came from somewhere — a reader turning '' into null, say."""
    for value_type in ("number", "text", "datetime", "boolean", "error"):
        with pytest.raises(verify.CheckFailed) as caught:
            verify.decode_bronze_value(value_type, None, ("k",))
        assert "null" in str(caught.value)


def test_other_types_decode_and_refuse_what_they_cannot_read():
    assert verify.decode_bronze_value("text", "  padded  ") == "  padded  "
    assert verify.decode_bronze_value("text", "") == ""
    assert verify.decode_bronze_value("error", "#N/A") == "#N/A"
    assert verify.decode_bronze_value("boolean", "TRUE") is True
    assert verify.decode_bronze_value("boolean", "FALSE") is False
    assert verify.decode_bronze_value("datetime", "2025-06-10T00:00:00") == "2025-06-10T00:00:00"
    with pytest.raises(verify.CheckFailed):
        verify.decode_bronze_value("boolean", "1")
    with pytest.raises(verify.CheckFailed):
        verify.decode_bronze_value("datetime", "10 June 2025")
    with pytest.raises(verify.CheckFailed):
        verify.decode_bronze_value("integer", "1")


# ------------------------------------------------------------------ keying and comparing
def bronze_row(sheet, row, column, value_type, value):
    return {"sheet": sheet, "cell_row": str(row), "cell_column": column,
            "value_type": value_type, "value": value}


def test_rows_are_keyed_like_the_oracle_with_integer_rows():
    keyed = verify.bronze_rows_to_keyed(SHA, [bronze_row("Front page", 17, "B", "datetime",
                                                         "2025-06-10T00:00:00")])
    assert keyed == {(SHA, "Front page", 17, "B"): ("datetime", "2025-06-10T00:00:00")}


def test_a_cell_read_twice_fails_naming_it():
    rows = [bronze_row("Front page", 2, "F", "number", "0")] * 2
    with pytest.raises(verify.CheckFailed) as caught:
        verify.bronze_rows_to_keyed(SHA, rows)
    assert "'Front page', 2, 'F'" in str(caught.value)


def expected_cells():
    return {
        (SHA, "Front page", 17, "B"): dt.datetime(2025, 6, 10),
        (SHA, "Front page", 2, "F"): 0,
        (SHA, "Front page", 3, "F"): "0",
        (SHA, "Factors by Category", 7, "A"): "1_100_1000_15_1",
        (SHA, "Front page", 2, "G"): True,
        (SHA, "Front page", 3, "G"): "#N/A",
    }


def faithful():
    return {
        (SHA, "Front page", 17, "B"): ("datetime", "2025-06-10T00:00:00"),
        (SHA, "Front page", 2, "F"): ("number", 0.0),
        (SHA, "Front page", 3, "F"): ("text", "0"),
        (SHA, "Factors by Category", 7, "A"): ("text", "1_100_1000_15_1"),
        (SHA, "Front page", 2, "G"): ("boolean", True),
        (SHA, "Front page", 3, "G"): ("error", "#N/A"),
    }


def test_a_faithful_bronze_passes():
    verify.compare_bronze(expected_cells(), faithful())


@pytest.mark.parametrize("key, lie", [
    ((SHA, "Front page", 17, "B"), ("text", "2025-06-10T00:00:00")),   # value reads the same
    ((SHA, "Front page", 2, "F"), ("text", "0")),                       # a zero become text
    ((SHA, "Front page", 3, "F"), ("number", 0.0)),                     # text become a zero
    ((SHA, "Factors by Category", 7, "A"), ("number", 11001000151.0)),  # float() of an ID
    ((SHA, "Front page", 17, "B"), ("datetime", "2025-06-10")),         # a second ISO form
])
def test_a_lying_value_or_type_fails_naming_the_cell(key, lie):
    actual = faithful()
    actual[key] = lie
    with pytest.raises(Mismatch) as caught:
        verify.compare_bronze(expected_cells(), actual)
    assert repr(key) in str(caught.value)


# ------------------------------------------------------------------ chunked warehouse results
def fake_warehouse(monkeypatch, first: dict, chunks: dict):
    calls = []

    def databricks(*args, parse_json=True):
        calls.append(args)
        if args[:2] == ("warehouses", "list"):
            return [{"id": "w1", "state": "RUNNING"}]
        if args[:2] == ("api", "post"):
            return first
        if args[:2] == ("api", "get"):
            return chunks[int(args[2].rsplit("/", 1)[1])]
        raise AssertionError(args)

    monkeypatch.setattr(verify, "databricks", databricks)
    return calls


def response(rows, *, total, next_index=None, truncated=False):
    return {
        "statement_id": "s1",
        "status": {"state": "SUCCEEDED"},
        "manifest": {"schema": {"columns": [{"name": "k"}]}, "total_row_count": total,
                     "truncated": truncated},
        "result": {"data_array": rows, **({"next_chunk_index": next_index}
                                          if next_index is not None else {})},
    }


def test_every_chunk_of_a_large_result_is_read(monkeypatch):
    calls = fake_warehouse(monkeypatch, response([["a"]], total=3, next_index=1), {
        1: {"data_array": [["b"]], "next_chunk_index": 2},
        2: {"data_array": [["c"]]},
    })
    assert verify.sql("SELECT k") == [{"k": "a"}, {"k": "b"}, {"k": "c"}]
    assert sum(1 for c in calls if c[:2] == ("api", "get")) == 2


def test_a_short_read_fails(monkeypatch):
    fake_warehouse(monkeypatch, response([["a"]], total=2), {})
    with pytest.raises(verify.CheckFailed):
        verify.sql("SELECT k")


def test_a_truncated_result_fails(monkeypatch):
    fake_warehouse(monkeypatch, response([["a"]], total=1, truncated=True), {})
    with pytest.raises(verify.CheckFailed):
        verify.sql("SELECT k")


# ------------------------------------------------------------------ manifest rules
def test_the_committed_manifest_still_satisfies_the_rules():
    rows = load_manifest(ROOT)
    verify.validate_manifest(rows, (ROOT / "PROGRESS.md").read_text(encoding="utf-8"))
    sources = [r for r in rows if not r.derived_from]
    derived = [r for r in rows if r.derived_from]
    assert len(sources) == 2
    assert sorted(r.derived_from for r in derived) == sorted(r.sha256 for r in sources)


def source(**changes) -> ManifestRow:
    base = dict(path="data/raw/desnz/2025/book.xlsx", publisher="DESNZ", release=2025010,
                url="https://assets.publishing.service.gov.uk/book.xlsx", licence="OGL-UK-3.0",
                retrieved="2026-09-15", sha256=SHA, bytes=1)
    return ManifestRow(**{**base, **changes})


def cells(**changes) -> ManifestRow:
    base = dict(path="data/cells/book.cells.csv", publisher="DESNZ", release=2025010, url="",
                licence="OGL-UK-3.0", retrieved="2026-12-02", sha256="d" * 64, bytes=1,
                derived_from=SHA)
    return ManifestRow(**{**base, **changes})


def test_a_cells_csv_row_naming_its_source_passes():
    verify.validate_manifest([source(), cells()], progress=SHA)


@pytest.mark.parametrize("bad, words", [
    (cells(derived_from="e" * 64), "names no source"),
    (cells(licence="CC-BY-4.0"), "licence"),
    (cells(release=2026012), "release"),
    (cells(publisher="EPA"), "publisher"),
    (cells(url="https://example.com/book.cells.csv"), "url must be empty"),
    (cells(path="data/cells/book.csv"), ".cells.csv"),
    (cells(path="data/cells/book2.xlsx"), ".cells.csv"),
])
def test_a_bad_cells_csv_row_fails(bad, words):
    with pytest.raises(verify.CheckFailed) as caught:
        verify.validate_manifest([source(), bad], progress=SHA)
    assert words in str(caught.value)


def test_two_csvs_from_one_workbook_fail():
    with pytest.raises(verify.CheckFailed):
        verify.validate_manifest(
            [source(), cells(), cells(path="data/cells/other.cells.csv", sha256="f" * 64)],
            progress=SHA,
        )


def test_a_doubled_file_name_fails_because_the_volume_is_flat():
    with pytest.raises(verify.CheckFailed) as caught:
        verify.validate_manifest(
            [source(), source(path="data/raw/desnz/2026/book.xlsx", sha256="a" * 64)],
            progress=SHA + "a" * 64,
        )
    assert "book.xlsx" in str(caught.value)


def test_source_rows_keep_their_rules():
    with pytest.raises(verify.CheckFailed):
        verify.validate_manifest([source(url="https://www.epa.gov/book.xlsx")], progress=SHA)
    with pytest.raises(verify.CheckFailed):
        verify.validate_manifest([source()], progress="")       # sha256 not in PROGRESS.md
