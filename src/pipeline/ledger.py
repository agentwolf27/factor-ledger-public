"""The one pipeline: volume -> bronze cells -> silver factors + quarantine, and the fixture.

Databricks runs this file; nothing else imports it. The logic is in `parsing.py`, which the tests
run without Spark. `ledger.root` is set in the pipeline's configuration to the folder holding both.
"""

import sys

from pyspark import cloudpickle
from pyspark import pipelines as dp
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.getActiveSession()
sys.path.insert(0, spark.conf.get("ledger.root"))
import parsing  # noqa: E402

cloudpickle.register_pickle_by_value(parsing)     # workers cannot be assumed to see this folder

VOLUME = "/Volumes/workspace/factor_ledger/raw/"

CELL = "sheet STRING, `row` INT, `column` STRING, value_type STRING, value STRING"
FACTOR = (
    "publisher STRING, release INT, id STRING, value DOUBLE, cell_state STRING, "
    "value_type STRING, value_text STRING, gas STRING, gwp_basis STRING, "
    "scope STRING, level_1 STRING, level_2 STRING, level_3 STRING, level_4 STRING, "
    "column_text STRING, uom STRING, ghg_unit STRING, "
    "sheet STRING, `row` INT, value_column STRING"
)

melt = F.udf(parsing.melt, f"array<struct<{CELL}>>")
parse = F.udf(
    lambda cells: parsing.parse_release([c.asDict() for c in cells]), f"array<struct<{FACTOR}>>"
)


def parsed(cells):
    """One row per factor, good or bad, for every file in `cells`."""
    return (
        cells.groupBy("sha256", "file")
        .agg(F.collect_list(F.struct("sheet", "row", "column", "value_type", "value")).alias("c"))
        .select("sha256", "file", F.explode(parse("c")).alias("f"))
        .select("sha256", "file", "f.*")
    )


def quarantined(rows):
    """The rows that break a rule, with the names of every rule they break."""
    failed = F.array(*[
        F.when(~F.expr(condition), F.lit(name)) for name, condition in parsing.RULES.items()
    ])
    return rows.withColumn("failed_rules", F.array_compact(failed)).where(
        F.size("failed_rules") > 0
    )


# ---------------------------------------------------------------- the two DESNZ files
@dp.table(name="bronze_cells", comment="Every non-empty cell of every file in the volume.")
def bronze_cells():
    return (
        spark.readStream.format("cloudFiles")
        .option("cloudFiles.format", "binaryFile")
        .load(VOLUME)
        .select(
            F.sha2("content", 256).alias("sha256"),
            F.col("path").alias("file"),
            F.explode(melt("content")).alias("c"),
        )
        .select("sha256", "file", "c.*")
    )


@dp.temporary_view(name="parsed_factors")
def parsed_factors():
    return parsed(spark.read.table("bronze_cells"))


@dp.materialized_view(name="silver_factors", comment="Source: DESNZ, Open Government Licence v3.0.")
@dp.expect_all_or_drop(parsing.RULES)
def silver_factors():
    return spark.read.table("parsed_factors").drop("value_type", "value_text")


@dp.materialized_view(name="silver_quarantine", comment="Rows that broke a rule, and which.")
def silver_quarantine():
    return quarantined(spark.read.table("parsed_factors"))


# ---------------------------------------------------------------- the committed fixture
@dp.materialized_view(name="fixture_parsed")
def fixture_parsed():
    cells = spark.createDataFrame(
        [(c["sheet"], c["row"], c["column"], c["value_type"], c["value"])
         for c in parsing.fixture_cells()],
        CELL,
    )
    return parsed(cells.select(F.lit("fixture").alias("sha256"), F.lit("fixture").alias("file"), "*"))


@dp.materialized_view(name="fixture_silver")
@dp.expect_all_or_drop(parsing.RULES)
def fixture_silver():
    return spark.read.table("fixture_parsed").drop("value_type", "value_text")


@dp.materialized_view(name="fixture_quarantine")
def fixture_quarantine():
    return quarantined(spark.read.table("fixture_parsed"))
