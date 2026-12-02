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

## 2026-12-02 — claude, bronze cell ingestion: the melt and its check, not yet run on the real files

Bronze's route is decided (D3) and its table contract is confirmed by Vishrut (D4). The code for both sides
exists. **No outcome is ticked**: nothing in this entry ran against the real workbooks or a workspace.

This session ran in a cloud container. It had no `data/raw/` (the files are not in git), no
Databricks CLI, no `pyspark`, and gov.uk was blocked by the network proxy, so the real workbooks
could not be fetched to check the 76,124 and 76,130 figures. Everything below was checked against
workbooks generated during the tests.

Written:
- `src/bronze/melt.py`: pipeline code that turns every non-empty cell of every sheet into a row
  (source file, sha256 of the bytes parsed, sheet, 1-based row, column letter, value type, value
  as text). It imports nothing from `src.checks`.
- `scripts/melt_cells.py`: runs the melt over the manifest's workbooks into `data/cells/`
  (git-ignored), prints the manifest row each CSV needs, and fails if a regenerated CSV no longer
  matches the sha256 the manifest records.
- `src/pipelines/bronze.py`: Auto Loader over `*.cells.csv` in the volume, with an explicit
  schema (text except `cell_row`) and `FAILFAST`. **Never run**, and not even imported here, because `pyspark`
  is absent.
- `scripts/verify.py bronze-counts`: the outcome's check, written but **never run**. It compares
  bronze, read back through the warehouse one workbook at a time, against the oracle's cells. It
  decodes values with its own decoder and compares the type tags as a second keyed set, because a
  datetime stored under `text` reads back as the same string. It fails on duplicate cells, a
  sha256 that belongs to no DESNZ workbook, a null value, or a number written as anything but a
  decimal (`float()` accepts `1_100_1000_15_1`). `sql()` now follows result chunks and fails on a
  truncated or short read; reading only the first chunk of a result of about 76,000 rows would have looked
  like missing cells. `first-table` reads through the same `sql()`, so it should be re-run too.
- `sources`: manifest rows for cells CSVs (`derived_from`), checked offline by
  `validate_manifest`, which now also refuses two rows with the same file name (the volume is flat,
  so the comparison was keyed by name and two such rows collapsed silently). The manifest gained
  an empty `derived_from` column. **`sources` was not re-run after this change**; its tick rests
  on the 2026-09-15 run and needs a re-run on Vishrut's machine.

Two bugs, both found by running:
- openpyxl's read-only mode stops at the sheet's stored `<dimension>`. A workbook whose tag claimed
  `A1:B2` returned 2 of its 7 cells, with no error. The melt now calls `reset_dimensions()`, and
  `test_a_wrong_dimension_tag_does_not_lose_cells` builds exactly that file.
- The first ordering test passed even with columns sorted as strings, which puts `AB` before `C`,
  because no row in the generated workbook held both. A mutation run caught this. The workbook now
  has `Notes!C300` and `Notes!AB300`.

Evidence: `python -m pytest --runxfail -p tests.verify.no_skip` — exit 0, 89 passed.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py` —
exit 0, 24 passed. That is the earlier 17 plus `bronze-counts`'s seven, which come from the
dispatch table: unaltered, altered value, missing row, extra row, null→0, null→''.
Evidence: the four named parsing tests — exit 0, 4 passed.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/bronze tests/verify/test_bronze_counts.py`
— exit 0, 61 passed. The expected side comes from the oracle, from what the test workbook's
builder wrote, or from `hashlib`, never from the melt.
Evidence: mutation run over `src/bronze/melt.py`, with the original restored after each. All 9
mutants were caught: no `reset_dimensions()`, a 0 dropped as blank, text stripped, a datetime via
`str()`, a number tagged `text`, floats at six significant figures, `Front page` skipped, a
sha256 of the wrong bytes, and columns sorted as strings (caught once the test above was fixed).
Evidence: `python scripts/melt_cells.py` on a generated workbook and manifest — exit 0, 74 cells
across three sheets. On the real manifest — exit 1, `…2025-flat-format.xlsx does not exist`.
Evidence: `python scripts/verify.py bronze-counts` here — exit 1, `FileNotFoundError` on the 2025
workbook. It fails; it does not pass on nothing.

