"""ledger.py's own Spark code on generated workbooks, and the local checks on tables gone wrong.

`scripts/local_pipeline.py` says what is replaced and what this does not prove. Its `real` mode
needs the DESNZ spreadsheets, so it is run by hand and is not a test. Without pyspark this file
skips, which `no_skip` turns into a failure; CI's plain job leaves it out by name.
"""

import os
import subprocess
import sys
from unittest import mock

import pytest

pytest.importorskip("pyspark", reason="needs pyspark and Java; CI's spark job has both")

from scripts import local_pipeline, verify                    # noqa: E402
from src.checks.compare import Mismatch                       # noqa: E402
from src.pipeline import parsing                              # noqa: E402


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    """Both workbooks put through every refresh step, with the Spark session still open."""
    work = tmp_path_factory.mktemp("spark")
    source = local_pipeline.Synthetic(work)
    spark = local_pipeline.session(work)
    pipeline = local_pipeline.LocalPipeline(spark, work)
    local_pipeline.refresh_in_steps(pipeline, source.first, source.second)
    yield pipeline, source
    spark.stop()


@pytest.fixture
def wrong(ran):
    """Put a changed copy in front of a table: Spark finds a temporary view first."""
    pipeline, _ = ran
    changed = []

    def change(table, alter):
        alter(pipeline.spark.read.table(table)).createOrReplaceTempView(table)
        changed.append(table)

    yield change
    for table in changed:
        pipeline.spark.catalog.dropTempView(table)


def files(table):
    return [row.file for row in table.select("file").distinct().collect()]


def test_refreshes_leave_only_the_cells_of_both_workbooks(ran):
    """`refresh_in_steps` checked each step: nothing twice, and a broken file adds nothing."""
    pipeline, source = ran
    held = pipeline.sql("SELECT sha256, count(DISTINCT file) AS files, count(*) AS cells "
                        "FROM bronze_cells GROUP BY sha256")
    books = source.bronze["oracle_workbooks"]()
    assert {r["sha256"]: (r["files"], r["cells"]) for r in held} == {
        row.sha256: ("1", str(source.bronze["CELLS_PER_RELEASE"][row.release]))
        for row, _ in books}


def test_the_tables_agree_with_the_oracle(ran):
    local_pipeline.check_tables(*ran)


def test_blank_zero_and_text_zero_stay_apart(ran):
    pipeline, _ = ran
    silver = pipeline.sql("SELECT `row`, value, cell_state FROM silver_factors "
                          "WHERE release = 2025010 AND `row` IN (8, 9, 11) ORDER BY `row`")
    assert silver == [{"row": "8", "value": "0.0", "cell_state": "number"},
                      {"row": "9", "value": None, "cell_state": "blank"}]
    bad = pipeline.sql("SELECT value, cell_state, value_text FROM silver_quarantine "
                       "WHERE `row` = 11")
    assert bad == [{"value": None, "cell_state": None, "value_text": "0"}]


@pytest.mark.parametrize("table, alter, message", [
    ("bronze_cells", lambda t: t.where("NOT (`row` = 8 AND `column` = 'J')"),
     "bronze cells: 1 missing, 0 extra, 0 differing"),
    ("silver_factors", lambda t: t.fillna({"value": 0.0}),
     "silver fields: 0 missing, 0 extra, 1 differing"),
    ("fixture_silver", lambda t: t.where("value IS NOT NULL"),
     "fixture rows: 2 missing, 0 extra, 0 differing"),
    ("silver_quarantine", lambda t: t.where("`row` <> 12"),
     "quarantined rows: 21 missing, 0 extra, 0 differing"),
    ("silver_quarantine", lambda t: t.replace("kWh", "litres", "uom"),
     "quarantined rows: 0 missing, 0 extra, 3 differing"),
    ("silver_quarantine", lambda t: t.fillna({"value": 0.0}),
     "quarantined rows: 0 missing, 0 extra, 2 differing"),
    ("bronze_cells", lambda t: t.replace({name: "x.xlsx" for name in files(t)}, subset="file"),
     "bronze_cells file names: 0 missing, 0 extra, 2 differing"),
    ("silver_factors", lambda t: t.selectExpr("* EXCEPT (value)", "string(value) AS value"),
     "silver_factors types: 0 missing, 0 extra, 1 differing"),
    ("silver_factors", lambda t: t.selectExpr("*", "'number' AS value_type"),
     "silver_factors types: 0 missing, 1 extra, 0 differing"),
    ("fixture_silver", lambda t: t.selectExpr("*", "'number' AS value_type"),
     "fixture_silver types: 0 missing, 1 extra, 0 differing"),
], ids=["cell lost", "blank to 0", "blank dropped", "bad row vanished", "quarantined unit wrong",
        "quarantined text to 0", "file name wrong", "number stored as text",
        "column that silver should not have", "the same in the fixture"])
def test_a_wrong_table_fails(ran, wrong, table, alter, message):
    wrong(table, alter)
    with pytest.raises(Mismatch, match=message):
        local_pipeline.check_tables(*ran)


