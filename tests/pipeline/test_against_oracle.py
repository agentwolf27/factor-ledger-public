"""The pipeline's own functions against the oracle, on the real spreadsheets, without Spark.

It uses verify.py's builders, so it proves the parsing and the comparison. It does not prove the
Spark code, or anything about the workspace: that is `verify.py bronze-counts` and
`silver-provenance`. `data/raw/` is not in git, so a fresh clone skips this file.
"""

import pytest

from scripts import verify
from src.checks.compare import Mismatch
from src.checks.oracle import Workbook, load_manifest
from src.pipeline import parsing

ROWS = load_manifest(verify.ROOT)


def as_sql(rows):
    """The SQL API returns every value as a string, or null."""
    return [{k: None if v is None else str(v) for k, v in r.items()} for r in rows]


@pytest.fixture(scope="module", params=ROWS, ids=lambda r: str(r.release))
def release(request):
    row = request.param
    path = verify.ROOT / row.path
    if not path.exists():
        pytest.skip(f"{row.path} is not on this machine")
    return row, Workbook(path, row.sha256), parsing.melt(path.read_bytes())


def test_bronze(release):
    row, book, cells = release
    expected = verify.bronze_expected(row.sha256, book)
    assert len(expected) == verify.CELLS_PER_RELEASE[row.release]
    verify.COMPARISONS["bronze-counts"](expected, verify.bronze_actual(row.sha256, as_sql(cells)))


def test_silver(release):
    row, book, cells = release
    parsed = parsing.parse_release(cells)
    assert len(parsed) == verify.FACTORS_PER_RELEASE
    assert all(p["cell_state"] in ("number", "blank") for p in parsed)
    expected = verify.silver_expected(row, book)
    verify.COMPARISONS["silver-provenance"](
        expected, verify.silver_actual(row.sha256, as_sql(parsed)))

    blank = next(p for p in parsed if p["cell_state"] == "blank")
    for wrong in (0.0, "0"):                      # the CarbonWise bug, on a real row
        with pytest.raises(Mismatch):
            verify.COMPARISONS["silver-provenance"](expected, verify.silver_actual(
                row.sha256, as_sql([{**p, "value": wrong} if p is blank else p for p in parsed])))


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