Still to do, on Vishrut's machine and workspace, in this order:
1. ~~Confirm D4~~: done. Vishrut confirmed it, `bronze_cells` included, on 2026-12-02, before any
   pipeline exists.
2. `python scripts/melt_cells.py`. Check that its per-file totals are 76,124 and 76,130, the
   figures PLAN.md records from openpyxl. If they are not, stop.
3. Add each printed manifest row, one at a time. Upload that CSV to the volume, then run
   `python scripts/verify.py sources`.
4. Create the one pipeline from `src/pipelines/bronze.py`, triggered with no schedule, and run it
   twice.
5. `python scripts/verify.py bronze-counts`. Only its exit 0 ticks the bronze outcome. The
   route outcome ("chosen and recorded") stays unticked until the Auto Loader half has read a CSV
   on Free Edition.

## 2026-12-02 — claude, later: the melt on the real workbooks, and CI for the offline tests

Vishrut asked for the testing to be done here as well. A personal cloud environment,
`factor-ledger-public`, now allows one extra host, `assets.publishing.service.gov.uk`, and this
session downloaded both DESNZ workbooks from the manifest's own URLs into the git-ignored
`data/raw/`. Their sha256 and byte counts match the manifest exactly. That is the third
independent download to agree with the recorded hashes.

On the real files, every cell matches. The checker read the CSVs as data and decoded them itself,
and the oracle read the workbooks with openpyxl in full mode. They agree on all 152,254 cells, in
value and in type. `scripts/verify.py cells-csv` is the new offline check that does this. Run it
before each upload: it needs `data/raw/` but no workspace. No PLAN.md outcome is ticked. The
bronze outcome needs the table, and the route outcome needs Auto Loader to have read a CSV on Free
Edition.

What the real data showed:
- Cell counts are 76,124 (2025) and 76,130 (2026), PLAN.md's own figures. The breakdown is
  Front page 27 + Factors by Category 76,097 for 2025, and 27 + 76,103 for 2026.
- Datetimes are exactly the cells PLAN.md names: 2025 `B17` (2025-06-10T00:00:00), and 2026 `C14`
  (2026-07-10T00:00:00) and `C20` (2027-06-01T00:00:00).
- All 8,740 IDs per file are `text`, never `number`. 176 and 178 cells are real zeros, stored as
  `number`.
