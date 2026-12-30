# Progress

## 2026-09-15 — claude (with Vishrut)

Set up Factor Ledger. Nothing is built: PLAN.md is drafted and has not yet been argued or frozen.

- Private repo `agentwolf27/factor-ledger`, `main` and `dev`, `dev` the default branch for PRs.
- README, `.gitignore` (raw spreadsheets under `data/raw/` and any credentials are ignored), PLAN.md.
- Databricks CLI installed through Homebrew after trusting `databricks/tap`, on Vishrut's say-so —
  Homebrew 7 refuses untrusted taps outright.
- Four source spreadsheets downloaded into `data/raw/` with his permission. Sizes match what each
  server advertised before download. They are not committed.
- The DESNZ 2026 revised flat file's checksum matches the one CarbonWise recorded for the same file
  on 2026-09-09 — two independent downloads a week apart agree.
- Read from Databricks docs (pages updated 2026-09-11) and carried into PLAN.md's constraints:
  Free Edition is serverless-only with one active pipeline per type and at most 5 concurrent job
  tasks; the pipelines API is `from pyspark import pipelines as dp` with AUTO CDC for SCD Type 2;
  Asset Bundles were renamed Declarative Automation Bundles on 2026-03-16 with the same
  `databricks bundle` commands; Excel file support has been on by default for all workspaces since
  2026-07-07 (July 2026 release notes). An earlier draft of this entry said "GA on Runtime 17.1";
  the skeptic's round found the Excel docs page does not say that, and the release note does not
  either, so it is withdrawn. Neither page says whether Excel reading works on serverless — hence
  PLAN.md's first outcome.
- Not yet done: the CLI is not logged in to a workspace (needs the workspace URL); EPA's licence
  terms are not yet recorded.

Evidence: `databricks --version` — `Databricks CLI v1.16.1`.
Evidence: `gh repo view agentwolf27/factor-ledger` — `default=dev visibility=PRIVATE`.
Evidence: downloads, size checked against the server's `content-length`, then `shasum -a 256`:

| file | source | bytes | sha256 |
|---|---|---|---|
| `desnz/2025/ghg-conversion-factors-2025-flat-format.xlsx` | assets.publishing.service.gov.uk | 505634 | `8bfdb45b81ec4a88e3bdf4584637330f62e6bd09ce1940e654c5d7b7f736de94` |
| `desnz/2026/ghg-conversion-factors-2026-flat-format-revised.xlsx` | assets.publishing.service.gov.uk | 515426 | `a9a455ab396dae226d510c7be6233748416d490c41a5d20f3dc7a0c45feecd5e` |
| `epa/2024/ghg-emission-factors-hub-2024.xlsx` | www.epa.gov | 220450 | `e9eb5b3bf8ee6aae1153444f2d915b72d8c7b408c80269b4434a0422e33299c0` |
| `epa/2025/ghg-emission-factors-hub-2025.xlsx` | www.epa.gov | 1014275 | `43afb91d79b2ae765b3a447549d9e1021a144a407cec5eb804be9fcf69a668a7` |

Evidence: `git status --short --untracked-files=all` — no `data/raw` entries.

## 2026-09-15 — claude (with Vishrut), the plan argued and frozen

PLAN.md was argued before anything was built, four seats in sequence through the file — data
engineer, learner, skeptic, tester — for four rounds, with a convener revision after each. The
rounds stay in PLAN.md under the plan; they are the record of why it reads as it does.

What the argument caught, before it cost anything:
- A missing quantity would have been stored as 0 — the CarbonWise bug again, this time in the
  checker: known-bad cases must now include a null turned into 0 and into `''`.
- `float('1_100_1000_15_1')` is `11001000151.0`, so a bronze check that decided "is this a number?"
  by parsing text would have passed every one of the 8,740 DESNZ IDs. The type comes from the cell.
- A proposed live test would have put an edited copy's cells into bronze permanently: Auto Loader
  processes a file exactly once and removes nothing when the file is deleted. It is out of scope.
- Three outcomes could have been ticked by writing a line in DECISIONS.md; the hatches are gone.
- An outcome that was true on day 11 and false forever after (job-ui, once the bundle adopts the
  job) would have read as a permanent regression in Pulse. It is plain words, captured once.

Round 4 still produced new objections from all four seats, so by the skill's rule the plan was too
big to agree on. Vishrut chose the split the data engineer, skeptic and tester argued for: part one
is sources through expectations; part two (SCD Type 2, what changed, the job, the bundle) is argued
once `silver-provenance` is ticked. `PLAN FROZEN: 2026-09-15 … Signed Vishrut ("do half").`

