"""One wrong row in what a table returns must fail its check, and the failure must name it.

`test_known_bad.py` feeds the comparisons three generic rows, so a broken builder passes there.
Here the rows start as what `synthetic` wrote in a workbook, or as literals. They take the shape
the SQL API returns (every value a string or null, a DOUBLE in Java's spelling), one is altered,
and they go through verify.py's own builders. Expected values come from the oracle reading the
saved workbook. No workspace is used, so nothing here shows what a real table holds.
"""

import datetime as dt
import hashlib
import json
import math
from types import SimpleNamespace

import pytest

from scripts import verify
from src.checks.compare import Mismatch
from src.checks.oracle import Workbook, sha256_of
from tests.pipeline import synthetic
from tests.pipeline.synthetic import FACTORS, FRONT

RELEASE = 2025010


def altered(rows: list[dict], where: dict, **change) -> list[dict]:
    """The same rows with one changed. `where` must pick exactly one."""
    hits = [r for r in rows if all(r[k] == v for k, v in where.items())]
    assert len(hits) == 1, f"{where} picks {len(hits)} rows"
    return [{**r, **change} if r is hits[0] else r for r in rows]


def without(rows: list[dict], where: dict) -> list[dict]:
    marked = altered(rows, where, gone=True)
    return [r for r in marked if "gone" not in r]


def fails(check, *lines: str) -> None:
    """The check fails on exactly these counts and keys, not for some other reason."""
    with pytest.raises(Mismatch) as caught:
        check()
    message = str(caught.value).splitlines()
    assert [line.strip() for line in message[1:]] == list(lines[1:])
    assert message[0].endswith(lines[0]), message[0]


@pytest.fixture(scope="module")
def book(tmp_path_factory) -> Workbook:
    folder = tmp_path_factory.mktemp("known_bad")
    return Workbook(synthetic.build(folder / "book.xlsx", synthetic.cells()))


# ---------------------------------------------------------------- bronze
def bronze_sql() -> list[dict]:
    """What `SELECT sheet, row, column, value_type, value` returns for the workbook."""
    def cell(value):
        if isinstance(value, dt.datetime):
            return "datetime", value.isoformat()
        return ("text", value) if isinstance(value, str) else ("number", repr(value))

    out = []
    for (sheet, row, column), value in synthetic.cells().items():
        kind, text = cell(value)
        out.append({"sheet": sheet, "row": str(row), "column": column, "value_type": kind,
                    "value": text})
    return out


def bronze(book, rows):
    verify.COMPARISONS["bronze-counts"](
        verify.bronze_expected(book.sha256, book), verify.bronze_actual(book.sha256, rows))


def at(sheet, row, column) -> dict:
    return {"sheet": sheet, "row": str(row), "column": column}


DIFFERS, MISSING, EXTRA = ("0 missing, 0 extra, 1 differing", "1 missing, 0 extra, 0 differing",
                           "0 missing, 1 extra, 0 differing")
J7, J8, D7 = at(FACTORS, 7, "J"), at(FACTORS, 8, "J"), at(FACTORS, 7, "D")
ULP = math.nextafter(3033.38067, math.inf)


def test_unaltered_bronze_passes(book):
    bronze(book, bronze_sql())


