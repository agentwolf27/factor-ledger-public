"""The pipeline's parsing on generated workbooks: no workspace, no login, no spreadsheets.

Expected values come from what `synthetic` wrote and from the oracle's own read, never from the
pipeline. This says nothing about the Spark code or the real files; those stay with
`test_against_oracle.py` and `scripts/verify.py`.
"""

import datetime as dt
import io
import tracemalloc
import zipfile
from collections.abc import Callable
from types import SimpleNamespace

import openpyxl
import openpyxl.chart
import pytest
from openpyxl.xml.constants import SHARED_STRINGS, SHEET_MAIN_NS

from scripts import verify
from src.checks.compare import compare_keyed
from src.checks.oracle import BadRow, LabelError, Workbook, sha256_of
from src.pipeline import parsing
from tests.pipeline import synthetic
from tests.pipeline.synthetic import FACTORS, FACTORS_XML, FRONT, NOTES, NOTES_XML
from tests.pipeline.test_rules import broken_rules

MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
VALUE = (FACTORS, 7, "J")                         # the first factor's value cell


@pytest.fixture
def make(tmp_path):
    def build(written=None):
        return synthetic.build(tmp_path / "book.xlsx",
                               synthetic.cells() if written is None else written)

    return build


def melt(path) -> list[dict]:
    return parsing.melt(path.read_bytes())


def typed(cells) -> dict:
    return {(c["sheet"], c["row"], c["column"]): (c["value_type"], c["value"]) for c in cells}


def decoded(cells) -> dict:
    """Melted cells turned back into Python values, to set beside what was written."""
    read: dict[str, Callable] = {
        "number": float, "text": str, "datetime": dt.datetime.fromisoformat,
        "boolean": {"True": True, "False": False}.__getitem__,
    }
    return {key: read[kind](text) for key, (kind, text) in typed(cells).items()}


def factor(path, row: int = 7) -> dict:
    return next(p for p in parsing.parse_release(melt(path)) if p["row"] == row)


def as_sql(rows):
    """The SQL API returns every value as a string, or null."""
    return [{k: None if v is None else str(v) for k, v in r.items()} for r in rows]


def bronze_agrees(path):
    sha = sha256_of(path)
    verify.COMPARISONS["bronze-counts"](
        verify.bronze_expected(sha, Workbook(path, sha)),
        verify.bronze_actual(sha, as_sql(melt(path))))


# ---------------------------------------------------------------- against the truth and oracle
def test_melt_is_what_was_written(make):
    written = synthetic.cells()
    cells = melt(make(written))
    assert len(cells) == len(written)             # no extra cells, no duplicates
    compare_keyed("written cells", written, decoded(cells))


def test_melt_agrees_with_the_oracle(make):
    bronze_agrees(make())


@pytest.mark.parametrize("layout", [
    {},
    {"header_row": 9, "order": [0, 9, 7, 8, 6, 5, 4, 3, 2, 1]},
    {"end": False},
], ids=["as published", "moved down and reordered", "no END row"])
def test_silver_agrees_with_the_oracle(make, layout):
    path = make(synthetic.cells(**layout))
    sha = sha256_of(path)
    parsed = parsing.parse_release(melt(path))
    assert [p["id"] for p in parsed] == [row[0] for row in synthetic.ROWS]
    assert [p["value"] for p in parsed] == [row[-1] for row in synthetic.ROWS]
    assert [p["cell_state"] for p in parsed] == ["number", "number", "blank", "number"]
    verify.COMPARISONS["silver-provenance"](
        verify.silver_expected(SimpleNamespace(sha256=sha, release=2025010), Workbook(path, sha)),
        verify.silver_actual(sha, as_sql(parsed)))


def test_the_same_bytes_melt_the_same_twice(make):
    content = make().read_bytes()
    assert parsing.melt(content) == parsing.melt(content)


def test_a_wrong_dimension_tag_loses_no_cells(make):
    written = synthetic.cells()
    path = synthetic.substitute(make(written), FACTORS_XML,
                                r'<dimension ref="[^"]*"\s*/>', '<dimension ref="A1:B2"/>')
    compare_keyed("written cells", written, decoded(melt(path)))
    compare_keyed("written cells", written, Workbook(path).cells())


def test_two_sheets_with_one_name_stop_the_oracle(make):
    """It keys cells by sheet name, so one sheet would replace the other."""
    path = synthetic.substitute(make(), "xl/workbook.xml", 'name="Notes"', f'name="{FRONT}"')
    with pytest.raises(LabelError, match=f"two sheets are named '{FRONT}'"):
        Workbook(path)


# ---------------------------------------------------------------- what a cell holds
def test_blank_text_zero_and_zero_stay_apart(make):
    written = {**synthetic.cells(), (FACTORS, 10, "J"): "0"}
    path = make(written)
    parsed = parsing.parse_release(melt(path))
    assert [(p["value"], p["cell_state"], p["value_type"], p["value_text"])
            for p in parsed[1:]] == [(0.0, "number", "number", "0"),
                                     (None, "blank", None, None),
                                     (None, None, "text", "0")]
    assert (FACTORS, 9, "J") not in typed(melt(path))
    bronze_agrees(path)


