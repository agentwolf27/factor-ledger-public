#!/usr/bin/env python3
"""Run src/pipeline/ledger.py, unchanged, on local Spark and check its tables.

    python scripts/local_pipeline.py synthetic   # generated workbooks, with bad rows (CI)
    python scripts/local_pipeline.py real        # both DESNZ workbooks; needs data/raw/

Needs Java 17 or later and `pyspark`. It uses no workspace and no login.

The steps: refresh twice, and the second must read no file and add no cells; add a file that is
not a workbook, and that refresh must fail and add none; put the second release in its place, and
only its cells may arrive. Then verify.py's own bronze, silver and fixture checks run against the
local tables. Every parsed row must be in exactly one of silver and quarantine with its fields
unchanged. Every field of a quarantined row must be what the workbook was given. The tables made
from the workbooks must name the file each row came from. Silver must have exactly its columns
and types, and each table must be declared as the kind it is (stream, view or table).

What is replaced around ledger.py's source:
- `cloudFiles` (Auto Loader): Spark's own `binaryFile` stream. ledger.py must ask for exactly
  that format and option.
- `pyspark.pipelines`: `Recorder` below. It keeps the functions and writes their tables in file
  order. `expect_all_or_drop` keeps the rows where every rule is true.
- `VOLUME`: a temporary folder.
What is replaced around verify.py: `sql` runs on local Spark and returns strings, as the SQL API
does; `fresh_updates` and `is_tracked` do nothing, because there are no pipeline updates here and
git is not the subject. In synthetic mode the workbooks and their counts are the generated ones.

What this does NOT prove: Auto Loader, Free Edition, serverless, the volume, Delta tables, the
settings in pipeline.json, the table comments, or how Databricks applies an expectation. That a
row with a null rule is dropped is assumed here.
Only `python scripts/verify.py` against the workspace shows those.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import verify                                    # noqa: E402
from src.checks.compare import Mismatch, compare_keyed        # noqa: E402
from src.checks.oracle import Workbook, sha256_of             # noqa: E402

LEDGER = ROOT / "src/pipeline/ledger.py"
SCHEMA = "workspace.factor_ledger."
BINARY_FILE = "path STRING, modificationTime TIMESTAMP, length LONG, content BINARY"
MADE = [("stream", "bronze_cells"), ("view", "parsed_factors"), ("table", "silver_factors"),
        ("table", "silver_quarantine"), ("table", "fixture_parsed"), ("table", "fixture_silver"),
        ("table", "fixture_quarantine")]
TABLES = [name for _, name in MADE]
NOT_IN_BOTH = ("failed_rules", "value_type", "value_text")    # `check_types`: not in silver
SILVER_TYPES = {column: "string" for column in ("sha256", "file", *verify.SILVER_COLUMNS)}
SILVER_TYPES.update({"release": "int", "value": "double", "row": "int"})


class Recorder:
    """Stands in for `pyspark.pipelines`. A decorator it does not have is an AttributeError."""

    def __init__(self):
        self.made = []                                        # (kind, name, function)

    def _keep(self, kind, name):
        def keep(function):
            self.made.append((kind, name, function))
            return function
        return keep

    def table(self, *, name, comment=None):
        return self._keep("stream", name)

    def temporary_view(self, *, name):
        return self._keep("view", name)

    def materialized_view(self, *, name, comment=None):
        return self._keep("table", name)

    def expect_all_or_drop(self, rules):
        every = " AND ".join(f"({condition})" for condition in rules.values())
        return lambda function: lambda: function().where(every)


class Stream:
    """`spark.readStream` with Auto Loader swapped for Spark's own binaryFile stream."""

    def __init__(self, reader):
        self.reader, self.asked = reader, set()

    def format(self, name):
        if name != "cloudFiles":
            raise verify.CheckFailed(f"ledger.py streams {name!r}, expected 'cloudFiles'")
        self.asked.add("format")
        return self

    def option(self, key, value):
        if (key, value) != ("cloudFiles.format", "binaryFile"):
            raise verify.CheckFailed(f"no local stand-in for the option {key} = {value!r}")
        self.asked.add(key)
        return self

    def load(self, path):
        """Auto Loader has no default for either, so a stream that left one out must fail here."""
        if self.asked != {"format", "cloudFiles.format"}:
            raise verify.CheckFailed(f"ledger.py's stream set only {sorted(self.asked)}")
        return self.reader.format("binaryFile").schema(BINARY_FILE).load(path)


