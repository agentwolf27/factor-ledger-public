"""The expectations, run without a workspace. sqlite evaluates the same SQL conditions."""

import json
import sqlite3

import pytest

from scripts import verify
from src.pipeline import parsing


def broken_rules(row: dict) -> list[str]:
    db = sqlite3.connect(":memory:")
    columns = ", ".join(f":{k} AS {k}" for k in ("id", "cell_state", "uom", "ghg_unit"))
    return [
        name for name, condition in parsing.RULES.items()
        if db.execute(f"SELECT {condition} FROM (SELECT {columns})", row).fetchone()[0] != 1
    ]


def test_fixture_breaks_exactly_the_rules_it_says():
    records = json.loads(parsing.FIXTURE.read_text())["rows"]
    parsed = parsing.parse_release(parsing.fixture_cells())
    assert len(records) == len(parsed) == 10
    expected = [[r["breaks"]] if r["breaks"] else [] for r in records]
    assert [broken_rules(p) for p in parsed] == expected
    assert sum(1 for e in expected if e) == 3


def test_each_rule_catches_its_own_field_and_there_are_no_others():
    """The fixture has no row without a GHG unit, so losing that rule would not show there."""
    good = {"id": "a", "cell_state": "number", "uom": "kWh", "ghg_unit": "kg CO2e"}
    fields = {"id_present": "id", "value_is_number_or_blank": "cell_state",
              "uom_present": "uom", "ghg_unit_present": "ghg_unit"}
    assert broken_rules(good) == []
    assert {name: broken_rules({**good, field: None}) for name, field in fields.items()} == {
        name: [name] for name in fields}
    assert set(parsing.RULES) == set(fields)


@pytest.mark.parametrize("text", ["", "  ", "\t", "\r\n", "\u00a0", " \n\u00a0\t", "#NULL!",
                                  "#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#N/A",
                                  "#GETTING_DATA", " #N/A "], ids=repr)
def test_empty_text_or_an_error_is_not_an_id_or_unit(text):
    """Excel leaves an empty text behind when a formula's empty result is pasted as a value."""
    good = {"id": "a", "cell_state": "number", "uom": "kWh", "ghg_unit": "kg CO2e"}
    fields = {"id_present": "id", "uom_present": "uom", "ghg_unit_present": "ghg_unit"}
    assert {name: broken_rules({**good, field: text}) for name, field in fields.items()} == {
        name: [name] for name in fields}
    for kept in (" kWh ", "N/A", "#1", "0"):      # odd, but the publisher's own words
        assert broken_rules({**good, **dict.fromkeys(fields.values(), kept)}) == []


def test_expectations_builders_agree_on_the_fixture():
    import json

    records = json.loads(parsing.FIXTURE.read_text())["rows"]
    parsed = parsing.parse_release(parsing.fixture_cells())
    bad = {n for n, r in enumerate(records) if r["breaks"]}
    verify.COMPARISONS["expectations"](
        verify.expectations_expected(records),
        verify.expectations_actual(
            parsed,
            [p for n, p in enumerate(parsed) if n not in bad],
            [{"row": parsed[n]["row"], "rules": records[n]["breaks"]} for n in bad],
        ),
    )


def test_a_text_zero_is_neither_zero_nor_blank():
    bad = parsing.parse_release(parsing.fixture_cells())[3]
    assert (bad["value"], bad["cell_state"], bad["value_type"], bad["value_text"]) == (
        None, None, "text", "0")


def test_a_rule_never_comes_out_null():
    """A null condition would be neither kept nor quarantined: the row would vanish."""
    db = sqlite3.connect(":memory:")
    for condition in parsing.RULES.values():
        got = db.execute(f"SELECT {condition} FROM (SELECT NULL AS id, NULL AS cell_state, "
                         "NULL AS uom, NULL AS ghg_unit)").fetchone()[0]
        assert got == 0


def _relabel(cells, label, value):
    cells = [dict(c) for c in cells]
    at = next(c for c in cells if c["value"] == label)
    beside = chr(ord(at["column"]) + 1)
    next(c for c in cells if c["sheet"] == at["sheet"] and c["row"] == at["row"]
         and c["column"] == beside)["value"] = value
    return cells


def test_disagreeing_labels_fail():
    for label in ("Version:", "Year:"):
        with pytest.raises(parsing.SourceError):
            parsing.parse_release(_relabel(parsing.fixture_cells(), label, "7"))


def test_release_number_refuses_what_it_cannot_hold():
    assert parsing.release_number(2025, "1") == 2025010
    assert parsing.release_number(2026, "1.2") == 2026012
    for version in ("1.25", "100", "-1"):
        with pytest.raises(parsing.SourceError):
            parsing.release_number(2026, version)