@pytest.mark.parametrize("value, kind, text", [
    ("about 3", "text", "about 3"),
    ("0", "text", "0"),
    (True, "boolean", "True"),
    (dt.datetime(2025, 6, 10), "datetime", "2025-06-10T00:00:00"),
    ("#N/A", "text", "#N/A"),                     # openpyxl writes this as an error cell
], ids=["text", "text zero", "boolean", "datetime", "error"])
def test_a_bad_value_cell_is_quarantinable(make, value, kind, text):
    path = make({**synthetic.cells(), VALUE: value})
    if value == "#N/A":
        assert b't="e"' in zipfile.ZipFile(path).read(FACTORS_XML)
    assert typed(melt(path))[VALUE] == (kind, text)
    bad = factor(path)
    assert (bad["value"], bad["cell_state"], bad["value_type"], bad["value_text"]) == (
        None, None, kind, text)
    assert broken_rules(bad) == ["value_is_number_or_blank"]
    with pytest.raises(BadRow):                   # the oracle refuses the same cell
        Workbook(path).factors()


@pytest.mark.parametrize("value", [dt.time(10, 30), dt.timedelta(hours=30)],
                         ids=["time", "duration"])
def test_time_and_duration_cells_are_refused(make, value):
    path = make({**synthetic.cells(), VALUE: value})
    with pytest.raises(parsing.SourceError, match=f"holds a {type(value).__name__}"):
        melt(path)


@pytest.mark.parametrize("digits, number", [
    ("9007199254740993", 9007199254740993),       # 2**53 + 1: bronze keeps it, float64 cannot
    ("0.30000000000000004", 0.30000000000000004),
    ("1e+300", 1e300),
    ("5e-324", 5e-324),
], ids=["beyond 2^53", "17 digits", "huge", "tiny"])
def test_numbers_keep_every_digit(make, digits, number):
    path = synthetic.set_cell(make(), FACTORS_XML, "J7", f'<c r="J7"><v>{digits}</v></c>')
    assert typed(melt(path))[VALUE] == ("number", repr(number))
    assert factor(path)["value"] == float(number)


def test_odd_text_reaches_silver_exactly(make):
    parsed = parsing.parse_release(melt(make()))
    assert parsed[1]["ghg_unit"] == "kg CO₂e"
    assert (parsed[2]["level_2"], parsed[2]["level_3"]) == ("  padded  ", "Bütane — ≤5%")
    assert (parsed[3]["level_2"], parsed[3]["level_3"], parsed[3]["column_text"]) == (
        "line one\nline two", 'He said "hi", then left', " leading")
    assert (parsed[2]["level_4"], parsed[2]["column_text"]) == (None, None)


def test_empty_text_is_not_blank(make):
    path = synthetic.set_cell(make(), FACTORS_XML, "J7",
                              '<c r="J7" t="inlineStr"><is><t></t></is></c>')
    assert typed(melt(path))[VALUE] == ("text", "")
    assert (factor(path)["value"], factor(path)["cell_state"]) == (None, None)


def in_shared_strings(path, text, xml="<t>{}</t>"):
    """Store the first factor's unit the way Excel does: in a table the cell points at."""
    synthetic.set_cell(path, FACTORS_XML, "H7", '<c r="H7" t="s"><v>0</v></c>')
    synthetic.substitute(path, "[Content_Types].xml", "</Types>",
                         '<Override PartName="/xl/sharedStrings.xml" '
                         f'ContentType="{SHARED_STRINGS}"/></Types>')
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr("xl/sharedStrings.xml",
                         f'<sst xmlns="{SHEET_MAIN_NS}"><si>{xml.format(text)}</si></sst>')
    return path


def in_the_cell(path, text, xml="<t>{}</t>"):
    return synthetic.set_cell(path, FACTORS_XML, "H7",
                              f'<c r="H7" t="inlineStr"><is>{xml.format(text)}</is></c>')


def as_a_result(path, text):
    return synthetic.set_cell(path, FACTORS_XML, "H7",
                              f'<c r="H7" t="str"><f>A1</f><v>{text}</v></c>')


@pytest.mark.parametrize("stored, meant", [
    ("tonnes_x000D_", "tonnes\r"),
    ("a_x000d__x000A_b", "a\r\nb"),
    ("_x0009_", "\t"),
    ("_xD83D__xDE00_", "\U0001F600"),                # two codes, one character
    ("a_x12_b_x000G_", "a_x12_b_x000G_"),            # not codes: four hex digits make one
])
@pytest.mark.parametrize("store", [in_shared_strings, in_the_cell, as_a_result])
def test_a_character_stored_as_a_code_is_read_as_the_character(make, store, stored, meant):
    """An xlsx file writes a carriage return as `_x000D_`, and openpyxl hands over the code."""
    path = store(make(), stored)
    assert typed(melt(path))[FACTORS, 7, "H"] == ("text", meant)
    assert factor(path)["uom"] == meant
    assert Workbook(path).factors()["1_100_1000_15_1"].uom == meant
    bronze_agrees(path)