class LocalSpark:
    """The session, except for `readStream`."""

    def __init__(self, spark):
        self._spark = spark

    def __getattr__(self, name):
        return getattr(self._spark, name)

    @property
    def readStream(self):
        return Stream(self._spark.readStream)


def session(work: Path):
    from pyspark.sql import SparkSession

    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    spark = (SparkSession.builder.master("local[2]").appName("factor-ledger-local")
             .config("spark.driver.memory", "1g")
             .config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "2")
             .config("spark.sql.warehouse.dir", str(work / "warehouse"))
             .getOrCreate())
    spark.sparkContext.setLogLevel("OFF")                     # a refresh here fails on purpose
    return spark


class LocalPipeline:
    def __init__(self, spark, work: Path):
        import pyspark

        self.spark, self.checkpoint = spark, work / "checkpoint"
        self.volume = work / "volume"
        self.volume.mkdir()
        spark.conf.set("ledger.root", str(LEDGER.parent))
        recorder = Recorder()
        ledger: dict[str, Any] = {"__name__": "ledger"}
        with patch.object(pyspark, "pipelines", recorder, create=True):
            exec(compile(LEDGER.read_text(encoding="utf-8"), str(LEDGER), "exec"), ledger)
        ledger.update(spark=LocalSpark(spark), VOLUME=str(self.volume))   # read at call time
        self.made = recorder.made
        made = [(kind, name) for kind, name, _ in self.made]
        if made != MADE:
            raise verify.CheckFailed(f"ledger.py makes {made}, expected {MADE}")

    def cells(self) -> int:
        if not self.spark.catalog.tableExists("bronze_cells"):
            return 0
        self.spark.catalog.refreshTable("bronze_cells")
        return self.spark.read.table("bronze_cells").count()

    def refresh(self) -> int:
        """One pipeline update. Returns the number of cells it added to bronze.

        Each batch is appended here, not by Spark's own file sink: that one skips a batch number it
        has already written, so a refresh that forgot its checkpoint would seem to add nothing.
        """
        before = self.cells()
        for kind, name, function in self.made:
            frame = function()
            if kind == "stream":
                def append(batch, _, table=name):
                    batch.write.mode("append").saveAsTable(table)

                (frame.writeStream.option("checkpointLocation", str(self.checkpoint))
                 .trigger(availableNow=True).foreachBatch(append).start().awaitTermination())
                self.spark.catalog.refreshTable(name)
            elif kind == "view":
                frame.createOrReplaceTempView(name)
            else:
                frame.write.mode("overwrite").saveAsTable(name)
        return self.cells() - before

    def sql(self, statement: str) -> list[dict]:
        """verify.py's own statement on the local tables, every value a string or null."""
        frame = self.spark.sql(statement.replace(SCHEMA, ""))
        texts = frame.selectExpr(*[f"CAST(`{c}` AS STRING) AS `{c}`" for c in frame.columns])
        return [row.asDict() for row in texts.collect()]


# ---------------------------------------------------------------- the steps
def check_added(step: str, expected: int, actual: int) -> None:
    print(f"  {step}: expected {expected} new cells, got {actual}")
    if expected != actual:
        raise verify.CheckFailed(f"{step}: {actual} new cells, expected {expected}")


