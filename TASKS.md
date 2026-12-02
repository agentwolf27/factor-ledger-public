# Tasks

PLAN.md is frozen and holds the outcomes. This is the order of work left, in phases. A task is done
only when its VERIFY passes.

## In progress

| # | Task | Owner | VERIFY |
|---|---|---|---|

## Queued

| # | Task | Owner | VERIFY |
|---|---|---|---|
| 2.5 | Phase 2: D3 and D5 settled with the spike's evidence, part one ticked | claude | Read in DECISIONS.md |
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
