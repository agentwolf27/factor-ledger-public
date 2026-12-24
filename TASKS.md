# Tasks

PLAN.md is frozen and holds the outcomes. This is the order of work left, in phases. A task is done
only when its VERIFY passes.

## In progress

| # | Task | Owner | VERIFY |
|---|---|---|---|
| 2.17 | Read characters an xlsx file stores as codes, such as `_x000D_`, as the characters, and refuse a file where a code cannot be told from plain text. Neither release has one in a cell. Built and reviewed on `fix/escaped-text`; waits for its PR | claude | `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_synthetic.py` |

## Queued

| # | Task | Owner | VERIFY |
|---|---|---|---|
| 2.8 | Decide PR 2: close it unmerged and keep its branch, as D5 replaced its design | Vishrut | Read on GitHub |
| 2.12 | Decide what a factor ID that appears twice in one file should do: silver keeps both rows today and no rule catches it. Neither release has one | Vishrut | Its test is named when it is built |
| 2.14 | Decide whether to run one full refresh. Bronze never re-reads a file it has taken in, so the spreadsheet reader now on `dev` has not yet read a file on Databricks. A full refresh empties the bronze table and reads both files again | Vishrut | Its evidence would be bronze's history showing a new version, then the bronze-counts check |
| 3.1 | Phase 3: argue and freeze part two (SCD Type 2, what changed, job, bundle) | Vishrut | A `PLAN FROZEN` line for part two |
| 3.2 | Phase 3: the gold "what changed" table, 2,884 revised and 6 filled | unassigned | Its command is named when part two is frozen |
| 4.1 | Phase 4: the four posts, every number from a VERIFY | Vishrut | Read by Vishrut |

## Done

| # | Task | Owner | VERIFY |
|---|---|---|---|
| 0.1 | Bronze and silver parsing agrees with the oracle on both real files, offline | claude | `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline` |
| 0.2 | The three new verify.py subcommands have known-bad cases | claude | `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py` |
| 1.2 | Phase 1: D4 and D5 confirmed or changed, before the first pipeline run | Vishrut | Read in DECISIONS.md |
| 1.1 | Phase 1, unblock: log the CLI back in | Vishrut | `databricks current-user me -p factor-ledger` |
| 1.3 | Phase 1: the volume still matches the manifest | claude | `python scripts/verify.py sources` |
| 1.4 | Phase 1: `first-table` passes again, by raising retention on the existing table to 365 days | claude | `python scripts/verify.py first-table` |
| 2.1 | Phase 2, live: code committed, uploaded, pipeline created, first update. This is D5's spike: does openpyxl install on serverless | claude | Update COMPLETED, its id and output in PROGRESS.md |
| 2.2 | Phase 2: second update, then bronze | claude | `python scripts/verify.py bronze-counts` |
| 2.3 | Phase 2: silver | claude | `python scripts/verify.py silver-provenance` |
| 2.4 | Phase 2: expectations | claude | `python scripts/verify.py expectations` |
| 2.5 | Phase 2: D3 and D5 settled with the spike's evidence, part one ticked | claude | Read in DECISIONS.md |
| 2.9 | The tests run on a fresh clone and in GitHub's checks, without a login. Merged in PR 3. Its command also runs the Spark tests now, so it needs Java and the Python packages named in 2.13 | claude | `python -m pytest --runxfail -p tests.verify.no_skip --ignore=tests/pipeline/test_against_oracle.py` |
| 2.10 | Refuse a workbook where openpyxl reads a cell differently from the file: a merged range hides a value, or a link's address fills a blank cell. Neither release has one today. Merged in PR 5 | claude | `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_synthetic.py` |
| 2.11 | Quarantine a last factor row with no ID, which used to be dropped without an error, and stop reading a row that holds only `END` as a factor. Neither happens in today's files. Merged in PR 5 | claude | `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_synthetic.py` |
| 2.13 | The pipeline runs on local Spark without a login, and its tables agree with openpyxl. Merged in PR 6. Needs Java, and a Python with openpyxl 3.1.5, pytest 9.1.1 and pyspark 4.1.1, with both spreadsheets in `data/raw/` | claude | `python scripts/local_pipeline.py real` |
| 2.6 | Log the CLI back in; its sign-in had expired | Vishrut | `databricks current-user me -p factor-ledger` |
| 2.7 | `dev`'s code uploaded to the live pipeline, two pipeline updates, then the live checks again | claude | `python scripts/verify.py bronze-counts` |