def refresh_in_steps(pipeline: LocalPipeline, first: Path, second: Path) -> None:
    from pyspark.errors import StreamingQueryException

    shutil.copy(first, pipeline.volume)
    check_added("refresh 1, one file", len(Workbook(first).cells()), pipeline.refresh())
    check_added("refresh 2, nothing new", 0, pipeline.refresh())

    before = pipeline.cells()
    (pipeline.volume / second.name).write_bytes(b"not a workbook")
    try:
        pipeline.refresh()
    except StreamingQueryException as error:
        if "BadZipFile" not in str(error):
            raise
    else:
        raise verify.CheckFailed("a file that is not a workbook did not fail the refresh")
    check_added("refresh 3, a broken file, refused", 0, pipeline.cells() - before)

    shutil.copy(second, pipeline.volume)
    check_added("refresh 4, a second file in its place", len(Workbook(second).cells()),
                pipeline.refresh())


def check_with(pipeline: LocalPipeline, check, **replaced) -> None:
    """One of verify.py's checks, whole, with the local tables behind its `sql`."""
    with patch.multiple(verify, sql=pipeline.sql, fresh_updates=lambda needed: None,
                        is_tracked=lambda path: True, **replaced):
        check()


def check_quarantine(pipeline: LocalPipeline, expected: dict) -> None:
    """`expected`: (sha256, row, column) -> the text of every field, but not the file's path."""
    compare_keyed("quarantined rows", expected, verify.unique("quarantine", (
        ((r["sha256"], int(r["row"]), column), value)
        for r in pipeline.sql("SELECT * FROM silver_quarantine")
        for column, value in r.items() if column not in ("sha256", "file"))))


def check_nothing_lost(pipeline: LocalPipeline) -> None:
    """Every parsed row is in silver or quarantine, in only one of them, with the same fields."""
    def fields(*tables):
        return verify.unique(" and ".join(tables), (
            ((r["sha256"], int(r["row"]), column), value) for table in tables
            for r in pipeline.sql(f"SELECT * FROM {table}")
            for column, value in r.items() if column not in NOT_IN_BOTH))

    for parsed, *kept in (TABLES[1:4], TABLES[4:]):
        compare_keyed(f"{parsed} against {' and '.join(kept)}", fields(parsed), fields(*kept))


def check_files(pipeline: LocalPipeline) -> None:
    """Each table names, for every hash it holds, the one file in the volume with that hash."""
    held = {sha256_of(path): path.name for path in pipeline.volume.iterdir()}
    for table in TABLES[:4]:
        rows = pipeline.sql(f"SELECT DISTINCT sha256, file FROM {table}")
        named = verify.unique(table, ((r["sha256"], Path(r["file"] or "").name) for r in rows))
        expected = {key: held[key] for key in held if table != "silver_quarantine" or key in named}
        compare_keyed(f"{table} file names", expected, named)


def check_types(pipeline: LocalPipeline) -> None:
    """Silver's columns, none missing or added, and their types, which `sql` turns into text."""
    for table in ("silver_factors", "fixture_silver"):
        compare_keyed(f"{table} types", SILVER_TYPES,
                      dict(pipeline.spark.read.table(table).dtypes))


# ---------------------------------------------------------------- the two modes
BAD_ROWS: dict[int, list] = {                                 # after the four good rows
    11: ["1_100_1000_15_5", "Scope 1", "Fuels", None, None, None, None, "kWh", "kg CO2e", "0"],
    12: [None, "Scope 1", "Fuels", None, None, None, None, "kWh", "kg CO2e", 2.5],
    13: ["1_100_1000_15_7", "Scope 1", "Fuels", None, None, None, None, None, "kg CO2e", "n/a"],
    14: ["1_100_1000_15_8", "Scope 1", "Fuels", None, None, None, None, "kWh", None, 1.5],
}
QUARANTINED = {                                               # rules, value type, text, number
    11: ("[value_is_number_or_blank]", "text", "0", None),
    12: ("[id_present]", "number", "2.5", "2.5"),
    13: ("[value_is_number_or_blank, uom_present]", "text", "n/a", None),
    14: ("[ghg_unit_present]", "number", "1.5", "1.5"),
}
DESCRIBED = ("id", "scope", "level_1", "level_2", "level_3", "level_4", "column_text", "uom",
             "ghg_unit")                                      # columns A to I of a bad row