@pytest.mark.parametrize("store", [in_the_cell, as_a_result])
def test_text_that_only_looks_like_a_code_is_kept(make, store):
    """The file writes its first `_` as `_x005F_`, so that it is not taken for a code."""
    path = store(make(), "a_x005F_x000D_")
    assert factor(path)["uom"] == "a_x000D_"
    assert Workbook(path).factors()["1_100_1000_15_1"].uom == "a_x000D_"


@pytest.mark.parametrize("store, text, xml, why", [
    (in_shared_strings, "a_x005F_x000D_", "<t>{}</t>", "x005F_"),
    (in_shared_strings, "a_x005F&#95;x000D_", "<t>{}</t>", "x005F_"),
    (in_shared_strings, "_x000D_", "<r><t>a_x00</t></r><r><t>5F{}</t></r>", "x005F_|in pieces"),
    (in_shared_strings, "0D_b", "<r><t>a_x00</t></r><r><t>{}</t></r>", "in pieces"),
    (in_shared_strings, "a_x005F_x000D_", '<x:t xmlns:x="urn:x">{}</x:t>', "x005F_"),
    (in_the_cell, "0D_b", "<r><t>a_x00</t></r><r><t>{}</t></r>", "in pieces"),
], ids=["dropped mark", "mark written another way", "mark in two runs", "shared runs",
        "mark in another namespace", "cell runs"])
def test_text_that_would_wrongly_become_a_code_is_refused_by_both_readers(
        make, store, text, xml, why):
    """In shared text openpyxl drops the `x005F_`, and it joins runs that each stand alone."""
    path = store(make(), text, xml)
    with pytest.raises(parsing.SourceError, match=why):
        melt(path)
    with pytest.raises(LabelError, match=why):
        Workbook(path)


@pytest.mark.parametrize("store", [in_shared_strings, in_the_cell])
def test_half_a_character_is_refused_by_both_readers(make, store):
    path = store(make(), "a_xD83D_")
    with pytest.raises(UnicodeDecodeError):
        melt(path)
    with pytest.raises(UnicodeDecodeError):
        Workbook(path)


@pytest.mark.parametrize("store", [in_shared_strings, in_the_cell])
def test_codes_in_text_with_several_runs_are_read(make, store):
    """Text over a word, as in `rPh`, is a reading guide and not part of the cell."""
    path = store(make(), "ton_x000D_", "<r><t>{}</t></r><r><t>nes</t></r>"
                                       '<rPh sb="0" eb="1"><t>_x005F_</t></rPh>')
    assert factor(path)["uom"] == "ton\rnes"
    assert Workbook(path).factors()["1_100_1000_15_1"].uom == "ton\rnes"


def test_dates_melt_without_a_time_zone(make):
    """An xlsx date is a day number with no zone, so none may be invented."""
    assert typed(melt(make()))[FRONT, 17, "B"] == ("datetime", "2025-06-10T13:45:00")


def test_a_duplicate_id_is_kept_twice(make):
    """What happens today: neither melt nor parse_release objects."""
    path = make({**synthetic.cells(), (FACTORS, 8, "A"): "1_100_1000_15_1"})
    parsed = parsing.parse_release(melt(path))
    assert [(p["row"], p["id"], p["value"]) for p in parsed[:2]] == [
        (7, "1_100_1000_15_1", 3033.38067), (8, "1_100_1000_15_1", 0.0)]


# ---------------------------------------------------------------- formulas
def formula(path, xml, part=FACTORS_XML, ref="J7"):
    return synthetic.set_cell(path, part, ref, xml)


def plain(path):
    return formula(path, '<c r="J7"><f>1+1</f><v></v></c>')


def shared(path):
    formula(path, '<c r="J7"><f t="shared" ref="J7:J8" si="0">1+1</f><v>2</v></c>')
    return formula(path, '<c r="J8"><f t="shared" si="0"/></c>', ref="J8")


def array(path):
    return formula(path, '<c r="J7"><f t="array" ref="J7">1+1</f></c>')


def empty_text(path):
    return formula(path, '<c r="J7" t="str"><f>""</f><v></v></c>')


def other_sheet(path):
    return formula(path, '<c r="C3"><f>1+1</f></c>', part=NOTES_XML, ref="C3")


def utf_16(path):
    return synthetic.rewrite(plain(path), FACTORS_XML,
                             lambda data: data.decode("utf-8").encode("utf-16"))


def bare(path):
    return formula(path, '<c r="J7"><f/></c>')


def prefixed(path, prefix="x"):
    return formula(path, f'<c r="J7"><{prefix}:f xmlns:{prefix}="{MAIN}">1+1</{prefix}:f></c>')


def non_ascii_prefix(path):
    return prefixed(path, "é")