Figures the plan now asserts were each read from the files twice, by different seats, and the
convener re-checked three of them: 76,124 and 76,130 non-empty cells; 8,740 factors per release;
2,890 IDs changed (2,884 revised, 6 filled) against 5,850 unchanged; 9,607 blank description cells
per file; 60 description cells per file carrying edge whitespace; `Year:` labels at 2025 C5/A21 and
2026 D5/B18 with the integer year beside them.

Evidence: `awk` over PLAN.md's "Done looks like" — 8 outcomes with a command, 1 in plain words.
Evidence: `grep -c '^### ' PLAN.md` — 20 critique and convener sections preserved under the plan.
Evidence: convener re-checks, openpyxl read-only — 9,607 blank description cells per file
(Level 3: 3, Level 4: 8,306, Column Text: 1,298), 0 empty strings; 60 padded cells per file;
`float('1_100_1000_15_1')` = 11001000151.0.
Evidence: `databricks pipelines start-update --help` (CLI v1.16.1) — `--full-refresh` and
`--validate-only` only, no `--refresh-selection`, which removed that route from the plan.

## 2026-09-15 — claude (with Vishrut), day 1: the workspace exists

Vishrut gave the workspace URL and approved the browser login. The CLI holds an OAuth profile,
`factor-ledger`; the token is in his keychain and never passed through this session.

D1 is now taken, not proposed: the workspace has exactly one managed catalog, `workspace`, so the
paths are `workspace.factor_ledger` and `/Volumes/workspace/factor_ledger/raw/`. The `dbacademy`
catalog belongs to the Academy course, and `system` exists — worth remembering when part two looks
at lineage, which PLAN.md lists as unconfirmed on Free Edition.

Created, and nothing more: the schema, the volume, and the first upload — the 2025 file alone, one
manifest row, as Constraints require. No pipeline, no notebook, no table yet: the first Delta table
is Vishrut's to build, since that is the course's own lesson.

D2 (cell state values `number` and `blank`) stays proposed until he confirms it.

Evidence: `databricks current-user me` — (his account).
Evidence: `databricks catalogs list` — `workspace` (MANAGED_CATALOG), `system`, `samples`,
`dbacademy`.
Evidence: `databricks schemas create factor_ledger workspace` — `workspace.factor_ledger`,
owner (his account); `databricks volumes create workspace factor_ledger raw MANAGED`
— `workspace.factor_ledger.raw`, MANAGED.
Evidence: `databricks fs cp` then `databricks fs ls --long` — the volume holds
`ghg-conversion-factors-2025-flat-format.xlsx` at 505634 bytes, the same byte count as the local
file whose sha256 `8bfdb45b…de94` is recorded in `data/manifest.csv`.

## 2026-09-15 — claude (with Vishrut), days 1–2: the checker, and three outcomes earned

Vishrut confirmed D2 (`number` / `blank`) and asked me to write the checker. The 2026 file was
uploaded as the second manifest row, so the volume now holds both.

Written: `src/checks/compare.py` (one comparison, where a blank is never 0 and never ''),
`src/checks/oracle.py` (the spreadsheets read independently — cell types, derived row range,
release integers from the workbook's own `Year:` and `Version:` labels), `scripts/verify.py`
(`sources` and `first-table`, a dispatch table, and printed numbers on both sides), and the tests:
`tests/unit/test_parse.py`, `tests/verify/test_known_bad.py`, and the `no_skip` plugin that fails a
run when anything is skipped or xfailed.

Three bugs, all found by running rather than reading:
- `databricks fs ls` needs the `dbfs:` scheme; DECISIONS.md names the logical path. The checker
  now converts, so the decision stays readable and the CLI stays happy.
- The listing's JSON has `name` / `is_directory` / `size`, not `path` / `is_dir` / `file_size`.
  The walk had guessed. It now tracks its own relative prefix and fails loudly on an entry with no
  name, so a change in the CLI's output cannot silently turn a subfolder into an ignored one.
- My first tick script keyed a dict by exit code. All three were `0`, so two entries collapsed and
  only one outcome got ticked — a script that quietly did a third of its job. Caught because the
  printed tick list was shorter than the list of checks that had passed.

Ticked, each because its command exited 0: sources, the known-bad harness, the parsing tests, and
the held-EPA ignore. Four of part one's nine. Still open: the first table (Vishrut's, in a
notebook), the Excel-read route, bronze, silver and expectations.

Evidence: `python scripts/verify.py sources` — exit 0, `volume files: expected 2 rows, actual 2;
missing 0, extra 0, differing 0`. It hashes the volume's copies by downloading them, not by
trusting the listing.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py` —
exit 0, 17 passed. Among them: a null turned into 0 and into '' must fail every comparison, and
`float('1_100_1000_15_1')` (11001000151.0) must not compare equal to the text ID.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/unit/test_parse.py::…` — exit
0, 4 passed.