def quarantined_fields(row: int) -> dict:
    """Every field of one bad row, written out from BAD_ROWS and not from the parser."""
    rules, value_type, value_text, value = QUARANTINED[row]
    return {
        **dict(zip(DESCRIBED, BAD_ROWS[row])), "failed_rules": rules, "value_type": value_type,
        "value_text": value_text, "value": value, "cell_state": "number" if value else None,
        "publisher": "DESNZ", "release": "2025010", "gas": None, "gwp_basis": None,
        "sheet": "Factors by Category", "row": str(row), "value_column": "J",
    }


class Synthetic:
    """2025 v1 with four bad rows, a blank and a real 0; 2026 v1.2 with its title rows moved."""

    def __init__(self, folder: Path):
        from tests.pipeline import synthetic as s

        good = s.cells(end=False)
        bad = {(s.FACTORS, row, "ABCDEFGHIJ"[n]): value for row, values in BAD_ROWS.items()
               for n, value in enumerate(values) if value is not None}
        moved = {key: "GHG Conversion Factor 2026" if value == s.HEADER[-1] else value
                 for key, value in s.cells(9, [0, 9, 7, 8, 6, 5, 4, 3, 2, 1]).items()}
        moved.update({(s.FRONT, 5, "D"): 2026, (s.FRONT, 21, "B"): 2026,
                      (s.FRONT, 6, "D"): 1.2, (s.FRONT, 22, "B"): 1.2})
        written = {2025010: {**good, **bad}, 2026012: moved}
        self.first, self.second = (s.build(folder / f"{release}.xlsx", cells)
                                   for release, cells in written.items())
        # the oracle refuses a workbook with a text value, so for silver it reads the good rows
        clean = s.build(folder / "good-rows-only.xlsx", good)
        rows = [SimpleNamespace(name=p.name, sha256=sha256_of(p), release=release)
                for p, release in zip((self.first, self.second), written)]
        self.quarantined = {(rows[0].sha256, row, column): value for row in BAD_ROWS
                            for column, value in quarantined_fields(row).items()}
        self.bronze = {
            "oracle_workbooks": lambda: list(zip(rows, map(Workbook, (self.first, self.second)))),
            "CELLS_PER_RELEASE": {release: len(cells) for release, cells in written.items()},
        }
        self.silver = {
            "oracle_workbooks": lambda: list(zip(rows, map(Workbook, (clean, self.second)))),
            "FACTORS_PER_RELEASE": len(s.ROWS),
        }


class Real:
    """Both DESNZ files, checked against the manifest. Neither holds a bad row."""

    def __init__(self, folder: Path):
        (_, first), (_, second) = verify.oracle_workbooks()
        self.first, self.second = first.path, second.path
        self.quarantined: dict = {}
        self.bronze: dict = {}
        self.silver: dict = {}


def check_tables(pipeline: LocalPipeline, source) -> None:
    check_with(pipeline, verify.check_bronze_counts, **source.bronze)
    check_with(pipeline, verify.check_silver_provenance, **source.silver)
    check_with(pipeline, verify.check_expectations)
    check_quarantine(pipeline, source.quarantined)
    check_nothing_lost(pipeline)
    check_files(pipeline)
    check_types(pipeline)


MODES: dict[str, Any] = {"synthetic": Synthetic, "real": Real}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=sorted(MODES))
    mode = parser.parse_args(argv).mode
    print(f"local pipeline, {mode}:")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        spark = None
        try:
            source = MODES[mode](work)
            spark = session(work)
            pipeline = LocalPipeline(spark, work)
            refresh_in_steps(pipeline, source.first, source.second)
            check_tables(pipeline, source)
        except (verify.CheckFailed, Mismatch) as failure:
            print(f"\nFAILED {mode}: {failure}")
            return 1
        except Exception as unexpected:                       # nothing is skipped, ever
            print(f"\nFAILED {mode}: unexpected {type(unexpected).__name__}: {unexpected}")
            return 1
        finally:
            if spark:
                spark.stop()
    print(f"PASSED {mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