@pytest.mark.parametrize("where, change, expected, actual", [
    (J7, {"value_type": "text"}, "3033.38067", "'3033.38067'"),
    (J8, {"value_type": "text"}, "0", "'0'"),
    (J7, {"value": repr(ULP)}, "3033.38067", repr(ULP)),
    (J7, {"value": None}, "3033.38067", "('number', None)"),
    (D7, {"value_type": "number"}, "'Gaseous fuels'", "('number', 'Gaseous fuels')"),
    (D7, {"value_type": "datetime"}, "'Gaseous fuels'", "('datetime', 'Gaseous fuels')"),
    (D7, {"value_type": None}, "'Gaseous fuels'", "(None, 'Gaseous fuels')"),
    (D7, {"value": "Gaseous fuels "}, "'Gaseous fuels'", "'Gaseous fuels '"),
    (at(FRONT, 17, "B"), {"value_type": "text"},
     "('datetime', '2025-06-10T13:45:00')", "'2025-06-10T13:45:00'"),
    (at(FRONT, 17, "B"), {"value": "2025-06-10T13:45:00+00:00"},
     "('datetime', '2025-06-10T13:45:00')", "('datetime', '2025-06-10T13:45:00+00:00')"),
], ids=["number typed as text", "zero typed as text", "one ulp off", "number with no value",
        "text typed as number", "text typed as datetime", "text with no type", "text padded",
        "datetime typed as text", "datetime given a zone"])
def test_a_wrong_bronze_cell_is_named(book, where, change, expected, actual):
    key = (book.sha256, where["sheet"], int(where["row"]), where["column"])
    fails(lambda: bronze(book, altered(bronze_sql(), where, **change)),
          DIFFERS, f"key {key!r}: expected {expected}, actual {actual}")


@pytest.mark.parametrize("cell, kind, text, actual", [
    ("0", "number", "0", "0.0"),
    (True, "text", "True", "'True'"),
], ids=["text zero typed as number", "boolean typed as text"])
def test_a_wrong_type_on_an_unusual_cell_is_named(tmp_path, cell, kind, text, actual):
    """Neither value is in the well-formed workbook, so this one holds it in the value column."""
    right = "text" if isinstance(cell, str) else "boolean"
    path = synthetic.build(tmp_path / "odd.xlsx", {**synthetic.cells(), (FACTORS, 7, "J"): cell})
    odd = Workbook(path)
    rows = altered(bronze_sql(), J7, value_type=right, value=text)
    bronze(odd, rows)
    expected = "'0'" if right == "text" else "('boolean', 'True')"
    fails(lambda: bronze(odd, altered(rows, J7, value_type=kind)), DIFFERS,
          f"key {(odd.sha256, FACTORS, 7, 'J')!r}: expected {expected}, actual {actual}")


@pytest.mark.parametrize("kind, value, actual", [
    ("text", "", "''"), ("number", "0", "0.0"), ("blank", None, "('blank', None)"),
])
def test_a_blank_emitted_as_a_cell_is_named(book, kind, value, actual):
    blank = {**at(FACTORS, 9, "J"), "value_type": kind, "value": value}
    fails(lambda: bronze(book, [*bronze_sql(), blank]), EXTRA,
          f"unexpected key {(book.sha256, FACTORS, 9, 'J')!r} (actual {actual})")


def test_a_cell_in_the_wrong_column_is_named_twice(book):
    fails(lambda: bronze(book, altered(bronze_sql(), J7, column="K")),
          "1 missing, 1 extra, 0 differing",
          f"missing key {(book.sha256, FACTORS, 7, 'J')!r} (expected 3033.38067)",
          f"unexpected key {(book.sha256, FACTORS, 7, 'K')!r} (actual 3033.38067)")


def test_a_missing_bronze_cell_is_named(book):
    fails(lambda: bronze(book, without(bronze_sql(), J8)), MISSING,
          f"missing key {(book.sha256, FACTORS, 8, 'J')!r} (expected 0)")


def test_a_duplicate_bronze_cell_is_named(book):
    rows = bronze_sql()
    with pytest.raises(verify.CheckFailed) as caught:
        bronze(book, [*rows, next(r for r in rows if r.items() >= J7.items())])
    assert str(caught.value) == f"bronze: duplicate key {(book.sha256, FACTORS, 7, 'J')!r}"


@pytest.mark.parametrize("held", [["a", "b", "c"], ["a"], ["a", "b", None], []],
                         ids=["foreign", "missing", "null", "empty table"])