def elsewhere(path):
    """The factors sheet, formula and all, stored outside `xl/worksheets/`."""
    with zipfile.ZipFile(plain(path)) as archive:
        sheet = archive.read(FACTORS_XML)
    for part in ("xl/_rels/workbook.xml.rels", "[Content_Types].xml"):
        synthetic.substitute(path, part, f"/{FACTORS_XML}", "/xl/moved/factors.xml")
    with zipfile.ZipFile(path) as archive:
        parts = {name: archive.read(name) for name in archive.namelist() if name != FACTORS_XML}
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in {**parts, "xl/moved/factors.xml": sheet}.items():
            archive.writestr(name, data)
    return path


def over(path, kind, ref, **rest):
    """A range formula anchored in J7. `rest` is the XML of the other cells it fills."""
    attributes = 'dt2D="0" dtr="0" r1="A1"' if kind == "dataTable" else ""
    body = "" if kind == "dataTable" else "1+1"
    formula(path, f'<c r="J7"><f t="{kind}" ref="{ref}" {attributes}>{body}</f><v>2</v></c>')
    for cell, xml in rest.items():
        formula(path, xml, ref=cell)
    return path


def array_rest_unsaved(path):
    return over(path, "array", "J7:J8", J8='<c r="J8"/>')


def array_rest_empty(path):
    return over(path, "array", "J7:J8", J8='<c r="J8"><v></v></c>')


def array_past_the_cells(path):
    return over(path, "array", "J7:J9")           # J9 is not in the file at all


def data_table_rest_unsaved(path):
    return over(path, "dataTable", "J7:J8", J8='<c r="J8"/>')


def linked(path, *cells):
    """openpyxl fills an empty linked cell with the link's address, so it does not look empty."""
    links = "".join(f'<hyperlink ref="{cell}" location="Notes!A1"/>' for cell in cells)
    return synthetic.substitute(path, FACTORS_XML, "</sheetData>",
                                f"</sheetData><hyperlinks>{links}</hyperlinks>")


def linked_unsaved(path):
    return linked(formula(path, '<c r="H7"><f>1+1</f></c>', ref="H7"), "H7")


def linked_array_rest_unsaved(path):
    return linked(array_rest_unsaved(path), "J8")


def array_second_column_unsaved(path):
    return over(path, "array", "I7:J8", I7='<c r="I7"><v>1</v></c>', I8='<c r="I8"><v>1</v></c>',
                J8='<c r="J8"/>')


def sheets_named_alike(path):
    """Excel ignores case in sheet names, so openpyxl renames the second one as it loads it."""
    return synthetic.substitute(other_sheet(path), "xl/workbook.xml",
                                f'name="{NOTES}"', 'name="FRONT PAGE"')


def plain_under_a_merge(path):
    return merged(plain(path))


def array_leaving_out_its_own_cell(path):
    formula(path, '<c r="J7"><f t="array" ref="J8:J8">1+1</f></c>')
    return formula(path, '<c r="J8"><v>2</v></c>', ref="J8")


@pytest.mark.parametrize("edit, where", [
    (plain, f"{FACTORS}!J7"),
    (shared, f"{FACTORS}!J8"),
    (array, f"{FACTORS}!J7"),
    (empty_text, f"{FACTORS}!J7"),
    (other_sheet, f"{NOTES}!C3"),
    (utf_16, f"{FACTORS}!J7"),
    (bare, f"{FACTORS}!J7"),
    (prefixed, f"{FACTORS}!J7"),
    (non_ascii_prefix, f"{FACTORS}!J7"),
    (elsewhere, f"{FACTORS}!J7"),
    (array_rest_unsaved, f"{FACTORS}!J8"),
    (array_rest_empty, f"{FACTORS}!J8"),
    (array_past_the_cells, f"{FACTORS}!J9"),
    (data_table_rest_unsaved, f"{FACTORS}!J8"),
    (linked_unsaved, f"{FACTORS}!H7"),
    (linked_array_rest_unsaved, f"{FACTORS}!J8"),
    (array_second_column_unsaved, f"{FACTORS}!J8"),
    (array_leaving_out_its_own_cell, f"{FACTORS}!J7"),
    (sheets_named_alike, "FRONT PAGE1!C3"),
    (plain_under_a_merge, f"{FACTORS}!J7"),
], ids=["plain", "shared", "array", "cached empty text", "other sheet", "utf-16", "bare tag",
        "prefixed", "non-ascii prefix", "sheet stored elsewhere", "array rest unsaved",
        "array rest empty", "array past the cells", "data table rest unsaved",
        "linked", "linked array rest", "array second column", "array leaving out its own cell",
        "sheets named alike", "hidden by a merge"])
def test_a_formula_with_no_cached_value_is_refused(make, edit, where):
    """Read as values alone it would be a blank, and a blank is a claim about the factor."""
    path = edit(make())
    with pytest.raises(parsing.SourceError, match=f"{where}: .*no saved value or an empty one"):
        melt(path)