## 2026-09-15 — claude (with Vishrut), the Excel spike, and a read that reported success on the wrong sheet

Vishrut's first notebook cell failed to parse — it held Python in a SQL cell. The Databricks
assistant fixed the language, then, when `dataAddress` kept erroring, replaced it with
`.option("sheetName", …)` and reported: *"successfully loads 27 rows with 4 columns from the
'Factors by Category' sheet."*

It had read `Front page`. He exported the result and the CSV is four columns wide, twenty-seven
rows long, and says `Front page` in cell A2. `Front page` is A1:AU27 — the 27 is its row count.
`sheetName` is not an option this reader has; the DataFrame reader dropped it without a word and
fell back to the workbook's first sheet. No error, no warning, a row count, and a claim.

This is the project's own subject arriving on day 2: a number that is wrong while everything
reports fine. It is also why PLAN.md's first-table outcome is a command that compares 8,740 rows
against openpyxl rather than a person reading a row count off a screen — that check would have
failed this read on its first line.

The spike then settled the read route, run against the file already in the volume rather than a
local copy. D3 records the rules, which are not the library's documented syntax: `dataAddress`
needs a **full** range (`Factors by Category!A6:J8748`), the sheet name **unquoted**; an
open-ended address is silently re-read as a sheet name; an overshooting range is padded with null
rows rather than clamped, so `ID IS NOT NULL` is what picks out the factors. D3 proposes
`read_files` over the DataFrame reader for exactly the reason above: it refuses an unknown option
by name instead of ignoring it. D3 also records what the spike did **not** settle — bronze keys
cells by (sheet, absolute row, column letter) across both sheets, which no rectangular read can
produce.

Nothing was created: no table, no notebook run by me. The first table stays Vishrut's to build.

Evidence: `read_files(…, format => 'excel', dataAddress => "Factors by Category!A6:J8748",
headerRows => '1')` on the serverless warehouse — `count(*)` 8742, `count(ID)` 8740; first row
`1_100_1000_15_1 … 3033.38067`; the two ID-less rows are one blank and one carrying `END` in
`Scope`. The same read of the 2026 file: 8,740 with an ID.
Evidence: `dataAddress => "'Factors by Category'!A6"` —
`EXCEL_INVALID_READ_OPTION_VALUE.EXCEL_DATA_ADDRESS_SHEET_NOT_FOUND`, quoting the whole string as
a sheet name. `dataAddress => "Factors by Category"` (bare) — 8748 rows, the entire sheet.
`dataAddress => "Factors by Category!A6:J1000000"` — 999,994 rows, of which 8,740 have an ID.
Evidence: an invented option through `read_files` — `ROUTINE_PARAMETER_NOT_FOUND … does not
support the parameter`. Through `spark.read.format("excel").option(…)` — accepted in silence,
which is what produced the Front page read.
Evidence: `read_files(…, operation => 'listSheets')` — `0 Front page`, `1 Factors by Category`.
Evidence: openpyxl on the local 2025 file — `Front page` A1:AU27, `Factors by Category` A1:J8748,
header row at 6 (`ID`, `Scope`, `Level 1`–`Level 4`, `Column Text`, `UOM`, `GHG/Unit`,
`GHG Conversion Factor 2025`).

## 2026-09-15 — Vishrut (checker by claude), day 2: the first table, and Delta's column-name rule

Vishrut built `workspace.factor_ledger.first_table` in a notebook, in SQL, from the volume's 2025
file. `first-table` is ticked — the fifth of part one's nine.

Delta refused the create: `DELTA_INVALID_CHARACTERS_IN_COLUMN_NAMES`, on six headers with spaces.
The error offers column mapping, a table property that keeps the spaces and raises the reader and
writer protocol versions. We renamed at the read instead — `Level 1` → `level_1`,
`GHG Conversion Factor 2025` → `ghg_conversion_factor_2025`. A protocol feature turned on to dodge
a naming problem is a permanent change made for a temporary reason, and silver needs clean names
anyway. The year survives in the column name.

`scripts/verify.py` had assumed the verbatim headers, so it was widened, not loosened: the key and
value columns are matched ignoring case, spaces and underscores, and it now **fails** where it
previously took the first candidate silently — two columns matching is an error, not a choice.
Three things it was missing, all added while there: duplicate keys (a dict build was quietly
collapsing them), the row count changing across the UPDATE, and an O(n²) scan of 8,740 × 8,740
rows that is now a dict lookup.