def test_only_the_manifest_files_may_be_in_a_table(monkeypatch, held):
    books = [(SimpleNamespace(sha256=s), None) for s in "ab"]
    asked = []

    def answer(rows):
        return lambda statement: asked.append(statement) or [{"sha256": s} for s in rows]

    monkeypatch.setattr(verify, "sql", answer(["b", "a"]))
    verify.only_manifest_files(verify.BRONZE, books)
    monkeypatch.setattr(verify, "sql", answer(held))
    with pytest.raises(verify.CheckFailed) as caught:
        verify.only_manifest_files(verify.BRONZE, books)
    assert str(sorted(map(str, held))) in str(caught.value)
    assert all(verify.BRONZE in statement for statement in asked)


# ---------------------------------------------------------------- silver
def silver_sql() -> list[dict]:
    """What the silver query returns: the written rows, read off by position."""
    names = ("id", "scope", "level_1", "level_2", "level_3", "level_4", "column_text", "uom",
             "ghg_unit")
    return [{
        **dict(zip(names, written)),
        "value": None if written[-1] is None else str(float(written[-1])),
        "cell_state": "blank" if written[-1] is None else "number",
        "release": str(RELEASE), "publisher": "DESNZ", "gas": None, "gwp_basis": None,
        "sheet": FACTORS, "row": str(number), "value_column": "J",
    } for number, written in enumerate(synthetic.ROWS, start=synthetic.HEADER_ROW + 1)]


def silver(book, rows):
    source = SimpleNamespace(sha256=book.sha256, release=RELEASE)
    verify.COMPARISONS["silver-provenance"](
        verify.silver_expected(source, book), verify.silver_actual(book.sha256, rows))


def test_unaltered_silver_passes(book):
    silver(book, silver_sql())


@pytest.mark.parametrize("row, field, wrong, expected, actual", [
    (9, "value", "0.0", "null", "0.0"),
    (9, "value", "", "null", "''"),
    (8, "value", None, "0.0", "null"),
    (7, "value", repr(ULP), "3033.38067", repr(ULP)),
    (8, "value", "3033.38067", "0.0", "3033.38067"),
    (7, "level_4", "", "null", "''"),
    (9, "level_2", "padded", "'  padded  '", "'padded'"),
    (10, "column_text", "leading", "' leading'", "'leading'"),
    (9, "cell_state", "number", "'blank'", "'number'"),
    (8, "cell_state", "blank", "'number'", "'blank'"),
    (7, "cell_state", None, "'number'", "null"),
    (7, "release", "2026012", "2025010", "2026012"),
    (7, "release", None, "2025010", "null"),
    (7, "publisher", "", "'DESNZ'", "''"),
    (7, "publisher", None, "'DESNZ'", "null"),
    (8, "ghg_unit", "kg CO2e", "'kg CO₂e'", "'kg CO2e'"),
    (7, "gas", "CO2", "null", "'CO2'"),
], ids=["blank to 0", "blank to empty text", "0 to blank", "one ulp off", "value of the row above",
        "null description to empty text", "description stripped", "leading space stripped",
        "blank called number", "number called blank", "no cell state", "wrong release",
        "no release", "publisher empty", "publisher null", "subscript lost", "gas made up"])
def test_a_wrong_silver_field_is_named(book, row, field, wrong, expected, actual):
    key = (book.sha256, FACTORS, row, "J", field)
    fails(lambda: silver(book, altered(silver_sql(), {"row": str(row)}, **{field: wrong})),
          DIFFERS, f"key {key!r}: expected {expected}, actual {actual}")


@pytest.mark.parametrize("field", verify.SILVER_COLUMNS)
def test_every_selected_silver_column_is_compared(book, field):
    """A column the builders left out would let any value through."""
    wrong = "99" if field in ("row", "release", "value") else "wrong"
    with pytest.raises(Mismatch):
        silver(book, altered(silver_sql(), {"row": "7"}, **{field: wrong}))