@pytest.mark.parametrize("xml, cell", [
    ('<c r="J7"><f>3000+33.38067</f><v>3033.38067</v></c>', ("number", "3033.38067")),
    ('<c r="J7"><f>0*1</f><v>0</v></c>', ("number", "0")),
    ('<c r="J7" t="str"><f>"a"&amp;"b"</f><v>ab</v></c>', ("text", "ab")),
], ids=["number", "zero", "text"])
def test_a_cached_formula_melts_to_its_value(make, xml, cell):
    assert typed(melt(formula(make(), xml)))[VALUE] == cell


@pytest.mark.parametrize("kind", ["array", "dataTable"])
def test_a_fully_cached_range_formula_reads_normally(make, kind):
    cells = typed(melt(over(make(), kind, "J7:J8", J8='<c r="J8"><v>0</v></c>')))
    assert (cells[VALUE], cells[FACTORS, 8, "J"]) == (("number", "2"), ("number", "0"))


def test_a_cached_formula_in_a_linked_cell_keeps_its_value(make):
    path = formula(make(), '<c r="H7" t="str"><f>"k"&amp;"g"</f><v>kg</v></c>', ref="H7")
    assert typed(melt(linked(path, "H7")))[FACTORS, 7, "H"] == ("text", "kg")


def test_a_cached_formula_outside_a_wrong_dimension_tag_reads_normally(make):
    path = formula(make(), '<c r="J7"><f>1+1</f><v>2</v></c>')
    synthetic.substitute(path, FACTORS_XML, r'<dimension ref="[^"]*"\s*/>', '<dimension ref="A1"/>')
    assert typed(melt(path))[VALUE] == ("number", "2")


def test_a_cached_array_formula_with_no_range_reads_normally(make):
    path = formula(make(), '<c r="J7"><f t="array">1+1</f><v>2</v></c>')
    assert typed(melt(path))[VALUE] == ("number", "2")


@pytest.mark.parametrize("ref", ["banana", "J:J", "J8:J7", "J7 J8", "J7:J1048577"])
def test_a_formula_range_that_makes_no_sense_is_refused_by_cell(make, ref):
    with pytest.raises(parsing.SourceError, match=f"{FACTORS}!J7: .*range '{ref}' cannot be read"):
        melt(over(make(), "array", ref))


def test_text_starting_with_equals_reads_as_written(make):
    path = formula(make(), '<c r="J7"><f>1+1</f><v>2</v></c>')    # makes melt look closely
    formula(path, '<c r="B7" t="inlineStr"><is><t>=not one</t></is></c>', ref="B7")
    assert typed(melt(path))[FACTORS, 7, "B"] == ("text", "=not one")


# ---------------------------------------------------------------- cells openpyxl changes
def merged(path, ref="I7:J7"):
    return synthetic.substitute(path, FACTORS_XML, "</sheetData>",
                                f'</sheetData><mergeCells count="1"><mergeCell ref="{ref}"/>'
                                "</mergeCells>")


def swapped(path, first, second):
    """Exchange two neighbouring elements, given as patterns, so the file is out of order."""
    return synthetic.substitute_match(path, FACTORS_XML, f"({first})({second})",
                                      lambda found: found[2] + found[1])


def cell_at(ref):
    return rf'<c r="{ref}"[^>]*?(?:/>|>(?:(?!</c>).)*</c>)'


def row_at(number):
    return rf'<row r="{number}"(?:(?!</row>).)*</row>'


def split_row(path):
    return synthetic.substitute_match(path, FACTORS_XML, f"({cell_at('J7')})",
                                      lambda found: f'</row><row r="7">{found[1]}')


def after_the_table(path, xml):
    return synthetic.substitute(path, FACTORS_XML, "</sheetData>", xml)


def after_a_row_going_back(cell):
    """The row holds nothing, but openpyxl numbers the next one on from it."""
    return lambda path: after_the_table(
        path, f'<row r="2"/><row>{cell}</row></sheetData>')


OUT_OF_ORDER = {
    "cells": (lambda path: swapped(path, cell_at("I7"), cell_at("J7")), "I7"),
    "cells, one hidden by a merge":
        (lambda path: merged(swapped(path, cell_at("I7"), cell_at("J7"))), "I7"),
    "an unsaved formula, hidden by a merge":
        (lambda path: merged(swapped(formula(path, '<c r="J7"><f>1+1</f></c>'),
                                     cell_at("I7"), cell_at("J7"))), "I7"),
    "rows": (lambda path: swapped(path, row_at(7), row_at(8)), "row 7"),
    "one row in two parts": (split_row, "row 7"),
    "a value after an empty row": (after_a_row_going_back("<c><v>5</v></c>"), "row 2"),
    "an unsaved formula after an empty row":
        (after_a_row_going_back("<c><f>1+1</f></c>"), "row 2"),
    "a value above a later empty row":
        (lambda path: after_the_table(path, '<row r="400"/><row r="390"><c r="A390"><v>5</v></c>'
                                            "</row></sheetData>"), "row 390"),
    "a second table of cells":
        (lambda path: after_the_table(path, '</sheetData><sheetData><row r="2"><c r="A2">'
                                            "<v>5</v></c></row></sheetData>"), "row 2"),
    "one cell twice": (lambda path: formula(path, '<c r="J7"><v>5</v></c><c r="J7"><v>6</v></c>'),
                       "J7"),
    "a cell in another row": (lambda path: formula(path, '<c r="J8"><v>5</v></c>'), "J8"),
}