What the check actually proves: every one of the 8,740 rows at the version before the UPDATE
equals what openpyxl reads from the spreadsheet on this machine — two independent readers, one
through Databricks' Excel reader and one through openpyxl, agreeing cell for cell — and that the
UPDATE moved exactly one row. The read that reported success on `Front page` earlier the same day
would have failed this on its first line.

Evidence: `python scripts/verify.py first-table` — exit 0. `UPDATE at version 1`; `key column
`id`, value column `ghg_conversion_factor_2025``; `expected 8740 rows, actual 8740; missing 0,
extra 0, differing 0`; `rows changed by the UPDATE: 1`.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py` —
exit 0, 17 passed, re-run after the checker was widened.
Evidence: Vishrut's notebook — `SELECT count(*)` 8740; `DESCRIBE HISTORY` version 0
`CREATE OR REPLACE TABLE AS SELECT`, version 1 `UPDATE`.

Not ticked, and worth being clear about: the Excel-read outcome. D3 settles the route for the
factor table and says so with evidence, but that outcome asks for the route to **cell rows**, and
bronze's key — sheet, absolute row, column letter, across both sheets — is exactly what a
rectangular read cannot give. D3 stays `proposed` until that half is decided.

## 2026-12-02 — claude (with Vishrut), bronze, silver and expectations written; nothing run live

Written on `feat/bronze-silver-expectations`, uncommitted at the time of this entry:
`src/pipeline/parsing.py` (melt, parse, rules, no Spark), `src/pipeline/ledger.py` (the Spark code),
the 10-row fixture, `pipeline.json`, and `bronze-counts`, `silver-provenance` and `expectations` in
`scripts/verify.py`. TASKS.md holds the remaining phases. D4 and D5 are proposed, not taken.

`sql()` had two faults bronze would have met: it read only the first chunk of a result, and it gave
up when a warehouse took more than 50 seconds to start. It now reads every chunk, checks the row
count, and waits. The pipeline checks also refuse uncommitted code, since an update cannot be
tied to a commit that does not exist.

No outcome was ticked. The Databricks refresh token has expired, so `sources` and `first-table`,
ticked on 2026-09-15, could not be re-run today, and `ledger.py` has only been compiled. Its Spark
code, the openpyxl install and the pipeline settings are unproven until the first update.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline`, real files on both
sides: bronze `expected 76124 rows, actual 76124` and `expected 76130 rows, actual 76130`; silver
`expected 131100 rows, actual 131100` for each release (8,740 factors × 15 fields); missing 0,
extra 0, differing 0.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`: 38
passed.
Evidence: `python scripts/verify.py sources`: exit 1, `the refresh token is invalid`.
Evidence: `python scripts/verify.py bronze-counts`: exit 1, `uncommitted code`.

## 2026-12-02 — claude (with Vishrut), D4 and D5 taken

Vishrut confirmed both ("Yes, both"). This corrects the entry above, which calls them proposed. D5's
open question stands: whether openpyxl installs and runs on Free Edition is still unproven, so
PLAN.md's route outcome stays unticked. The live run waits on the Databricks login.

Evidence: `databricks current-user me -p factor-ledger`: exit 1, `the refresh token is invalid`.

## 2026-12-02 — claude (with Vishrut), first live update: bronze, silver and fixture match

This corrects the two entries above where they say nothing has run live. The login works, `src/pipeline` is in
`/Workspace/Shared/factor-ledger/pipeline`, and the `factor-ledger` pipeline exists and has one
completed update. The code it ran is still uncommitted.

Evidence: `python scripts/verify.py sources`: exit 0, `expected 2 rows, actual 2; missing 0, extra
0, differing 0`, run before the update.
Evidence: `databricks pipelines get-update` for `35710300-9846-4724-9c75-fa05e2d73d22`: COMPLETED,
no WARN or ERROR event.
Evidence, comparison only, with the committed-code gate (and, for the fixture, the tracked-in-git
gate) skipped in a throwaway call, so none of these counts as a pass: bronze `expected 76124 rows,
actual 76124` and `expected 76130 rows, actual 76130`; silver `expected 131100 rows, actual 131100`
for each release; fixture `expected 27 rows, actual 27`; missing 0, extra 0, differing 0 throughout.
Evidence: `python scripts/verify.py bronze-counts`: exit 1, `uncommitted code`. Not ticked, nor are
`silver-provenance` and `expectations`: each needs updates after the commit, bronze needs two.

`first-table`, ticked on 2026-09-15, no longer passes. The first run today failed at a stopped
warehouse; the second got through and failed on the table itself. Version 0 is older than Delta's
168-hour deleted-file retention, so time travel to it is refused. The tick is left as it was and
TASKS.md 1.4 holds the decision.
Evidence: `python scripts/verify.py first-table`: exit 1,
`DELTA_UNSUPPORTED_TIME_TRAVEL_BEYOND_DELETED_FILE_RETENTION_DURATION`.

`fresh_updates` demanded that the workspace hold one pipeline. It holds another, a demo from a
Databricks course in its own catalog, which was left alone. The check now counts pipelines that
write to `workspace.factor_ledger` and still fails on a second one.
Evidence: `python -m pytest -q`: 52 passed, after that change.

PLAN.md's route outcome is now ticked. It names no command, only that the route is chosen and recorded
with the spike's evidence, which D5 now holds. This corrects "stays unticked" in the previous entry
and in D5.
Evidence: none to run — it is read in DECISIONS.md, D5, "Confirmed 2026-12-02".

## 2026-12-02 — claude (with Vishrut), first-table passes again

This closes the `first-table` failure in the entry above. Vishrut agreed to try a longer retention on
the existing table ("Yes, try it"). `delta.deletedFileRetentionDuration` and
`delta.logRetentionDuration` on `first_table` are now `interval 365 days`. That added version 2,
`SET TBLPROPERTIES`; versions 0 and 1 are untouched and no value changed. Before it, the history
showed no VACUUM, and the UPDATE had removed no files (`numRemovedFiles` 0, one deletion vector).
The check will start failing again about 365 days after the UPDATE, in September 2027.

Evidence: `python scripts/verify.py first-table`: exit 0, `UPDATE at version 1`; `expected 8740 rows,
actual 8740; missing 0, extra 0, differing 0`; `rows changed by the UPDATE: 1`.

## 2026-12-02 — claude (with Vishrut), part one's last three outcomes pass

Vishrut asked for the commit and two updates. The code is committed as `fd297a2` on
`feat/bronze-silver-expectations`, not pushed. `ledger.py`, `parsing.py` and the fixture were
uploaded from that commit and read back byte for byte the same. `bronze-counts`,
`silver-provenance` and `expectations` are ticked, so PLAN.md is at 9 of 9. Bronze had no duplicates after three
updates in all. D3 is still `proposed`, and part two is not argued.

Evidence: `python scripts/verify.py sources`: exit 0, before the updates.
Evidence: updates `1b641c83-0916-4cb8-8df8-3b4981890773` and `e8a65e36-d19d-48b5-a48b-320b9c2fbee4`:
COMPLETED.
Evidence: `python scripts/verify.py bronze-counts`: exit 0, `2 completed since the last code commit, 2
needed`; `expected 76124 rows, actual 76124`; `expected 76130 rows, actual 76130`; missing 0, extra
0, differing 0.
Evidence: `python scripts/verify.py silver-provenance`: exit 0, `factors: expected 8740, actual 8740`
and `expected 131100 rows, actual 131100` for each release; missing 0, extra 0, differing 0.
Evidence: `python scripts/verify.py expectations`: exit 0, `10 rows, 3 seeded bad`; `expected 27 rows,
actual 27; missing 0, extra 0, differing 0`.

## 2026-12-02 — claude (with Vishrut), correction: the code commit is `a1d9341`

The entry above names `fd297a2`. Both commits were rebuilt before the first push so that they carry
the GitHub noreply address used by the initial public release. Files, messages and times are the same; the hashes are
not.

Evidence: `git rev-parse` of both trees, equal before and after.

## 2026-12-23 — claude, lead session: plan checked against disk, batch 1 pushed

**Correction to the first entry of 2026-12-02 on part one's outcomes:** it says the code is not
pushed. It was pushed the same day and PR 1 merged it into `dev` (`8b82b94`).

**The live results predate the code on `dev`.** `bronze-counts`, `silver-provenance` and
`expectations` count only updates newer than the last code commit. The last updates are older than
`97c0c1b`, so after the login is renewed these three fail until two new updates run. Their ticks
record what passed on 2026-12-02.

**Not run today, because the Databricks CLI login has expired and it is Vishrut's to renew:**
`databricks current-user me -p factor-ledger`, and `python scripts/verify.py` with `sources`,
`first-table`, `bronze-counts`, `silver-provenance` and `expectations`.

**PR 2** is a draft into `main`, 3 commits behind `dev` with conflicts in 4 files, and D4 and D5
replaced its design. Recommendation: close it unmerged and keep the branch. Vishrut decides (2.8).

**Batch 1 is PR 3 into `dev`** (`test/offline-checks`, `108804d` and `0b39da5`). The parsing tests run
on a fresh clone without spreadsheets or a login, and a formula saved without its result is refused
where it used to read as blank. Built by Sonnet, reviewed three times by Opus, last fixes by the lead
on Opus 5.6. It has not run on Databricks.

**Part two** has its options and first critiques in PLAN.md. It is not frozen and nothing in it is
built.

Ideas noted for later, not planned: an open change feed for government factor releases with a
restatement calculator, and a published errata list.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip`: exit 0, `141 passed, 759 warnings`,
on the files committed as `0b39da5`.
Evidence: the same with `--ignore=tests/pipeline/test_against_oracle.py`: exit 0, `137 passed`, with
lxml and without it.
Evidence: `python -m mypy --ignore-missing-imports src scripts tests`: exit 0, `no issues found in 21
source files`.
Evidence: GitHub's `pytest` check on PR 3: pass, 31s.
Evidence: `/verify` over PLAN.md: 9 passed, 44 failed, 2 uncheckable. The failures are the checks that
need the login, part two's unbuilt subcommands and outcomes a later draft replaced. No tick changed.

