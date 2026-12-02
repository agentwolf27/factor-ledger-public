# Factor Ledger

A Databricks lakehouse for greenhouse-gas emission factors.

Governments publish the numbers that turn "12 km by car" into "kg CO₂e" as spreadsheets, once a
year, and quietly revise them. Factor Ledger loads those releases into bronze, silver and gold
tables, checks them the way a pipeline should (a missing value is null, never zero; every row keeps
the file, sheet and release it came from), keeps every release as history, and answers the question
nobody's spreadsheet can: *what changed between this year and last?*

**Status: early — part one of [PLAN.md](PLAN.md) is in progress.** What exists in this repo is the
checker: an independent reader of the source spreadsheets (`src/checks/oracle.py`), a keyed
comparison where a blank is never 0 and never `''` (`src/checks/compare.py`), and
`scripts/verify.py` with two checks, `sources` (the volume holds exactly the files in
`data/manifest.csv`, by checksum) and `first-table` (a first Delta table, built by hand in a
Databricks notebook, matches the 2025 spreadsheet row for row), plus unit tests and a known-bad
harness. Bronze has code but no run yet: `src/bronze/melt.py` and `scripts/melt_cells.py` turn
each workbook into one row per non-empty cell (file, sha256, sheet, row, column letter, typed
value), checked against the oracle on generated workbooks and, cell for cell, on both real
workbooks (`scripts/verify.py cells-csv`); `src/pipelines/bronze.py` and
`scripts/verify.py bronze-counts` have not run against the real files or a workspace (see
DECISIONS.md D3 and D4). Silver, gold, the release history and the "what changed" view are not
built yet.

## Sources

| Publisher | Dataset | Cadence |
|---|---|---|
| UK Department for Energy Security and Net Zero (DESNZ) | Greenhouse gas reporting: conversion factors — flat file | yearly, with revisions |
| US Environmental Protection Agency (EPA) | GHG Emission Factors Hub | yearly |

Raw spreadsheets are not committed; `data/raw/` is ignored. Each file's URL, checksum and licence
is recorded in [`data/manifest.csv`](data/manifest.csv).

## Data licence and attribution

The UK conversion factors are published by the Department for Energy Security and Net Zero
(DESNZ) at [gov.uk](https://www.gov.uk/government/collections/government-conversion-factors-for-company-reporting).
Contains public sector information licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).
Any table or output derived from them must carry the same attribution.

The EPA GHG Emission Factors Hub is planned as a second source; its terms will be recorded in
`data/manifest.csv` before any EPA file is loaded.

The MIT licence in [LICENSE](LICENSE) covers this repository's code only, not the source data,
which stays under its publishers' terms.

## Stack (planned)

Databricks Free Edition · Unity Catalog volumes · Auto Loader · Lakeflow pipelines
(`pyspark.pipelines`) with expectations · AUTO CDC for SCD Type 2 · Lakeflow Jobs ·
Declarative Automation Bundles deployed from GitHub.

## License

Code: MIT, see [LICENSE](LICENSE). Data: see *Data licence and attribution* above.