def test_a_row_in_neither_or_both_tables_fails(ran, wrong):
    pipeline, _ = ran
    wrong("silver_quarantine", lambda t: t.where("`row` <> 12"))
    with pytest.raises(Mismatch, match="silver_quarantine: 20 missing, 0 extra, 0 differing"):
        local_pipeline.check_nothing_lost(pipeline)
    silver = pipeline.spark.read.table("fixture_silver")
    wrong("fixture_quarantine", lambda t: t.unionByName(silver, allowMissingColumns=True))
    pipeline.spark.catalog.dropTempView("silver_quarantine")
    with pytest.raises(verify.CheckFailed, match="fixture_quarantine: duplicate key"):
        local_pipeline.check_nothing_lost(pipeline)


def test_a_field_that_differs_from_the_parsed_row_fails(ran, wrong):
    wrong("silver_quarantine", lambda t: t.replace("kWh", "litres", "uom"))
    with pytest.raises(Mismatch, match="silver_quarantine: 0 missing, 0 extra, 3 differing"):
        local_pipeline.check_nothing_lost(ran[0])


@pytest.mark.parametrize("name", ["silver_factors", "silver_quarantine"])
def test_a_table_declared_as_a_view_is_refused(ran, monkeypatch, tmp_path, name):
    """Databricks would publish no such table, though a view reads the same here."""
    source = local_pipeline.LEDGER.read_text(encoding="utf-8").splitlines()
    declared = [n for n, line in enumerate(source) if f'view(name="{name}"' in line]
    assert len(declared) == 1
    source[declared[0]] = f'@dp.temporary_view(name="{name}")'
    altered = tmp_path / "ledger.py"
    altered.write_text("\n".join(source), encoding="utf-8")
    monkeypatch.setattr(local_pipeline, "LEDGER", altered)
    monkeypatch.setattr(sys, "path", sys.path[:])
    with pytest.raises(verify.CheckFailed, match=f"ledger.py makes .*'view', '{name}'.*expected"):
        local_pipeline.LocalPipeline(ran[0].spark, tmp_path)


@pytest.mark.parametrize("text", [None, "", "  ", " \t\r\n\u00a0", "#N/A", " #REF! "],
                         ids=repr)
def test_spark_reads_the_present_rules_as_false_for_no_text(ran, text):
    """The other rule tests use sqlite. It must be false, not null, or the row would vanish."""
    pipeline, _ = ran
    columns = "id STRING, cell_state STRING, uom STRING, ghg_unit STRING"
    row = pipeline.spark.createDataFrame([(text, "number", text, text)], columns)
    got = row.selectExpr(*[f"{rule} AS {name}" for name, rule in parsing.RULES.items()])
    assert got.collect()[0].asDict() == {
        "id_present": False, "value_is_number_or_blank": True,
        "uom_present": False, "ghg_unit_present": False}


def test_only_the_listed_substitutions_are_made():
    stream = local_pipeline.Stream(None)
    with pytest.raises(verify.CheckFailed, match="expected 'cloudFiles'"):
        stream.format("json")
    with pytest.raises(verify.CheckFailed, match="no local stand-in for the option pathGlob"):
        stream.format("cloudFiles").option("pathGlobFilter", "*.xlsx")
    with pytest.raises(AttributeError):
        local_pipeline.Recorder().expect


@pytest.mark.parametrize("ask", [
    lambda stream: stream,
    lambda stream: stream.format("cloudFiles"),
    lambda stream: stream.option("cloudFiles.format", "binaryFile"),
], ids=["neither", "no option", "no format"])
def test_a_stream_auto_loader_would_refuse_is_refused(ask):
    with pytest.raises(verify.CheckFailed, match="stream set only"):
        ask(local_pipeline.Stream(None)).load("anywhere")


@pytest.mark.parametrize("broken, code", [(None, 0), ("refresh_in_steps", 1), ("check_tables", 1)])
def test_the_script_passes_only_when_both_halves_do(monkeypatch, capsys, broken, code):
    """Without Spark: `main` must run the refreshes and the table checks, and heed them."""
    def fail(*args):
        raise verify.CheckFailed("told to fail")

    for name in ("session", "LocalPipeline", "refresh_in_steps", "check_tables"):
        monkeypatch.setattr(local_pipeline, name, fail if name == broken else mock.Mock())
    assert local_pipeline.main(["synthetic"]) == code
    assert ("PASSED synthetic" in capsys.readouterr().out) == (code == 0)


def test_the_script_exits_1_when_it_cannot_run(tmp_path):
    result = subprocess.run(
        [sys.executable, "scripts/local_pipeline.py", "synthetic"], cwd=verify.ROOT,
        capture_output=True, text=True,
        env={**os.environ, "JAVA_HOME": str(tmp_path), "PATH": ""})
    assert result.returncode == 1
    assert "FAILED synthetic: unexpected" in result.stdout