## 2026-12-23 — claude, lead session: lost cells refused, and the pipeline runs without Databricks

**Lost cells (2.10, 2.11) are PR 5 into `dev`**, stacked on PR 3 (`fix/lost-cells`, `867a112`). A workbook is
now refused, instead of read wrongly, when a merged range hides a value, a link's address fills a blank
cell, or a factor row has no ID. Neither release has any of these: both readers give the same cells and
factors as before. Built by the lead on Opus 5.6, reviewed four times by Opus.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip`: exit 0, `184 passed`, on `867a112`.
Evidence: the same with `--ignore=tests/pipeline/test_against_oracle.py`: exit 0, `180 passed`, with lxml
and without it.
Evidence: 47 deliberate breakages of the new code: 47 caught.
Evidence: real files, old code against new: 76,124 and 76,130 cells, 8,740 factors each, identical.
Evidence: GitHub's `pytest` check on PR 5: pass.

**The pipeline without Databricks (2.13) is PR 6 into `dev`**, stacked on PR 5 (`test/local-pipeline`,
`3813c33`). `scripts/local_pipeline.py` runs `ledger.py` unchanged on local Spark and checks its tables
against openpyxl. `verify.py` now refuses three wrong inputs it used to pass. Built by an Opus helper,
fixed by the lead on Opus 5.6, reviewed twice by Opus. The second round of fixes, which tighten the local
checks, was tested by breakages and had no third review.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip --ignore=tests/spark`: exit 0, `271 passed`.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/spark` on Spark 4.1.1: exit 0,
`25 passed`, and the same with numpy, pandas and pyarrow hidden.
Evidence: `python scripts/local_pipeline.py real`: exit 0, `PASSED real`; 76,124 then 76,130 new cells,
8,740 factors and 131,100 silver fields a release, 0 missing, 0 extra, 0 differing.
Evidence: GitHub's `pytest` check on PR 6: pass. Its new `spark` check was still running when this was written.

**Gotcha:** Spark's own file sink skips a batch number it has already written, so a refresh with a lost
checkpoint looked as if it added nothing. The local run now appends each batch itself.

**Not run, needs the Databricks login:** `databricks current-user me -p factor-ledger`, and
`python scripts/verify.py` with `sources`, `first-table`, `bronze-counts`, `silver-provenance` and
`expectations`. The changed code has not run on Databricks.

**Limit:** some malformed files that Excel does not write are still read without a complaint, because both
readers agree on them. PR 5 lists them.

## 2026-12-24 — claude, lead session: four merged tasks checked and moved to Done

**PRs 3, 4, 5 and 6 are merged into `dev`** (now `dd78700`), all on 2026-12-23. The checks below ran on
that commit, on this Mac, without the Databricks login. Run by the lead on Opus 5.6. An Opus reviewer compared this entry with the
raw output; the lead then fixed the five points it raised.

**Correction to the last entry of 2026-12-23:** it says GitHub's `spark` check on PR 6 was still running.
It passed, in 1m26s. It also says a workbook is refused when a factor row has no ID. The pipeline
quarantines that row and reads the rest; only the independent openpyxl check refuses the workbook.

**2.9, 2.10, 2.11 and 2.13 moved to Done.** `python` here is an environment with Java, openpyxl 3.1.5,
pytest 9.1.1 and pyspark 4.1.1. The 2.9 command now collects the Spark tests as well, so it needs that
environment too. GitHub runs the Spark tests in their own check. 2.13 also reads the two spreadsheets in
`data/raw/`, which are not in git.

Evidence (2.9): `python -m pytest --runxfail -p tests.verify.no_skip --ignore=tests/pipeline/test_against_oracle.py`:
exit 0, `292 passed, 4 warnings`.
Evidence (2.10, 2.11): `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_synthetic.py`:
exit 0, `122 passed, 1 warning`.
Evidence (2.13): `python scripts/local_pipeline.py real`: exit 0, `PASSED real`; 76,124 then 76,130 new
cells, 8,740 factors and 131,100 silver fields a release, 0 missing, 0 extra, 0 differing.
Evidence: GitHub's `pytest` and `spark` checks on `dd78700`: both success.

**PLAN.md: no tick changed.** All 9 outcomes under "Done looks like" were already ticked. The 48 unticked
boxes all sit inside the four argued rounds, kept as the record of that argument. Some are older wordings
of a signed outcome. Others were moved to part two or put out of scope. By line:

| Can it be checked on this Mac now? | Boxes | Lines in PLAN.md |
|---|---|---|
| Yes, and its command exits 0 | 6 | 374, 433, 575, 576, 694, 696 |
| No, waits for the Databricks sign-in: `sources`, `first-table`, `bronze-counts`, `silver-provenance`, `expectations` | 18 | 161, 165, 183, 186, 228, 276, 277, 278, 279, 284, 353, 431, 432, 541, 574, 692, 693, 695 |
| No, its `verify.py` check was never built: `scd2`, `revision`, `changes`, `epa`, `epa-table1`, `excel-read`, `job-ui`, `refresh`, `lineage`, `ci` | 18 | 157, 159, 163, 167, 189, 192, 226, 280, 281, 283, 285, 286, 287, 288, 434, 507, 578, 633 |
| No, its command names a test that does not exist | 3 | 282, 405, 502 |
| No, it has no command | 3 | 435, 436, 522 |

The six that pass stay unticked because the signed list already holds their final wording, ticked. Line
694 also asks for `scd2` and `changes` cases, which do not exist, so its command passing does not prove it.

Of the 9 ticked outcomes, the three that need no login passed again today: the EPA folder is ignored, the
known-bad cases and the parsing tests. One is a recorded decision with no command. The other five need the
sign-in, so their ticks still record 2026-12-02.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`: exit 0,
`38 passed`.
Evidence: the four named parsing tests, by the command on their ticked line: exit 0, `4 passed`.
Evidence: `git check-ignore -q data/held/epa`: exit 0.
Evidence: `databricks current-user me -p factor-ledger`: exit 1, `A new access token could not be retrieved
because the refresh token is invalid`.