def test_a_duplicate_silver_row_is_named(book):
    with pytest.raises(verify.CheckFailed) as caught:
        silver(book, [*silver_sql(), silver_sql()[2]])
    assert str(caught.value) == (
        f"silver: duplicate key {(book.sha256, FACTORS, 9, 'J', 'value')!r}")


def test_a_missing_silver_row_is_named(book):
    with pytest.raises(Mismatch, match=r"15 missing, 0 extra, 0 differing") as caught:
        silver(book, without(silver_sql(), {"row": "9"}))
    assert f"missing key {(book.sha256, FACTORS, 9, 'J', 'cell_state')!r}" in str(caught.value)


# ---------------------------------------------------------------- expectations
def fixture_sql() -> tuple[list[dict], list[dict], list[dict]]:
    """The three fixture queries, written out by hand from the committed fixture."""
    ids = ["9_1_1_1_1", "9_2_1_1_1", "9_3_1_1_1", "9_4_1_1_1", "9_5_1_1_1", "9_6_1_1_1", None,
           "9_8_1_1_1", "9_9_1_1_1", "9_10_1_1_1"]
    values = {2: "0.5", 3: "0.0", 4: None, 7: "12.0", 9: "1.0E-7", 10: "-0.25", 11: "3.0"}
    rules = {5: "value_is_number_or_blank", 6: "uom_present", 8: "id_present"}
    parsed = [{"row": str(n), "id": key} for n, key in enumerate(ids, start=2)]
    silver = [{"row": str(n), "id": ids[n - 2], "value": v} for n, v in values.items()]
    return parsed, silver, [{"row": str(n), "rules": r} for n, r in rules.items()]


def expectations(parsed, silver, quarantine):
    records = json.loads((verify.ROOT / verify.FIXTURE_JSON).read_text(encoding="utf-8"))["rows"]
    verify.COMPARISONS["expectations"](
        verify.expectations_expected(records),
        verify.expectations_actual(parsed, silver, quarantine))


def test_unaltered_fixture_passes():
    expectations(*fixture_sql())


def test_a_bad_row_in_silver_is_named():
    parsed, silver, quarantine = fixture_sql()
    leaked = [*silver, {"row": "5", "id": "9_4_1_1_1", "value": None}]
    fails(lambda: expectations(parsed, leaked, quarantine), "0 missing, 2 extra, 0 differing",
          "unexpected key ('silver value', 5) (actual null)",
          "unexpected key ('silver', 5) (actual '9_4_1_1_1')")


def test_a_good_row_in_quarantine_is_named():
    parsed, silver, quarantine = fixture_sql()
    more = [*quarantine, {"row": "2", "rules": "uom_present"}]
    fails(lambda: expectations(parsed, silver, more), EXTRA,
          "unexpected key ('quarantine', 2) (actual 'uom_present')")
    fails(lambda: expectations(parsed, without(silver, {"row": "2"}), more),
          "2 missing, 1 extra, 0 differing",
          "missing key ('silver value', 2) (expected 0.5)",
          "missing key ('silver', 2) (expected '9_1_1_1_1')",
          "unexpected key ('quarantine', 2) (actual 'uom_present')")


@pytest.mark.parametrize("rules", ["ghg_unit_present", "uom_present,ghg_unit_present", "", None],
                         ids=["another rule", "one too many", "empty", "null"])
def test_a_wrong_rule_name_is_named(rules):
    parsed, silver, quarantine = fixture_sql()
    actual = "null" if rules is None else repr(rules)
    fails(lambda: expectations(parsed, silver, altered(quarantine, {"row": "6"}, rules=rules)),
          DIFFERS, f"key ('quarantine', 6): expected 'uom_present', actual {actual}")