- 62 text cells per file carry edge whitespace and are kept exactly: the 60 descriptions PLAN.md
  counts, plus 2 others. No text cell is empty, and none holds a newline, a `"` or a `\`. So the
  Spark CSV hazards in D3 (a quoted `""` read as null, the escape character) cannot arise in
  this data.
- The two releases read as 2025010 and 2026012 from the workbooks' own labels.

The cells CSVs, with byte-identical output on a second run:

| file | rows | bytes | sha256 |
|---|---|---|---|
| `ghg-conversion-factors-2025-flat-format.cells.csv` | 76,124 | 12947105 | `3b2cbe789c25f1640e6ec6c16f0619c8b30d48968114fc94fb4b9178e1fbd7b5` |
| `ghg-conversion-factors-2026-flat-format-revised.cells.csv` | 76,130 | 13587973 | `46889b9e3b6bfd89b014c6f66491b8418a5579eaeb031913ee7409e260146b76` |

These are not in the manifest yet. Each row is added just before its upload, one at a time, so
`sources` is never asked to find a file that is not there. `melt_cells.py` prints both rows.

Added `.github/workflows/tests.yml`. On every push and PR it runs the full offline suite with
`no_skip`, and fails if anything under `data/raw/`, `data/held/`, `data/cells/` or any `.xlsx` is
tracked. It does not deploy and holds no credentials. PLAN.md's Out of scope bars deploying from
Actions, not testing.

Evidence: `curl` of both manifest URLs, then `hashlib.sha256` — `sha256 match`, `bytes match`,
for both.
Evidence: `python scripts/melt_cells.py` — exit 0; totals 76124 and 76130; the sha256s above. A
rerun into another directory gave the same two sha256s.
Evidence: `python scripts/verify.py cells-csv` — exit 0; `expected 152254 rows, actual 152254;
missing 0, extra 0, differing 0`, for the values and again for the types.
Evidence: the same command on a tampered copy of the 2025 CSV, then restored. One value moved by
1e-9 — exit 1, naming `Factors by Category` row 7 column J. One row deleted — exit 1, naming
row 14 column C. One ID tagged `number` — exit 1, `'1_100_1000_15_1' is not written as a decimal`.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip` — exit 0, 96 passed.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py` —
exit 0, 31 passed (`cells-csv` adds 7 generated cases).

Still needs the workspace: steps 3–5 of the list above (manifest rows and uploads, then
`sources`; the pipeline, run twice; `bronze-counts`), and re-runs of `sources` and `first-table`.

## 2026-12-02 — Vishrut (on his machine), re-runs after the checker changed

Reported by Vishrut on this branch. Only the results came back, not the command output.
- `python scripts/verify.py first-table` passed. Its tick holds under the chunk-reading `sql()`.
- `python scripts/verify.py sources` passed, before any cells-CSV manifest row was added. Its
  tick holds under `validate_manifest`.
- `python scripts/melt_cells.py` gave totals of 76,124 and 76,130, the same as the cloud run and
  PLAN.md.

Not yet reported: whether his CSVs' sha256s equal the cloud run's (`3b2cbe78…`, `46889b9e…`), and
`python scripts/verify.py cells-csv` on his machine.

## 2026-12-02 — claude, the pipeline's own code on local Spark, and an empty-string bug fixed before upload

Vishrut asked for everything to be checked here. With PySpark 4.1.1 and Java 21 in a scratch
venv (not in the repo), `scripts/spark_bronze_local.py` executes `src/pipelines/bronze.py` as
written, apart from one swap: `cloudFiles` becomes Spark's own streaming file source with the
same CSV options and schema, because Auto Loader exists only on Databricks. The script refreshes
twice into a checkpointed Parquet table and compares every row with the oracle.

Found: Spark's CSV reader turns a quoted `""` into **null**, because its default `nullValue` is
`""`. No text cell in either DESNZ release is empty, so the real load would not have been
affected. But a future release holding an empty text cell would have put a blank in bronze where
the workbook held a value, which is the CarbonWise bug in another place. `bronze-counts` would
have failed on it, not passed. The fix: `nullValue` is set to U+0000, which no `.xlsx` can hold,
and the melt refuses it. Fourteen awkward text values now round-trip exactly, among them an empty
string, a lone space, quotes, a backslash before a quote, a trailing backslash, CRLF, CR, a comma,
tabs, `null`, `NA`, unicode and a formula-like string.

What this proves, and what it does not: Spark parses the melt's CSVs into exactly the cells
openpyxl reads, the `*.cells.csv` glob ignores the workbooks beside them in the volume, and a
second refresh adds nothing. It says nothing about Auto Loader or Free Edition, so no outcome is
ticked.

Evidence: `python scripts/spark_bronze_local.py real`: exit 0. `refresh 1 appended 152254 rows;
refresh 2 appended 0`; ingested only the two `.cells.csv` files; `bronze cells: expected 152254
rows, actual 152254; missing 0, extra 0, differing 0`, and the same for the types.
Evidence: `python scripts/spark_bronze_local.py synthetic`: exit 0. 74 workbook cells and 14 edge
values, 0 differing.
Evidence: the same with the `nullValue` line removed: exit 1, `key 'empty': expected '', actual
null`.
Evidence: `python -m pytest --runxfail -p tests.verify.no_skip`: exit 0, 97 passed.

Also: both cells-CSV rows are now in the manifest, ahead of their uploads. With them recorded,
`melt_cells.py` on Vishrut's machine fails unless his CSVs are byte-identical to the ones checked
here, so he does not have to compare hashes by eye. Until both files are uploaded, `sources`
reports them as missing. That is expected; it is not a regression.