**Not run, needs the sign-in (2.6):** `python scripts/verify.py` with `sources`, `first-table`,
`bronze-counts`, `silver-provenance` and `expectations`. The merged code has not run on Databricks.
After the sign-in, `bronze-counts` also needs two new pipeline updates, and `silver-provenance` and
`expectations` need one (2.7).

**Still Vishrut's to decide:** part two (3.1), closing PR 2 (2.8) and the duplicate-ID rule (2.12).

## 2026-12-24 — claude, lead session: `dev`'s code is live, and the live tables match it

**The live tables hold what the code on `dev` produces.** Vishrut signed the Databricks CLI back in. The
pipeline then ran twice on the pipeline code from `dev` (`dd78700`; `8c63e76` changed only house files). All
five live checks pass, and 2.6 and 2.7 move to Done. Run by the lead on Opus 5.6.

**One part of that code has not run on Databricks: the spreadsheet reader.** Bronze takes in each file once,
and it read both on 2026-12-02 with the older code. Neither update added to it. Its cells are the same as
those `dev`'s reader gives on this Mac, but the reader's new refusals (merged ranges, links, unsaved
formulas, cells out of order) have run only on this Mac and in GitHub's checks. A full refresh would run the
new reader on both files, though neither should trigger a refusal. None was done; 2.14 holds that decision.