@pytest.mark.parametrize("row, wrong, expected, actual", [
    ("4", "0.0", "null", "0.0"), ("4", "", "null", "''"), ("3", None, "0", "null"),
    ("9", "1.0E-8", "1e-07", "1e-08"),
], ids=["blank to 0", "blank to empty text", "0 to blank", "wrong value"])
def test_a_wrong_fixture_value_is_named(row, wrong, expected, actual):
    parsed, silver, quarantine = fixture_sql()
    fails(lambda: expectations(parsed, altered(silver, {"row": row}, value=wrong), quarantine),
          DIFFERS, f"key ('silver value', {row}): expected {expected}, actual {actual}")


def test_a_row_lost_from_both_tables_is_named():
    parsed, silver, quarantine = fixture_sql()
    fails(lambda: expectations(parsed, silver, without(quarantine, {"row": "8"})), MISSING,
          "missing key ('quarantine', 8) (expected 'id_present')")
    fails(lambda: expectations(parsed, without(silver, {"row": "4"}), quarantine),
          "2 missing, 0 extra, 0 differing",
          "missing key ('silver value', 4) (expected null)",
          "missing key ('silver', 4) (expected '9_3_1_1_1')")


def test_a_duplicate_fixture_row_is_named():
    parsed, silver, quarantine = fixture_sql()
    with pytest.raises(verify.CheckFailed, match=r"duplicate key \('quarantine', 5\)"):
        expectations(parsed, silver, [*quarantine, quarantine[0]])