@pytest.mark.parametrize("edit, where", OUT_OF_ORDER.values(), ids=OUT_OF_ORDER)
def test_a_file_with_cells_out_of_order_is_refused_by_both_readers(make, edit, where):
    """openpyxl drops some of them without a word, and both of its loads can drop the same one."""
    path = edit(make())
    with pytest.raises(parsing.SourceError, match=f"{FACTORS}.{where} is stored out of order"):
        melt(path)
    with pytest.raises(LabelError, match=f"{FACTORS}.{where} is stored out of order"):
        Workbook(path)


def test_cells_without_positions_are_numbered_in_order(make):
    """A position may be left out; the cell is then the next one along."""
    path = make()
    before = melt(path)
    synthetic.substitute_match(path, FACTORS_XML, f"({cell_at('B7')})",
                               lambda found: found[1].replace(' r="B7"', ""))
    synthetic.substitute(path, FACTORS_XML, '<c r="C7"', '<c r=""')
    synthetic.substitute(path, FACTORS_XML, '<row r="8"', "<row")
    assert melt(path) == before
    assert Workbook(path).cells() == synthetic.cells()


@pytest.mark.parametrize("part, pattern, replacement", [
    ("xl/_rels/workbook.xml.rels", "worksheets/sheet3.xml", "worksheets/Sheet3.xml"),
    ("xl/workbook.xml", ' r:id="rId3"', ""),
], ids=["its name in other capitals", "no link to its file"])
@pytest.mark.filterwarnings("ignore:File contains an invalid specification")
def test_a_sheet_openpyxl_skips_is_refused_by_both_readers(make, part, pattern, replacement):
    """It leaves out a sheet whose file it cannot find, and goes on without an error."""
    path = synthetic.substitute(make(), part, pattern, replacement)
    with pytest.raises(parsing.SourceError, match="lists 4 sheets and openpyxl loads 3"):
        melt(path)
    with pytest.raises(LabelError, match="lists 4 sheets and openpyxl loads 3"):
        Workbook(path)


def test_a_chart_sheet_is_not_a_missing_sheet(make):
    path = make()
    before = melt(path)
    book = openpyxl.load_workbook(path)
    book.create_chartsheet("Chart").add_chart(openpyxl.chart.BarChart())
    book.save(path)
    assert melt(path) == before
    assert Workbook(path).cells() == synthetic.cells()


def test_an_unsaved_formula_outside_the_dimension_tag_is_refused(make):
    path = synthetic.substitute(plain(make()), FACTORS_XML,
                                r'<dimension ref="[^"]*"\s*/>', '<dimension ref="A1:B2"/>')
    with pytest.raises(parsing.SourceError, match=f"{FACTORS}!J7: the formula has no saved value"):
        melt(path)


@pytest.mark.parametrize("edit, where", [
    (plain, "J7"), (plain_under_a_merge, "J7"),
    (lambda path: formula(path, '<c><f>1+1</f></c>'), "J7"),
], ids=["plain", "hidden by a merge", "no position"])
def test_the_oracle_refuses_a_formula_with_no_saved_value(make, edit, where):
    """So it does not agree with a pipeline that let one read as blank."""
    with pytest.raises(LabelError, match=f"{FACTORS}!{where}: the formula has no saved value"):
        Workbook(edit(make()))


def test_an_empty_formatted_cell_far_away_takes_no_memory(make):
    """openpyxl's `iter_rows` would make every cell on the way to it."""
    path = make()
    synthetic.substitute(path, FACTORS_XML, "</sheetData>",
                         '<row r="50000"><c r="Z50000" s="1"/></row></sheetData>')
    content = path.read_bytes()
    tracemalloc.start()
    try:
        cells = parsing.melt(content)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert len(cells) == len(synthetic.cells())
    assert peak < 20_000_000


def in_strict_format(path, part):
    """Excel can save as "Strict Open XML", whose namespaces openpyxl does not know."""
    def change(data):
        for usual, strict in (("spreadsheetml/2006/main", "spreadsheetml/main"),
                              ("officeDocument/2006/relationships",
                               "officeDocument/relationships")):
            data = data.replace(f"http://schemas.openxmlformats.org/{usual}".encode(),
                                f"http://purl.oclc.org/ooxml/{strict}".encode())
        return data

    return synthetic.rewrite(path, part, change)


def test_a_sheet_in_the_strict_format_is_refused_by_both_readers(make):
    """openpyxl would read it as an empty sheet."""
    path = in_strict_format(make(), FACTORS_XML)
    with pytest.raises(parsing.SourceError, match=f"{FACTORS} is not in the format"):
        melt(path)
    with pytest.raises(LabelError, match=f"{FACTORS} is not in the format"):
        Workbook(path)