What changed in the workspace: `parsing.py` was the only file that differed, still at its 2026-12-02 version
(`a1d9341`). It was replaced with `dev`'s, and the folder read back the same as `dev`. The pipeline's
settings already matched `pipeline.json`. No job, pipeline or table was created or deleted, and no full
refresh was run. An Opus reviewer compared this entry with the raw output; the lead fixed what it raised.

Evidence (2.6): `databricks current-user me -p factor-ledger`: exit 0.
Evidence: `python scripts/verify.py sources`: exit 0 before the upload and the updates, and again after;
`expected 2 rows, actual 2; missing 0, extra 0, differing 0`.
Evidence: `databricks pipelines get-update`: `d6c14941-cd45-4ab6-b3d9-b38f43f813fd` COMPLETED, then
`187a3df2-22f5-4db2-84eb-6973d46646cc` COMPLETED, one after the other, no WARN or ERROR event in either. In
both, the event log plans `silver_factors`, `silver_quarantine` and `fixture_parsed` as `COMPLETE_RECOMPUTE`,
and `fixture_silver` and `fixture_quarantine` as `ROW_BASED`.
Evidence: `DESCRIBE HISTORY` of `bronze_cells`, after both: newest version is 2, `STREAMING UPDATE`,
2026-12-02.
Evidence (2.7): `python scripts/verify.py bronze-counts`: exit 0, `2 completed since the last code commit, 2
needed`; `expected 76124 rows, actual 76124`; `expected 76130 rows, actual 76130`; missing 0, extra 0,
differing 0.
Evidence: `python scripts/verify.py silver-provenance`: exit 0, `factors: expected 8740, actual 8740` and
`expected 131100 rows, actual 131100` for each release; missing 0, extra 0, differing 0.
Evidence: `python scripts/verify.py expectations`: exit 0, `10 rows, 3 seeded bad`; `expected 27 rows,
actual 27; missing 0, extra 0, differing 0`.
Evidence: `python scripts/verify.py first-table`: exit 0, `expected 8740 rows, actual 8740; missing 0, extra
0, differing 0`; `rows changed by the UPDATE: 1`.

