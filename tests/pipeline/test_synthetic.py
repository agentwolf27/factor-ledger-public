"""The pipeline's parsing on generated workbooks: no workspace, no login, no spreadsheets.

Expected values come from what `synthetic` wrote and from the oracle's own read, never from the
pipeline. This says nothing about the Spark code or the real files; those stay with
`test_against_oracle.py` and `scripts/verify.py`.
"""

import datetime as dt
import io
import zipfile
from collections.abc import Callable
from types import SimpleNamespace

import openpyxl
import pytest

from scripts import verify
from src.checks.compare import compare_keyed
from src.checks.oracle import BadRow, Workbook, sha256_of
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
], ids=["plain", "shared", "array", "cached empty text", "other sheet", "utf-16", "bare tag",
        "prefixed", "non-ascii prefix", "sheet stored elsewhere", "array rest unsaved",
        "array rest empty", "array past the cells", "data table rest unsaved",
        "linked", "linked array rest", "array second column", "array leaving out its own cell",
        "sheets named alike"])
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
], ids=["no factors sheet", "no front page", "empty factors sheet", "no ID header",
        "no UOM header", "no value header", "ID not in column A", "two columns alike",
        "two ID rows", "two value headers", "header year differs", "one Year label",
        "one Version label", "Version labels differ", "no factor rows"])
def test_a_misshapen_workbook_is_refused(make, change, message):
    path = make(change(synthetic.cells()))
    with pytest.raises(parsing.SourceError, match=message):
        parsing.parse_release(melt(path))