def test_a_workbook_in_the_strict_format_is_refused(make):
    """openpyxl finds no sheets in it, so the release would add no rows and raise nothing."""
    path = in_strict_format(make(), "xl/workbook.xml")
    with pytest.raises(parsing.SourceError, match="no sheets"):
        melt(path)
    with pytest.raises(KeyError):
        Workbook(path)


@pytest.mark.parametrize("edit, where", [
    (merged, "J7"),
    (lambda path: merged(path, "A7:B8"), "B7"),
    (lambda path: linked(path, "J9"), "J9"),
], ids=["hidden by a merge", "four cells merged", "blank but linked"])
def test_a_cell_openpyxl_would_change_is_refused(make, edit, where):
    """It would drop the value, or put the link's address in a blank cell."""
    path = edit(make())
    with pytest.raises(parsing.SourceError, match=f"{FACTORS}!{where}: openpyxl gives"):
        melt(path)


@pytest.mark.parametrize("edit", [merged, lambda path: linked(path, "J9")],
                         ids=["hidden by a merge", "blank but linked"])
def test_the_oracle_reads_the_cell_as_stored(make, edit):
    """So bronze-counts would catch a pipeline that let openpyxl change it."""
    written = synthetic.cells()
    plain_book, book = Workbook(make(written)), Workbook(edit(make(written)))
    compare_keyed("written cells", written, book.cells())
    assert book.factors() == plain_book.factors()


def test_the_oracle_does_not_take_a_link_for_an_id(make):
    path = linked(make(drop((FACTORS, 10, "A"))(synthetic.cells())), "A10")
    with pytest.raises(BadRow, match="row 10 has no ID"):
        Workbook(path).factors()


def test_a_merge_that_hides_nothing_and_a_linked_value_read_normally(make):
    written = synthetic.cells()
    path = linked(merged(make(written), "J9:K9"), "J7")
    compare_keyed("written cells", written, decoded(melt(path)))


# ---------------------------------------------------------------- where the table ends
def test_a_last_row_with_no_id_is_quarantined(make):
    """The row still holds a factor, so losing its ID must not lose the row."""
    path = make(drop((FACTORS, 10, "A"))(synthetic.cells()))
    parsed = parsing.parse_release(melt(path))
    assert [(p["row"], broken_rules(p)) for p in parsed] == [
        (7, []), (8, []), (9, []), (10, ["id_present"])]
    with pytest.raises(BadRow, match="row 10 has no ID"):
        Workbook(path).factors()


def test_a_middle_row_with_no_id_is_refused_by_the_oracle(make):
    path = make(drop((FACTORS, 8, "A"))(synthetic.cells()))
    assert broken_rules(factor(path, 8)) == ["id_present"]
    with pytest.raises(BadRow, match="row 8 has no ID"):
        Workbook(path).factors()


@pytest.mark.parametrize("column", ["A", "B", "J"])
def test_the_end_marker_is_not_a_factor(make, column):
    path = make({**synthetic.cells(end=False), (FACTORS, 12, column): "END"})
    ids = [row[0] for row in synthetic.ROWS]
    parsed = parsing.parse_release(melt(path))
    assert [p["id"] for p in parsed] == ids
    assert list(Workbook(path).factors()) == ids


def test_a_factor_whose_id_is_end_is_kept(make):
    path = make({**synthetic.cells(), (FACTORS, 10, "A"): "END"})
    assert [p["id"] for p in parsing.parse_release(melt(path))][-1] == "END"
    assert list(Workbook(path).factors())[-1] == "END"


def test_a_factor_below_the_end_marker_is_kept(make):
    """The marker is skipped, not obeyed: stopping there would lose the factor under it."""
    written = synthetic.cells(end=False)
    late = {(s, r + 1 if (s, r) == (FACTORS, 10) else r, c): v for (s, r, c), v in written.items()}
    path = make({**late, (FACTORS, 10, "B"): "END"})
    assert [p["row"] for p in parsing.parse_release(melt(path))] == [7, 8, 9, 11]
    assert [f.row for f in Workbook(path).factors().values()] == [7, 8, 9, 11]


def test_a_stray_cell_far_below_adds_one_bad_row(make):
    """It is quarantined itself, without the empty rows above it."""
    parsed = parsing.parse_release(melt(make(put(J5000="stray")(synthetic.cells()))))
    assert [p["row"] for p in parsed] == [7, 8, 9, 10, 5000]
    assert "id_present" in broken_rules(parsed[-1])


def test_a_column_with_a_number_for_a_header_is_part_of_the_table(make):
    path = make(put(K6=2025, K12="left over")(synthetic.cells()))
    assert [p["row"] for p in parsing.parse_release(melt(path))] == [7, 8, 9, 10, 12]
    with pytest.raises(BadRow, match="row 12 has no ID"):
        Workbook(path).factors()


