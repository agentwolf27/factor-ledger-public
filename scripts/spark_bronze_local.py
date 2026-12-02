#!/usr/bin/env python3
"""Run the pipeline's own `bronze_cells()` on local Spark, refresh twice, and check every row.

    python scripts/spark_bronze_local.py synthetic   # generated workbook + edge-case text (CI)
    python scripts/spark_bronze_local.py real        # both DESNZ workbooks; needs data/raw, data/cells

Needs `pyspark` and Java, and nothing else: no workspace, no credentials, no quota.

The one substitution: `cloudFiles` (Auto Loader) is Databricks-only, so the stream is read through
Spark's own streaming file source with the same CSV options and schema, and the `cloudFiles.*`
options are dropped. Everything else — the glob, the CSV options, the schema, `_metadata` — is the
file's own code, executed as written. The output goes to a Parquet table with a checkpoint so a
second `availableNow` refresh can be shown to add nothing.

The expected side never comes from the pipeline: workbook cells come from the oracle (openpyxl,
full mode) and the edge-case values from the literals below. This is evidence about Spark's CSV
parsing of the melt's output; it is not evidence about Auto Loader or Free Edition, which only
`python scripts/verify.py bronze-counts` provides.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import verify                                       # noqa: E402
from src.bronze.melt import CellRow, melt_file, to_csv_bytes      # noqa: E402
from src.checks.compare import Mismatch, compare_keyed           # noqa: E402
from src.checks.oracle import Workbook, load_manifest            # noqa: E402

# Text a future release could hold that the current ones do not. Written as bronze rows on an
# extra sheet, read back through Spark, and compared with these literals.
EDGE_TEXT = {
    "empty": "", "space": " ", "quote": '"', "two quotes": '""', "backslash quote": '\\"',
    "trailing backslash": "ends with \\", "crlf": "a\r\nb", "cr": "a\rb", "comma": "a,b",
    "tabs": "\tx\t", "the word null": "null", "NA": "NA", "unicode": "CO₂e — ✓",
    "formula-like": "=SUM(A1)",
}
EDGE_SHEET = "Edges"


class CheckFailed(Exception):
    pass


def run_pipeline(volume: Path, work: Path):
    """Execute src/pipelines/bronze.py against `volume`; return (spark, table path, refresh counts)."""
    from pyspark import pipelines as dp
    from pyspark.sql import SparkSession

    spark = (SparkSession.builder.master("local[2]").appName("bronze-local")
             .config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "2").getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")

    class Reader:
        def __init__(self, inner):
            self.inner = inner

        def format(self, name):
            if name != "cloudFiles":
                raise CheckFailed(f"bronze.py reads format {name!r}, expected cloudFiles")
            return self

        def option(self, key, value):
            if key == "cloudFiles.format":
                self.inner = self.inner.format(value)
            elif not key.startswith("cloudFiles."):
                self.inner = self.inner.option(key, value)
            return self

        def schema(self, schema):
            self.inner = self.inner.schema(schema)
            return self

        def load(self, path):
            return self.inner.load(path)

    class LocalSpark:
        @property
        def readStream(self):
            return Reader(spark.readStream)

    captured = {}

    def table(**kwargs):
        def register(fn):
            captured.update(kwargs, fn=fn)
            return fn
        return register

    original = dp.table
    dp.table = table
    try:
        namespace = {"__name__": "bronze_local", "spark": LocalSpark()}
        source = (ROOT / "src/pipelines/bronze.py").read_text(encoding="utf-8")
        exec(compile(source, "src/pipelines/bronze.py", "exec"), namespace)
    finally:
        dp.table = original
    if captured.get("name") != "bronze_cells":
        raise CheckFailed(f"bronze.py defines table {captured.get('name')!r}, D4 says bronze_cells")
    namespace["VOLUME"] = str(volume)                    # the module reads it at call time
    frame = captured["fn"]()

    table_path, checkpoint = work / "table", work / "checkpoint"
    appended = []
    for _ in range(2):
        before = spark.read.parquet(str(table_path)).count() if table_path.exists() else 0
        query = (frame.writeStream.format("parquet").option("path", str(table_path))
                 .option("checkpointLocation", str(checkpoint)).outputMode("append")
                 .trigger(availableNow=True).start())
        query.awaitTermination()
        appended.append(spark.read.parquet(str(table_path)).count() - before)
    print(f"  refresh 1 appended {appended[0]} rows; refresh 2 appended {appended[1]}")
    if appended[1] != 0:
        raise CheckFailed(f"the second refresh appended {appended[1]} rows")
    return spark, table_path


def read_back(spark, table_path: Path) -> list[dict]:
    rows = [r.asDict() for r in spark.read.parquet(str(table_path)).collect()]
    files = sorted({r["ingested_path"].rsplit("/", 1)[-1] for r in rows})
    print(f"  ingested: {files}")
    if any(not f.endswith(".cells.csv") for f in files):
        raise CheckFailed(f"something other than a cells CSV was ingested: {files}")
    return rows


def compare_workbooks(rows: list[dict], workbooks: dict) -> None:
    """workbooks: {sha256: path}. Every non-edge row against the oracle, in value and type."""
    expected, actual = {}, {}
    foreign = {r["source_sha256"] for r in rows} - set(workbooks)
    if foreign:
        raise CheckFailed(f"rows under sha256s no workbook has: {sorted(foreign, key=str)}")
    for sha, path in workbooks.items():
        cells = Workbook(path, sha).cells()
        print(f"  {path.name}: openpyxl reads {len(cells)} non-empty cells")
        expected.update({(sha, *key): value for key, value in cells.items()})
        mine = [dict(r, cell_row=str(r["cell_row"])) for r in rows
                if r["source_sha256"] == sha and r["sheet"] != EDGE_SHEET]
        actual.update(verify.bronze_rows_to_keyed(sha, mine))
    verify.compare_bronze(expected, actual)


def check_synthetic(work: Path) -> None:
    from tests.bronze import synthetic

    volume = work / "volume"
    volume.mkdir()
    workbook = synthetic.build(volume / "synthetic.xlsx")   # beside the CSV, as in the volume
    cells = melt_file(workbook)
    sha = cells[0].source_sha256
    edges = [CellRow(workbook.name, sha, EDGE_SHEET, i, "A", "text", value)
             for i, value in enumerate(EDGE_TEXT.values(), start=1)]
    (volume / "synthetic.cells.csv").write_bytes(to_csv_bytes(cells + edges))

    spark, table = run_pipeline(volume, work)
    rows = read_back(spark, table)
    compare_workbooks(rows, {sha: workbook})
    got = {r["cell_row"]: r["value"] for r in rows if r["sheet"] == EDGE_SHEET}
    names = list(EDGE_TEXT)
    compare_keyed(
        "edge-case text",
        {names[i - 1]: v for i, v in enumerate(EDGE_TEXT.values(), start=1)},
        {names[i - 1]: v for i, v in got.items()},
    )


def check_real(work: Path) -> None:
    manifest = load_manifest(ROOT)
    sources = {m.sha256: m for m in manifest if not m.derived_from and m.publisher == "DESNZ"}
    derived = [m for m in manifest if m.derived_from in sources]
    if len(sources) != 2 or len(derived) != 2:
        raise CheckFailed(f"need both DESNZ workbooks and their cells CSVs in the manifest; "
                          f"found {len(sources)} and {len(derived)}")
    volume = work / "volume"
    volume.mkdir()
    for m in [*sources.values(), *derived]:
        local = ROOT / m.path
        if not local.is_file():
            raise CheckFailed(f"{m.path} does not exist")
        if verify.sha256_of(local) != m.sha256:
            raise CheckFailed(f"{m.path}: sha256 differs from the manifest")
        shutil.copy(local, volume / m.name)
    spark, table = run_pipeline(volume, work)
    rows = read_back(spark, table)
    compare_workbooks(rows, {sha: ROOT / m.path for sha, m in sources.items()})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["synthetic", "real"])
    mode = parser.parse_args(argv).mode
    print(f"spark-bronze {mode}:")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            (check_synthetic if mode == "synthetic" else check_real)(Path(tmp))
    except (CheckFailed, Mismatch, verify.CheckFailed) as failure:
        print(f"\nFAILED spark-bronze {mode}: {failure}")
        return 1
    except Exception as unexpected:                       # nothing is skipped, ever
        print(f"\nFAILED spark-bronze {mode}: unexpected {type(unexpected).__name__}: {unexpected}")
        return 1
    print(f"PASSED spark-bronze {mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