# ---------------------------------------------------------------- sources and the first table
VOLUME = "/Volumes/workspace/factor_ledger/raw"
MANIFEST = "data/manifest.csv"


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A folder laid out like the repo, and the manifest rows it holds."""
    def make(files: dict[str, tuple[int, bytes]]):
        lines, hashes = ["path,publisher,release,url,licence,retrieved,sha256,bytes"], []
        for name, (release, content) in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            hashes.append(hashlib.sha256(content).hexdigest())
            lines.append(f"{name},DESNZ,{release},https://assets.example.gov.uk/x,OGL-UK-3.0,"
                         f"2026-09-15,{hashes[-1]},{len(content)}")
        (tmp_path / MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8")
        (tmp_path / "DECISIONS.md").write_text(f"{VOLUME}/ and `{MANIFEST}`", encoding="utf-8")
        (tmp_path / "PROGRESS.md").write_text("\n".join(hashes), encoding="utf-8")
        monkeypatch.setattr(verify, "ROOT", tmp_path)
        monkeypatch.setattr(verify, "is_tracked", lambda path: True)      # no git here

    return make


def volume_cli(volume: dict[str, bytes]):
    """`databricks fs ls` and `fs cp` over a dict of relative path -> bytes."""
    def databricks(*args, parse_json=True):
        assert args[0] == "fs"
        inside = args[2].removeprefix(f"dbfs:{VOLUME}").strip("/")
        if args[1] == "cp":
            with open(args[3], "wb") as local:
                local.write(volume[inside])
            return ""
        prefix = f"{inside}/" if inside else ""
        rest = [p.removeprefix(prefix) for p in volume if p.startswith(prefix)]
        return [{"name": name, "is_directory": name not in rest, "size": 1}
                for name in dict.fromkeys(p.split("/")[0] for p in rest)]

    return databricks


A, B = "data/raw/2025/a.xlsx", "data/raw/2026/b.xlsx"


@pytest.mark.parametrize("volume, lines", [
    ({"a.xlsx": b"one"}, (MISSING, "missing key 'b.xlsx' (expected '{two}')")),
    ({}, ("2 missing, 0 extra, 0 differing", "missing key 'a.xlsx' (expected '{one}')",
          "missing key 'b.xlsx' (expected '{two}')")),
    ({"a.xlsx": b"one", "b.xlsx": b"two", "old/c.xlsx": b"one"},
     (EXTRA, "unexpected key 'old/c.xlsx' (actual '{one}')")),
    ({"a.xlsx": b"one", "b.xlsx": b"one"},
     (DIFFERS, "key 'b.xlsx': expected '{two}', actual '{one}'")),
], ids=["file missing", "empty volume", "extra file in a subfolder", "wrong hash"])
def test_a_wrong_volume_file_is_named(repo, monkeypatch, volume, lines):
    repo({A: (2025010, b"one"), B: (2026012, b"two")})
    monkeypatch.setattr(verify, "databricks", volume_cli({"a.xlsx": b"one", "b.xlsx": b"two"}))
    verify.check_sources()
    monkeypatch.setattr(verify, "databricks", volume_cli(volume))
    hashes = {k: hashlib.sha256(k.encode()).hexdigest() for k in ("one", "two")}
    fails(verify.check_sources, *(line.format(**hashes) for line in lines))


def test_two_manifest_files_with_one_name_are_refused(repo, monkeypatch):
    """The volume is flat, so one would hide the other and a missing file would pass."""
    repo({A: (2025010, b"one"), "data/raw/2026/a.xlsx": (2026012, b"two")})
    monkeypatch.setattr(verify, "databricks", volume_cli({"a.xlsx": b"two"}))
    with pytest.raises(verify.CheckFailed, match="manifest: duplicate key 'a.xlsx'"):
        verify.check_sources()


def first_table(monkeypatch, before: dict, after: dict):
    """Run the whole check, with `sql` answering its four statements."""
    def rows(table):
        return [{"k": k, "v": v} for k, v in table.items()]

    def sql(statement):
        if statement.startswith("DESCRIBE HISTORY"):
            return [{"version": "3", "operation": "UPDATE"}, {"version": "2", "operation": "WRITE"}]
        if statement.startswith("DESCRIBE"):
            return [{"col_name": "ID"}, {"col_name": "GHG_Conversion_Factor_2025"}]
        assert "VERSION AS OF" not in statement or statement.endswith("VERSION AS OF 2")
        return rows(before if "VERSION AS OF 2" in statement else after)

    monkeypatch.setattr(verify, "sql", sql)
    verify.check_first_table()


FIRST = {"1_100_1000_15_1": "3033.38067", "1_100_1000_15_2": "0.0", "1_100_1000_15_3": None,
         "1_100_1000_15_4": "0.13096"}
UPDATED = {**FIRST, "1_100_1000_15_1": "1.0"}


@pytest.fixture
def first(repo, book, monkeypatch):
    repo({A: (RELEASE, book.path.read_bytes())})
    first_table(monkeypatch, FIRST, UPDATED)      # unaltered passes
    return monkeypatch


@pytest.mark.parametrize("key, wrong, expected, actual", [
    ("1_100_1000_15_1", repr(ULP), "3033.38067", repr(ULP)),
    ("1_100_1000_15_3", "0.0", "null", "0.0"),
    ("1_100_1000_15_2", None, "0.0", "null"),
], ids=["one ulp off", "blank to 0", "0 to blank"])
def test_a_wrong_first_table_value_is_named(first, key, wrong, expected, actual):
    fails(lambda: first_table(first, {**FIRST, key: wrong}, UPDATED), DIFFERS,
          f"key '{key}': expected {expected}, actual {actual}")


@pytest.mark.parametrize("after, message", [
    (FIRST, "expected exactly one changed row, found 0"),
    ({**UPDATED, "1_100_1000_15_3": "0.0"}, "expected exactly one changed row, found 2"),
    ({k: v for k, v in UPDATED.items() if v}, "the UPDATE changed the row count: 4 → 3"),
    ({"other" if v is None else k: v for k, v in UPDATED.items()}, "the UPDATE changed the keys"),
], ids=["nothing", "two values", "a row lost", "the key of a blank row"])
def test_an_update_that_did_not_change_one_value_is_refused(first, after, message):
    with pytest.raises(verify.CheckFailed, match=message):
        first_table(first, FIRST, after)
