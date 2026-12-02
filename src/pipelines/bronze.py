"""Bronze cells: Auto Loader over the cells CSVs in the volume (D3, D4).

NOT YET RUN. This file has never executed against a workspace. `pyspark` is not installed where it
was written, and no pipeline exists yet. `python scripts/verify.py bronze-counts`, run after two
refreshes, is what makes any claim about it true.

The CSVs are made locally by `scripts/melt_cells.py` and reach the volume one manifest row at a
time, after `python scripts/verify.py sources` passes. Each cell is one row, read with an explicit
schema in which only `cell_row` is not text: the type is already in `value_type`, so nothing is
inferred. Parsing values is silver's job.

The volume also holds the workbooks themselves. `pathGlobFilter` keeps Auto Loader to the CSVs.
"""

from pyspark import pipelines as dp
from pyspark.sql import functions as F

VOLUME = "/Volumes/workspace/factor_ledger/raw/"          # D1
CELLS_GLOB = "*.cells.csv"                                # D3
CELLS_SCHEMA = (
    "source_file STRING, source_sha256 STRING, sheet STRING, cell_row INT, "
    "cell_column STRING, value_type STRING, value STRING"
)


@dp.table(
    name="bronze_cells",                                  # D4
    comment="Every non-empty cell of each DESNZ workbook, with its file, sha256, sheet, row and "
            "column. Contains public sector information licensed under the Open Government "
            "Licence v3.0 (DESNZ).",
)
def bronze_cells():
    return (
        spark.readStream.format("cloudFiles")             # noqa: F821 - provided by the pipeline
        .option("cloudFiles.format", "csv")
        .option("pathGlobFilter", CELLS_GLOB)
        .option("header", "true")
        .option("multiLine", "true")                      # text cells can hold line breaks
        .option("quote", '"')
        .option("escape", '"')                            # the melt doubles quotes (RFC 4180)
        .option("encoding", "UTF-8")
        # Spark's default nullValue is "", so a quoted empty text cell ("") would land as null —
        # a blank where the workbook held a value. U+0000 cannot occur in an .xlsx (XML 1.0
        # forbids it) and the melt refuses it, so nothing real ever matches it.
        .option("nullValue", "\u0000")
        .option("mode", "FAILFAST")                       # a malformed line fails the update
        .schema(CELLS_SCHEMA)
        .load(VOLUME)
        .withColumn("ingested_path", F.col("_metadata.file_path"))
    )