**Against local Spark: no difference.** A throwaway script, not in the repo, built all six tables on local
Spark from the same `ledger.py`, using the parts of `scripts/local_pipeline.py`. It compared every row and
column with the live tables, and the column types and file names. The folder part of `file` was left out, as
it differs by design. Column order and table comments were not compared.
Evidence: that script: exit 0. Rows, local and live: `bronze_cells` 152,254, `silver_factors` 17,480,
`silver_quarantine` 0, `fixture_parsed` 10, `fixture_silver` 7, `fixture_quarantine` 3; only local 0 and only
live 0 in each; types and file names the same.

PLAN.md: no tick changed. The five ticked outcomes that need the sign-in, last passed on 2026-12-02, passed
again today.

## 2026-12-27 — claude, lead session: the independent checker no longer rounds a year down

**If both `Year:` labels said `2025.5`, the checker dropped the .5 and accepted the file as 2025.** The frozen
plan says the year must equal the one in the value header. The checker now compares the two directly, so it
also refuses a year typed as text. The pipeline already refused both, so nothing wrong could have loaded.
Both real files hold whole-number years equal to their headers, and still pass. On branch
`fix/checker-part-year`, from `dev`; it does not need PRs 9 to 12.

Built by the lead on Opus 5.6. A fresh Opus reviewer found no fault in the change. It ran a small script on the
year values and the real files' labels, and read the new test without running it.

Evidence: `python -m pytest -q -p no:cacheprovider tests/pipeline/test_synthetic.py`, new test without the fix:
`3 failed, 181 passed`, all three failures in the new test.
Evidence: the same command with the fix: `184 passed`.

**Known limits, all older than this change:** the checker still accepts a version typed as text (`1_0` counts as
10), and a value header whose year is written `02025` or has extra words before it. The reviewer found these;
by its reading the pipeline refuses each one. The checker accepts a year stored as `2025.0` and the pipeline refuses it.

Not done: the full test suite, the local Spark tests and `scripts/local_pipeline.py`, as the Mac was at 4%
battery and the local Spark environment is gone. Nothing ran on Databricks.

## 2026-12-30 — claude, lead session: the year fix passes every local test, on `dev` and with PRs 9 to 12

**The fix from 2026-12-27 now passes the full suite and both local Spark runs.** That covers what its entry listed
as not done. Tested twice: alone on the latest `dev` (`b38e3cd` plus the fix, `eab5856`), and on top of the four
open fixes (`aec9ea8`).

**Corrects the 2026-12-27 entry:** its counts (`3 failed, 181 passed`, then `184 passed`) were measured on top of
PRs 9 to 12, not on `dev`. The branch was moved onto `dev` on 2026-12-30. The code change is the same one that
was reviewed: `git patch-id` gives the same id before and after.

Ran with Python 3.13.5, pytest 9.1.1, pyspark 4.1.1 and Java 18. The Spark environment was rebuilt from packages
already saved on the Mac, with downloads off. Run and logged by the lead on Opus 5.6.

Evidence, alone on `dev`: `python -m pytest --runxfail -p tests.verify.no_skip -p no:cacheprovider -q`: `299 passed`.
Evidence, alone on `dev`: `python scripts/local_pipeline.py synthetic`: `PASSED synthetic`; the same with `real`: `PASSED real`.
Evidence, with PRs 9 to 12: the same three commands: `383 passed`, `PASSED synthetic`, `PASSED real`.

Not done: nothing ran on Databricks, so `scripts/verify.py` was not run against the live tables.