def test_a_note_outside_the_table_is_not_a_row(make):
    """Column AB, row 300 has no header, so it cannot belong to a factor."""
    path = make()
    assert typed(melt(path))[FACTORS, 300, "AB"] == ("text", "far away")
    assert max(p["row"] for p in parsing.parse_release(melt(path))) == 10


# ---------------------------------------------------------------- refusals
def plain_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("a.txt", "not a workbook")
    return buffer.getvalue()


@pytest.mark.parametrize("content, error", [
    (b"", zipfile.BadZipFile),
    (b"ID,value\n", zipfile.BadZipFile),
    (plain_zip(), KeyError),
], ids=["empty", "text", "zip"])
def test_bytes_that_are_not_an_xlsx_raise(content, error):
    with pytest.raises(error):
        parsing.melt(content)


@pytest.mark.parametrize("formulas", [False, True], ids=["no formulas", "with a formula"])
def test_a_damaged_part_that_openpyxl_never_opens_is_refused(make, formulas):
    path = make()
    if formulas:
        formula(path, '<c r="J7"><f>1+1</f><v>2</v></c>')
    with zipfile.ZipFile(path, "a", zipfile.ZIP_STORED) as archive:
        archive.writestr("customXml/item1.xml", "<untouched/>")
    content = path.read_bytes()
    assert content.count(b"<untouched/>") == 1
    content = content.replace(b"<untouched/>", b"<damaged!!/>")     # same length, wrong CRC
    openpyxl.load_workbook(io.BytesIO(content), data_only=True)     # openpyxl alone accepts it
    with pytest.raises(zipfile.BadZipFile, match="customXml/item1.xml"):
        parsing.melt(content)


def test_a_workbook_with_no_cells_is_refused_by_parse(make):
    cells = melt(make({}))
    assert cells == []
    with pytest.raises(parsing.SourceError, match="found \\[\\]"):
        parsing.parse_release(cells)


def drop(*keys):
    return lambda w: {k: v for k, v in w.items() if k not in keys}


def put(**changes):
    """`put(J6="x")`: set cells on the factors sheet."""
    return lambda w: {**w, **{(FACTORS, int(ref[1:]), ref[0]): v for ref, v in changes.items()}}


def without_sheet(name):
    return lambda w: {k: v for k, v in w.items() if k[0] != name}


def only_header(w):
    return {k: v for k, v in w.items() if not (k[0] == FACTORS and k[1] > 6)}


@pytest.mark.parametrize("label, cells, text", [
    ("Year:", [(5, "D"), (21, "B")], "2025"),
    ("Version:", [(6, "D"), (22, "B")], "1"),
], ids=["year", "version"])
def test_a_front_page_number_stored_as_text_is_refused(make, label, cells, text):
    """Both copies agree, so only the check that it is a number can refuse them."""
    written = {**synthetic.cells(), **{(FRONT, row, column): text for row, column in cells}}
    path = make(written)
    with pytest.raises(parsing.SourceError, match=f"`{label}` labels do not agree on one number"):
        parsing.parse_release(melt(path))


@pytest.mark.parametrize("change, message", [
    (without_sheet(FACTORS), "expected `Front page`"),
    (without_sheet(FRONT), "expected `Front page`"),
    (drop(*[(FACTORS, r, c) for r, c in
            [(k[1], k[2]) for k in synthetic.cells() if k[0] == FACTORS]]), "expected `Front"),
    (drop((FACTORS, 6, "A")), "0 `ID` headers"),
    (drop((FACTORS, 6, "H")), "missing headers \\['UOM'\\]"),
    (drop((FACTORS, 6, "J")), "value headers \\[\\]"),
    (put(A6="Ref", K6="ID"), "0 `ID` headers"),
    (put(K6="Scope"), "two columns are headed 'Scope'"),
    (put(A20="ID"), "2 `ID` headers"),
    (put(K6="GHG Conversion Factor 2024"), "value headers \\['GHG.*2025', 'GHG.*2024'\\]"),
    (put(J6="GHG Conversion Factor 2024"), "`Year:` says 2025"),
    (drop((FRONT, 21, "A")), "1 `Year:` labels"),
    (drop((FRONT, 22, "A")), "1 `Version:` labels"),
    (lambda w: {**w, (FRONT, 22, "B"): 2}, "`Version:` labels do not agree"),
    (only_header, "no factor rows"),
    (drop(*[(FACTORS, r, "A") for r in range(7, 11)]), "no factor rows"),
    (lambda w: {**only_header(w), (FACTORS, 7, "A"): "END"}, "no factor rows"),
], ids=["no factors sheet", "no front page", "empty factors sheet", "no ID header",
        "no UOM header", "no value header", "ID not in column A", "two columns alike",
        "two ID rows", "two value headers", "header year differs", "one Year label",
        "one Version label", "Version labels differ", "no factor rows", "no IDs at all",
        "only END"])
def test_a_misshapen_workbook_is_refused(make, change, message):
    path = make(change(synthetic.cells()))
    with pytest.raises(parsing.SourceError, match=message):
        parsing.parse_release(melt(path))
