# Factor Ledger

A Databricks lakehouse for greenhouse-gas emission factors.

Governments publish the numbers that turn "12 km by car" into "kg CO₂e" as spreadsheets, once a
year, and quietly revise them. Factor Ledger loads those releases into bronze, silver and gold
tables, checks them the way a pipeline should (a missing value is null, never zero; every row keeps
the file, sheet and release it came from), keeps every release as history, and answers the question
nobody's spreadsheet can: *what changed between this year and last?*

**Status: early — part one of [PLAN.md](PLAN.md) is in progress; [TASKS.md](TASKS.md) has the
order of work.** Two parts exist. The checker is an independent reader of the source spreadsheets
(`src/checks/oracle.py`), a keyed comparison where a blank is never 0 and never `''`
(`src/checks/compare.py`), and `scripts/verify.py`. The pipeline (`src/pipeline/`) has bronze,
silver, quarantine and expectations, and has run once on Databricks Free Edition: its tables match
the checker cell for cell on both real spreadsheets. The checks that tie an update to a commit have
not passed yet. The release history and the "what changed" view are not built.

## Running the pipeline

Needs the spreadsheets in `data/raw/` and a logged-in Databricks CLI. `bronze-counts` needs two
completed updates, both after the newest code commit.

```bash
databricks workspace import-dir src/pipeline /Workspace/Shared/factor-ledger/pipeline --overwrite -p factor-ledger
databricks pipelines create --json @src/pipeline/pipeline.json -p factor-ledger
databricks pipelines start-update <pipeline-id> -p factor-ledger
python scripts/verify.py bronze-counts
```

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
