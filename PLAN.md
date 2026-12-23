# Factor Ledger

<!-- pulse -->

## What we are building
A Databricks lakehouse for the government emission factors that turn an activity ("12 km by
petrol car") into a footprint ("kg CO₂e"). **This plan is part one: getting the data in and clean.**
The UK's DESNZ conversion-factor flat files for 2025 (v1) and 2026 (v1.2) are uploaded by hand to a
Unity Catalog volume, stored in bronze as every non-empty cell with its file, sheet, row and column,
and parsed into silver — null exactly where the source cell was blank, bad rows quarantined, every
column part two will need already carried. Keeping history, saying what changed between releases,
the job and the bundle are part two, argued once silver is ticked.

## Why
These factors are published once a year as spreadsheets and quietly revised, and every carbon
calculator downstream inherits whatever it copied, whenever it copied it. The flat files carry no
provenance columns, and missing values are easy to turn into zeros that look like measurements —
both found the hard way in CarbonWise, and the publisher's own 2026 v1.2 correction still turns one
6.9 into a 0. A ledger that keeps every release, knows which file and cell each number came from,
and can say exactly what moved between years is a small, real data engineering problem with messy
inputs.

It is also how Vishrut learns Databricks data engineering in public. Part one covers the free
"Get Started with Databricks for Data Engineering" course — a volume, a table by hand, time travel,
loading data, a medallion pipeline — and adds what the course skips: Auto Loader, expectations, and
checks that cannot lie. Four posts: a table by hand (with sources and verify.py's known-bad cases),
bronze (with the Excel-read route), silver (with the parsing tests), and expectations.

## Done looks like
A short list of concrete, checkable outcomes. If you cannot check it, it does not belong here.
Tick one only when its VERIFY passes, not when someone says it is done.

Day 1 opens, before any notebook, with the CLI logged in, DECISIONS.md naming the catalog, schema
and volume path, and a committed manifest outside the git-ignored `data/raw/`, holding only the two
DESNZ files, its path in DECISIONS.md · days 1–2 sources, first table, verify.py's oracle and
known-bad cases, the Excel-read spike · days 3–4 bronze · days 5–6 silver and parsing tests ·
day 7 expectations · day 8 buffer. `scripts/verify.py` does not exist yet; it is built on days 1–2
under the guarantees in Constraints and grows one subcommand per outcome, its known-bad case
written the same day; the known-bad outcome is ticked on day 2 and re-run each time a subcommand
is added.

- [x] Listed recursively, the volume path named in DECISIONS.md holds exactly one file per manifest row, matched by path and sha256; the manifest is the tracked file DECISIONS.md names; each source row has a gov.uk URL, a licence, a date and the sha256 of the local file and PROGRESS.md 2026-09-15; a cells CSV, if that route is chosen, is a row naming its source row's sha256 — `python scripts/verify.py sources`
- [x] The held EPA folder is git-ignored — `git check-ignore -q data/held/epa`
- [x] A notebook-made Delta table's history shows an UPDATE, and the version before it returns openpyxl's value for the updated cell — `python scripts/verify.py first-table`
- [x] Every subcommand in verify.py's dispatch table except job-ui has a known-bad case, fed the oracle's own rows without a workspace, that passes unaltered and fails with its own mismatch naming the altered key; silver-provenance also fails on a null turned into 0 and on a null turned into ''; the exclusion set is exactly {job-ui}, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`
- [x] The route from workbook to cell rows on Free Edition (openpyxl on serverless, or melted locally and uploaded as CSV) is chosen and recorded in DECISIONS.md, with the spike's evidence
- [x] After two refreshes, bronze equals openpyxl's set of (sha256, sheet, row, column, value) for both DESNZ files, 76,124 and 76,130 cells, with no duplicates and no row carrying any other sha256; a value compares as float64 where openpyxl's cell is int or float, as isoformat() text where it is a datetime, as exact text otherwise — `python scripts/verify.py bronze-counts`
- [x] Each DESNZ release has 8,740 silver rows, joined back by file, sheet, row and column: value null exactly where openpyxl sees blank, equal as float64 elsewhere; cell state one of two values named in DECISIONS.md, one where openpyxl's value cell is int or float, the other where it is None; Scope, Level 1–4 and Column Text exact text, null where blank; publisher DESNZ on every row, gas and gwp_basis present, and releases 2025010 and 2026012 read from exactly two stripped "Version:" labels per file — `python scripts/verify.py silver-provenance`
- [x] Named parsing tests pass without a workspace, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/unit/test_parse.py::test_blank_is_null tests/unit/test_parse.py::test_text_value_is_bad_row tests/unit/test_parse.py::test_release_version_sort tests/unit/test_parse.py::test_stale_version_fails`
- [x] A committed 10-row fixture with 3 seeded bad rows, built inside the pipeline into its own tables (never read from the volume) under silver's expectation definitions, puts exactly those 3 in its quarantine under their rule names, and its silver plus quarantine equals its parsed rows — `python scripts/verify.py expectations`

## Part two, argued after silver is ticked
Not started, not scheduled here. Its permanent choices — the columns fed to the snapshot flow, the
type 1 table's key and columns, the bundle target's mode — depend on silver's schema, which is why
they are not decided now. Silver already carries what they will read.

- SCD Type 2 history across releases: 2,890 IDs with two versions, 5,850 with one, and a type 1
  table holding 2026's descriptions (exact text where the cell is text, null across the 9,607 blank
  ones).
- The gold "what changed" table: 2,884 revised, 6 filled, nothing else.
- A Lakeflow Job made by hand, then adopted into a Declarative Automation Bundle
  (`databricks bundle generate`, then `databricks bundle deployment bind`, never `--force`), and a
  refresh check.

## Out of scope
- **The US EPA GHG Emission Factors Hub.** Twelve differently shaped tables stacked on one sheet
  need a parser, not a mapping; it gets its own plan, which must revise `sources` and
  `bronze-counts` first. Silver already carries `publisher`, `gas` and `gwp_basis` so it joins
  without re-keying history.
- **Revised releases within a year** (2026 v1.0 → v1.2). We hold only v1.2, and v1.0 would fail the
  update as stale rather than backfill. A known gap.
- **A live stale-version failure.** On the one pipeline an edited copy reaches bronze before the
  snapshot flow fails, and deleting the file removes no rows. No CLI route is confirmed.
  `test_stale_version_fails` is this plan's only evidence, and it does not show that a raise fails a
  Free Edition update rather than being retried or skipped. Trying it live needs a revision first.
- **Lineage from `system.access.table_lineage`**: system tables are not confirmed on Free Edition.
- **Deploying from GitHub Actions**, until an expiring, non-personal credential is confirmed on
  Free Edition. A personal token in a GitHub secret could burn the quota or delete the volume.
- **Expectation counts from the pipeline event log** — not confirmed on Free Edition; the
  quarantine table is the evidence.
- Fetching sources from inside Databricks — Free Edition's outbound access does not reach gov.uk.
- Committing the raw spreadsheets; provenance is recorded, the files are not.
- The LLM step (`ai_query` classifying free-text activities) — its own plan, once model access on
  Free Edition is confirmed.
- Streaming; full refreshes as a test loop (parsing is tested locally with pytest).
- Dashboards or apps beyond one SQL query per table; paid tiers, other clouds, Terraform;
  commercial use — Free Edition is not licensed for it.

## Constraints
- **Databricks Free Edition:** serverless compute only, one active pipeline per type, at most 5
  concurrent job tasks, daily quotas that stop compute when exceeded. Bronze and silver live in one
  pipeline, and only one pipeline ever exists. The pipeline is triggered, never continuous, and no
  pipeline or job has a schedule or a file-arrival trigger; every update is started by hand or by
  `databricks bundle run`.
- **Current APIs, not the tutorials':** `from pyspark import pipelines as dp` (not `import dlt`);
  expectations via `@dp.expect_*`; Auto Loader (`cloudFiles`) over the volume; Lakeflow Jobs.
- **Decided in DECISIONS.md before the step that first creates what they name, because changing
  them afterwards means a full refresh from every snapshot:** before the first upload, the catalog,
  schema and volume path, and the manifest's path; before the first pipeline run, the table names,
  the two cell-state values, and the snapshot version integer, with year and version read beside
  the `Year:` and `Version:` labels, as `year × 1000 + round(Decimal(str(version)) × 10)`, rejecting
  a version with more than one decimal place or of 100 or more (2025 v1 → `2025010`, 2026 v1.2 →
  `2026012`). Part two decides its own before the SCD2 table exists.
- **Parsing reads the workbook's own types.** Whether a value is a number comes from openpyxl's
  cell type, never from whether its text parses — `float('1_100_1000_15_1')` is 11001000151.0, so
  every DESNZ ID would pass as a number. A text value cell is a bad row under its rule name, never
  0 and never null; `test_text_value_is_bad_row` asserts that beside a numeric control. Datetimes
  are written as `isoformat()`. Version and year labels are found by exact match after stripping
  whitespace, exactly two per file, both agreeing; the year must equal the one in the
  `GHG Conversion Factor <year>` header — never the filename or any date. Descriptions are stored
  and compared as exact text, never stripped (60 cells per file carry edge whitespace), and null
  across the 9,607 blank ones. The data row range is derived, from the header row to the last
  non-null ID before `END`.
- **Silver carries part two's columns from the start:** ID, value, cell state, the release integer,
  publisher, gas, gwp_basis, UOM, GHG/Unit, and Scope, Level 1–4 and Column Text as exact text,
  null where blank — so part two reads silver and never changes it.
- **verify.py is trustworthy or it is worthless.** Every subcommand compares through one shared
  keyed-compare function and one shared oracle, which reads the xlsx with openpyxl after checking
  their sha256 and imports nothing from the pipeline; it compares keyed sets, not counts, and
  numbers as float64; prints its row range, the expected and actual numbers, the update it read and
  the first mismatching keys; exits non-zero on a missing file or credential, zero rows or any
  exception; and rejects data from runs older than the newest commit touching any path except
  PLAN.md, TASKS.md, PROGRESS.md, DECISIONS.md and README.md. Known-bad cases are generated from its
  dispatch table and run offline on the oracle's own rows. The `no_skip` pytest plugin that fails on
  skips is loaded with `-p`, so deleting it fails the command.
- **Files reach the volume one manifest row at a time**, never by copying a folder, and
  `python scripts/verify.py sources` passes before any pipeline update starts. Until the EPA plan is
  frozen, the two EPA spreadsheets live in `data/held/epa/`, outside `data/raw/` but in the same
  backup.
- **The checks run on Vishrut's machine**, not in CI or a fresh clone: they need `data/raw/` (not in
  git) and a workspace login. `data/raw/` is also backed up outside git, because the volume goes
  with an inactive Free Edition account and old releases leave gov.uk.
- **Credentials never enter the repo.** The CLI authenticates with OAuth, or with a personal access
  token Vishrut creates and stores himself.
- **Licences travel with the data.** DESNZ factors are Open Government Licence v3.0 and need
  attribution.
- **Git:** `main` and `dev`; feature branches start from the latest `dev`, rebase onto it, and reach
  it by PR. Nothing is pushed to `dev` or `main` directly.
- **Every number in a post or README is one a VERIFY above produced.**

PLAN FROZEN: 2026-09-15 — agreed by data engineer, learner, skeptic, tester, after four rounds and a
split. Signed Vishrut ("do half", 2026-09-15).

### data engineer · round 1

**Observed in the files** (openpyxl, read-only, 2026-09-15)
- DESNZ 2025/2026: sheets `Front page`, `Factors by Category`. Title rows 1–5, header row 6, data 7–8746, blank 8747, `END` at 8748. That is 8,740 factors each. The value header carries the year (`GHG Conversion Factor 2025` / `…2026`).
- `ID` (five-part, e.g. `1_100_1000_15_1`) is unique, with the same set on the same rows in both years. 1,962 IDs were relabelled (Level 2, Level 3, Column Text), e.g. "HGV (all diesel)" → "HGV (non-refrigerated, all diesel)". UOM, GHG/Unit and Scope never changed.
- Values are numbers or blank, never strings. Blanks go 1,712 → 1,706 and zeros 176 → 178. 2,890 values differ, including blank→0 (`19_500_5051_15_1`) and 6.9→0 (`3_201_2345_3_1`).
- 2026 is "Version: 1.2" (updated 2026-07-10), fixing factors "reported as 0 rather than left blank". We hold only v1.2.
- 514 DESNZ rows are `kWh (Net CV)`/`kWh (net)`, which is energy, not emissions. Neither DESNZ workbook states a GWP basis anywhere.
- EPA 2024/2025: one sheet holding 12 stacked tables, each shaped differently (section sub-headers, repeated unit rows, wide CO2/CH4/N2O columns). Tables 11–12 are GWP lookups. Table positions shift between years.
- EPA values are per gas in native units (kg CO2/mmBtu, g CH4/vehicle-mile, lb CO2/MWh), GWP "AR5". 183 `NA` strings, five text `"0"`s (2024), and 106/110 carry-down rows with a blank vehicle type. 2025 adds a `Grid Gross Loss (%)` column, and model years roll (`2007-2021` → `2007-2022`). There is no factor ID and no version number, only "Last Modified".

**Objections**
1. **Line 38, SCD2.** Key on `(publisher, ID)` and track history on value and unit only, with descriptions updated in place. Otherwise the 1,962 relabels become false versions or removed-plus-added pairs. The snapshot version is `(year, version)`, not the year.
   - [ ] After DESNZ 2025 then 2026, an ID gets a second version only if its value or blank-state changed, and a relabel-only ID keeps one version — `python scripts/verify.py scd2`
2. **Revised releases (line 38 assumes one per year).** v1.2 must supersede 2026's original, not arrive as a new year. We do not hold 2026 v1.0: fetch it if still published, else record the gap in DECISIONS.md.
   - [ ] Loading 2026 v1.0 then v1.2 closes only the factors the revision changed, and labels them revision — `python scripts/verify.py revision`
3. **Lines 8 and 35, bronze.** Header-inferring Excel reads trip on the title rows, the `END` row, the year-named column and EPA's stacked tables, and "each spreadsheet's own" count is undefined. Store every non-empty cell as text with file, sheet, row and column for both publishers. That is lossless, keeps blank, `"0"` and `NA` distinct, and leaves parsing to silver.
   - [ ] Bronze holds every non-empty cell of every uploaded sheet as text with file, sheet, row and column, matching an openpyxl count — `python scripts/verify.py bronze-counts`
4. **Line 43, "confined to its source mapping".** EPA needs a parser, not a mapping: per-table specs, carry-down, melting gases, no ID, drifting positions, rolling model-year labels. Scope EPA to Tables 1, 2, 6 and 7, find tables by title text, key on `(table, label, gas, unit)`, and load Tables 11–12 as a GWP reference.
   - [ ] EPA Tables 1, 2, 6 and 7 (2024, 2025) load into the DESNZ silver schema, located by title not row number, each value matching its source cell — `python scripts/verify.py epa`
5. **Lines 36 and 40, units, GWP, empty-versus-zero.** Never convert EPA gases to CO2e silently. Carry `gas`, `value_unit`, `gwp_basis` (`AR5` for EPA, null for DESNZ because its file is silent) and `factor_kind` (emission or energy). The publisher confuses blank and 0 even after its fix, so silver can only promise null exactly where the cell was blank or `NA`.
   - [ ] Silver is null exactly where the source cell was blank or NA, text zeros become numbers, and every row carries cell state, file sha256, sheet, row, column and release — `python scripts/verify.py silver-provenance`
6. **Line 39, "what changed".** Added/removed/revised hides this data's real changes. Add filled (blank→value), emptied (value→blank) and relabelled, keyed on ID, with releases paired by `(year, version)`.
   - [ ] Gold classifies every ID as added, removed, revised, filled, emptied or relabelled, matching a pandas diff keyed on ID — `python scripts/verify.py changes`

**Agree**
Hand upload with a sha256 manifest (line 34). Quarantine, not drop (line 37). Parsing unit-tested without a workspace (line 40). The Excel-read spike first (line 33). DESNZ before EPA. AUTO CDC from snapshot is the right primitive for yearly snapshots.

TURN: learner

### learner · round 1

**Course mapping** (both pages fetched 2026-09-15)
- The course (3 hours) lists topics, not modules: workspace/Unity Catalog/notebooks; Delta tables; INSERT/UPDATE/DELETE; time travel; ingesting with CTAS, Upload UI and COPY INTO; a medallion pipeline; Lakeflow Jobs; declarative pipelines as *bonus*.
- Not listed: Auto Loader, expectations, SCD2/AUTO CDC, bundles, CI. The plan's core (line 8) starts where the course ends.
- Exam outline: Platform 6%, Ingestion 21%, Transformation 22%, Jobs 16%, CI/CD 10%, Troubleshooting 10%, Governance 15%.

**Objections**
1. **No first hour (lines 33–35).** The plan jumps from a spike to Auto Loader in a pipeline. He never makes a table by hand, runs UPDATE or time-travels, which are the course's first topics. Add before line 35:
   - [ ] DESNZ 2025 uploaded to a volume becomes a Delta table made by hand in a notebook, is changed once with UPDATE, and time travel reads the version before the change — `python scripts/verify.py first-table`
   The spike (line 33) and manifest (line 34) happen in the same session and share its post. The manifest alone is not postable.
2. **Data engineer's objection 3 makes bronze three new things at once**: a pipeline, Auto Loader, and a cell-melt parser for two publishers. Keep the cell model, DESNZ only. EPA cells land with EPA.
   - [ ] Bronze holds every non-empty cell of both DESNZ files as text with file, sheet, row and column, loaded by Auto Loader in a pipeline, matching an openpyxl count — `python scripts/verify.py bronze-counts`
3. **Line 40, pytest, sits after gold.** The parsing it tests is written for silver, so test it there, before SCD2 is built on it. It shares silver's post.
4. **Lines 41–42 put the bundle before any job.** The course teaches Jobs, and only the exam covers bundles. Make the job by hand, then express it in the bundle:
   - [ ] A Lakeflow Job created in the workspace UI runs the pipeline end to end on Free Edition and succeeds — `python scripts/verify.py job-ui`
5. **Data engineer's objection 2 (revision) is a second SCD2 lesson and depends on a file we may not be able to get.** Defer it. The 2025→2026 SCD2 post already teaches the idea.
6. **Line 43 plus the data engineer's objection 4: EPA is the largest step and teaches the least Databricks.** Carry-down and gas melting are Python parsing, and four tables plus GWP is days of it. Take Table 1 only. Tables 2, 6 and 7 and the GWP reference are stretch.
   - [ ] EPA Table 1 (2024, 2025) loads into the DESNZ silver schema, located by title text, each value matching its source cell — `python scripts/verify.py epa-table1`
7. **Line 45, lineage, comes last, but Governance is 15% of the exam.** Look at it the day gold first exists, and post it with that step.
8. **Realism.** A beginner will not finish 15 outcomes in two weeks. Objections 5 and 6 leave about 12 outcomes in 10 posts.

**Agree / disagree with data engineer**
Agree with objections 1, 5 and 6 and with his "Agree" list, because they add columns, not concepts. Agree with objection 3, narrowed to DESNZ. Objection 4: yes to a parser, no to four tables now. Objection 2: yes to the model, not yet.

**Suggested phase order**
1. first-table + excel-read + sources: day 1–2
2. bronze-counts (DESNZ, Auto Loader, pipeline): day 3–4
3. silver-provenance + pytest: day 5–6
4. expectations (quarantine, event log): day 7
5. scd2 (2025→2026): day 8–9
6. changes + lineage: day 10
7. job-ui: day 11
8. bundle deploy + bundle run: day 12
9. ci: day 13
10. epa-table1: day 14
Stretch: revision, then EPA Tables 2/6/7 and GWP reference.

TURN: skeptic

### skeptic · round 1

**Confirmed / not confirmed** (three pages fetched 2026-09-15)
- Confirmed, *free-edition-limitations*: serverless only; one active pipeline per type; 5 concurrent job tasks; over quota, compute is off for the rest of the day ("in extreme cases" the month); outbound limited to trusted domains that are not listed; inactive accounts may be deleted.
- Not confirmed, *free-edition-limitations*: event log, lineage/system tables, bundles, OAuth, PATs, service principals (none mentioned); whether gov.uk, epa.gov or PyPI are trusted.
- Confirmed, *formats/excel*: Runtime 17.1+; Auto Loader `cloudFiles.format = excel`, no schema evolution; one sheet per read; single header row; `dataAddress` ranges.
- Not confirmed, *formats/excel*: serverless, pipelines, "GA" (none appear on the page); reading cells as text with positions.
- Confirmed, *ldp/cdc*: snapshot flow is Python-only; CDC needs serverless or Pro/Advanced pipelines; example snapshot versions are integers, processed ascending, and an out-of-order snapshot is skipped.
- Not confirmed, *ldp/cdc*: Free Edition by name; `track_history_*` on the snapshot flow.

**Objections**
1. **Line 33 vs data engineer 3.** The native reader is not documented to emit cells with positions, so bronze-as-cells really needs openpyxl on serverless (PyPI reachability not confirmed). The spike must test that, not native Excel. Fallback: melt cells locally (pure Python, pytest), upload a cells CSV beside the xlsx, Auto Loader reads CSV.
   - [ ] A Free Edition serverless pipeline turns one uploaded DESNZ workbook into cell rows, or the local-melt CSV fallback is chosen and recorded in DECISIONS.md — `python scripts/verify.py excel-read`
2. **Line 37, event log** is not confirmed. Make the quarantine table itself the evidence; event-log counts become stretch.
   - [ ] Rows failing an expectation land in a quarantine table naming the rule and pipeline update, and none reach silver — `python scripts/verify.py expectations`
3. **Data engineer 1.** Without confirmed `track_history_*`, feed the snapshot only ID, value, unit and cell state; descriptions go to an SCD1 table. If AUTO CDC will not run on Free Edition, SCD2 by MERGE costs a day. Either way drop "relabelled" from data engineer 6.
4. **Line 44 (CI) and data engineer 2 (revision).** Move both out. Revision cannot be backfilled later anyway: v1.0 loaded after v1.2 is skipped as out of order.
5. **Line 43 / learner 6.** EPA on day 14 spends the only buffer, and one quota shutdown eats it. Move EPA out, but put `publisher` in the key and nullable `gas`, `gwp_basis` in silver now — a key column added later means re-keying all SCD2 history.
6. **Learner 4.** If "active" counts existing pipelines, the bundle's pipeline collides with the UI-made one. job-ui must reuse or delete that pipeline, and the bundle keeps one target.

Out of scope, exact bullets:
- The EPA hub. It gets its own plan; silver keeps `publisher`, `gas` and `gwp_basis` so it joins without a re-key.
- Revised-release handling (2026 v1.0 → v1.2) and the "relabelled" change class.
- Deploying from GitHub Actions, until an expiring, non-personal credential is confirmed on Free Edition.
- Full refreshes as a test loop; parsing is tested locally with pytest.

**Irreversible choices**
- SCD2 key and version: `(year, version)` must become one sortable integer (e.g. `2026012` for 2026 v1.2). Changing either needs a full refresh from every snapshot.
- Catalog, schema and table names live in the bundle; renaming is a full refresh. Decide them in DECISIONS.md before the first run.
- Raw xlsx are the source; cells are derived. The volume dies with an inactive account and old releases leave gov.uk, so `data/raw/` needs a backup outside git.

**(d) CI secret.** A GitHub secret is not in the repo, so the constraint holds in letter. But the credential would likely be Vishrut's personal PAT with his full workspace rights (service principals not confirmed). Leaked, it can burn the quota (compute off for a day or a month), delete the volume, or misuse the account against its terms. Hence objection 4.

**Agree / disagree**
Data engineer: agree 1, 5 and the manifest; 3 yes, but its runtime is unproven (objection 1); 4 no, EPA out. Learner: agree 2, 5, 7, 8; 6 cut further, to nothing.

TURN: tester

### tester · round 1

**Probed** (openpyxl, read-only, 2026-09-15). No formulas. Non-empty cells: DESNZ 76,124 (2025) and 76,130 (2026), counting both sheets. The 2025 XML stores 3,529 numbers in E-notation, so compare text and you get false failures. Over rows 7–8746 I count 1,711 and 1,705 blanks, one fewer each than the data engineer's figures: an oracle count is only as good as its row range. Keyed on ID: 2,884 revised, 6 filled, nothing added, removed or emptied. EPA `Table 1` sits at row 14 (2024) and row 12 (2025). `data/raw/` is gitignored, so none of these checks runs in CI or from a clean checkout.

**Outcome-by-outcome**

| outcome | how it lies | verdict |
|---|---|---|
| excel-read (plan, skeptic 1) | any DECISIONS.md entry passes | plain words |
| sources | volume hash compared with itself; `licence: TODO` | sharpen |
| bronze-counts (all) | "own count" is undefined; counts match while cells are wrong | sharpen |
| silver-provenance (plan, DE) | silver empty or all null | sharpen |
| expectations (plan, skeptic) | nothing fails, quarantine empty | sharpen |
| scd2 (plan, DE) | one hand-picked ID; a rerun adds versions | sharpen |
| revision (DE) | v1.0 not held | defer |
| changes (plan, DE) | the "independent" diff reuses the parser | sharpen |
| pytest | one trivial test | sharpen |
| bundle deploy | runs no code | keep (claims only deploy) |
| bundle run | empty volume, 0 rows | sharpen |
| first-table, job-ui (learner) | two writes also give history; "UI" can't be seen | sharpen |
| epa, epa-table1 | same title search as pipeline | sharpen |
| ci, lineage | `gh run list` exits 0 on failure; DECISIONS.md hatch | sharpen |

**Sharpened outcomes**
- [ ] Each manifest row has a gov.uk or epa.gov URL, a licence and a date, and one sha256 shared by the local file, the volume copy and PROGRESS.md 2026-09-15 — `python scripts/verify.py sources`
- [ ] After two refreshes, bronze equals openpyxl's set of (sha256, sheet, row, column, value) for both DESNZ files, 76,124 and 76,130 cells, with no duplicates — `python scripts/verify.py bronze-counts`
- [ ] Each DESNZ release has 8,740 silver rows, joined back by file, sheet, row and column: null exactly where openpyxl sees blank, equal as float64 elsewhere — `python scripts/verify.py silver-provenance`
- [ ] A committed 10-row fixture with 3 seeded bad rows puts exactly those 3 in quarantine under their rule names, and silver plus quarantine equals parsed rows — `python scripts/verify.py expectations`
- [ ] After loading 2025, then 2026, then a repeat refresh, 2,890 IDs have one closed and one current version and 5,850 have one, including every relabel-only ID — `python scripts/verify.py scd2`
- [ ] Gold "what changed" equals verify.py's own openpyxl diff ID by ID, with old and new values: 2,884 revised, 6 filled, nothing else — `python scripts/verify.py changes`
- [ ] Named parsing tests pass without a workspace — `pytest tests/unit/test_parse.py::test_blank_is_null tests/unit/test_parse.py::test_text_zero_is_number tests/unit/test_parse.py::test_release_version_sort`
- [ ] The refresh job's newest run, started after the checked-out commit, succeeded and left gold at the oracle's row count — `python scripts/verify.py refresh`
- [ ] A notebook-made Delta table's history shows an UPDATE, and the version before it returns openpyxl's value for the updated cell — `python scripts/verify.py first-table`
- [ ] A job the bundle did not deploy ran the pipeline and succeeded, and that update wrote rows — `python scripts/verify.py job-ui`
- [ ] EPA Table 1 silver equals the cells at verify.py's hardcoded per-year addresses (title row 14 in 2024, 12 in 2025) — `python scripts/verify.py epa-table1`
- [ ] `system.access.table_lineage` links the volume through bronze and silver to both gold tables — `python scripts/verify.py lineage`
- [ ] The deploy workflow's run for main's current head sha concluded success — `python scripts/verify.py ci`
- Plain words, no command: the Excel-read spike's result is in DECISIONS.md (bronze-counts is the proof); the job was made in the UI; lineage, if system tables are absent.

**What verify.py must guarantee**
- It reads the xlsx with openpyxl, after checking their sha256, and imports nothing from the pipeline.
- A missing file or credential, zero rows or any exception exits non-zero. Nothing is skipped.
- It compares keyed sets rather than counts, and numbers as float64.
- It prints the expected and actual numbers, the update it read, and the first mismatching keys.
- Every comparison has a known-bad pytest fixture that must fail it.
- It rejects data from runs older than the checked-out commit.

**Agree / disagree**
- Data engineer 3: agree, but fix the oracle's row range in verify.py.
- Learner 1 and 4: agree, minus the "UI" claim.
- Skeptic 1: disagree. Drop the DECISIONS.md hatch.
- Skeptic 2: a quarantine table needs a seeded fixture.
- Skeptic 4: agree.

TURN: convener (round 1 complete)

### convener · after round 1

The plan body above was revised from round 1. The four critiques below it are unchanged.

**Accepted**
- Data engineer 1: key `(publisher, ID)`, history on value, unit and cell state; descriptions go to
  a type 1 table (skeptic 3). Relabel-only IDs keep one version.
- Data engineer 3, narrowed to DESNZ (learner 2): bronze as cells. Skeptic 1's point that the route
  is unproven on serverless stands, so the spike decides the route — but, per the tester, the spike
  is a plain-words outcome and `bronze-counts` is the proof, whichever route wins. No escape hatch.
- Data engineer 5: null exactly where blank or `NA`, full cell provenance; `publisher`, `gas` and
  `gwp_basis` carried now (skeptic 5) so EPA never forces a re-key.
- Data engineer 6, in part: the tester's probe shows only revised and filled occur for 2025 → 2026,
  and the check asserts "nothing else", so emptied, added and removed are covered by being zero.
- Learner 1, 3, 4, 7, 8: a first table by hand; pytest beside silver; a job made in the UI before
  the bundle; lineage the day gold exists; the list cut to twelve checked outcomes.
- Skeptic 2 with the tester's fixture: the quarantine table is the evidence. Skeptic 4, 5, 6 and the
  irreversible choices: revision, EPA and CI out; one pipeline at a time; key, version integer and
  names decided in DECISIONS.md first; `data/raw/` backed up.
- Tester: every sharpened command adopted, the DECISIONS.md hatches removed, and verify.py's
  guarantees written into Constraints.

**Rejected or deferred, and why**
- Data engineer 2 (revision outcome): we do not hold 2026 v1.0, and the snapshot flow would skip it
  if we found it later. Out of scope, named as a gap.
- Data engineer 4 and learner 6 (EPA tables): the largest step, the least Databricks, and on day 14
  it spends the only buffer. Its own plan.
- The tester's `ci` outcome: CI deployment itself is out, for skeptic 4's credential risk.
- The "relabelled" change class (data engineer 6): depends on history settings not confirmed for
  the snapshot flow (skeptic 3).

**Open for round 2**
- The 2025 file's version number is not yet known; `2026012` assumes the version string maps to an
  integer the same way for both years.
- The data engineer and tester disagree by one on blank counts (1,712 vs 1,711 for 2025). verify.py
  fixes and prints its row range; which range is right?
- If `system.access.table_lineage` does not exist on Free Edition, the lineage outcome becomes plain
  words by revising this plan — not by a hatch in the check.

TURN: data engineer · round 2

### data engineer · round 2

**New objections**
1. **Line 41, bronze-counts: no text form for dates.** Constraints fix numbers as float64, but the Front pages also hold cells openpyxl turns into datetimes because of their number format: 2025 `B17`, 2026 `C14` and `C20`. Bronze stores text, so a melt writing `str(datetime)` and a check writing ISO dates disagree on 3 cells while every count still matches.
   - [ ] After two refreshes, bronze equals openpyxl's set of (sha256, sheet, row, column, value) for both DESNZ files, 76,124 and 76,130 cells, with no duplicates, numbers compared as float64 and datetimes as ISO 8601 text — `python scripts/verify.py bronze-counts`

**Open questions settled** (openpyxl 3.1.5, read-only, 2026-09-15)
1. **Version.** 2025 `Front page` `B5` and `B16` hold the number `1` (an int, format `0.0`, shown "1.0"), updated `B17` = 2025-06-10. 2026 holds the float `1.2` in `C5` and `C13`, updated `C14` = 2026-07-10. It is a number, never the text "Version: 1.2", and the labels move from column A to column B between years. So the parser must find the `Version:` label, not a fixed address, and require both copies to agree. Read literally, "year × 1000 + version" gives 2026001.2. The rule is **year × 1000 + round(Decimal(str(version)) × 10)**, rejecting a version with more than one decimal place: 2025 → `2025010`, 2026 v1.2 → `2026012`. That sorts correctly for 0.0–99.9. A "1.10" cannot exist as a distinct number: it is stored as 1.1 and would sort below 1.9. Within-year revisions are out of scope, so reject rather than guess. `test_release_version_sort` should cover int `1` and float `1.2`.
2. **Blanks.** Counted in column J (`GHG Conversion Factor <year>`), with blank meaning openpyxl returns `None`. Neither workbook has an empty or whitespace-only string in any cell, so the definitions agree. Rows 7–8746: **1,711 / 1,705**. Rows 7–8747: 1,712 / 1,706. My round-1 count ran into row 8747, the empty separator row above `END` (8748), which is not a factor. **The tester is right.** verify.py should derive the range rather than hardcode it: from header row 6 down to the last non-null ID before `END`. The drop of 6 equals the filled count, with none emptied.

**Figures in the body**
- 76,124 / 76,130 non-empty cells (line 41): match. These are non-`None` cells across both sheets, 27 + 76,097 and 27 + 76,103.
- 8,740 rows per release (line 42): match. The IDs are unique, with the same set on the same rows.
- 2,884 revised + 6 filled, nothing else (line 46): match, compared as float64. 0 emptied, added or removed, and 0 UOM changes.
- 2,890 with two versions / 5,850 with one (line 45): match, and 2,890 + 5,850 = 8,740.
- `2026012` (line 82): matches the rule above. No figure in the body is wrong.

TURN: learner · round 2

### learner · round 2

**New objections**
1. **Lines 35 and 83–88: verify.py has no time slot.** Ten subcommands, each with an oracle, keyed float64/ISO comparison, diagnostics, a freshness check and its own known-bad fixture, add up to two or three beginner days of Python with no Databricks in them. The plan hides that work "alongside" each outcome. Work with no slot and no tick is what a learner skips on a deadline. Replace line 88's last clause with:
   "every subcommand compares through one shared keyed-compare function and one shared oracle; that function's known-bad fixtures (missing, extra and duplicate key; a changed float64; blank versus 0; a non-ISO date) must make it fail, and each subcommand adds one case to `tests/verify/test_known_bad.py` that alters one oracle row and must fail."
   Add after line 39:
   - [ ] Every known-bad fixture makes its comparison fail, without a workspace — `pytest tests/verify/test_known_bad.py`
2. **Line 29, "Each outcome is one build-in-public post."** That now means thirteen posts, and several of them teach nothing about Databricks. Replace with: "Each post covers one Databricks concept and the outcomes that prove it: the Excel-read spike goes out with bronze, parsing tests with silver, lineage with changes, and refresh with the bundle."
3. **Line 75, "adopts or replaces".** This leaves a choice open at the step where a beginner is least sure. Replacing means deleting the pipeline he made by hand, and the tables it published go with it. Adopting teaches more: `databricks bundle generate` writes the YAML from what he already built, so the UI step pays for itself. Replace the sentence with: "the bundle adopts the pipeline and job made by hand (`databricks bundle generate`, then `databricks bundle deployment bind`); if either fails on Free Edition, both are deleted and redeployed from the bundle, recorded in DECISIONS.md."

**Answers**
1. Yes. It is bigger than any single pipeline step, and it breaks the ten-day estimate. The smallest version is objection 1. The tester's guarantee still holds, because every comparison must still fail on bad data. The difference is that one shared function gets thorough tests and each subcommand adds one cheap altered-row case.
2. Keep it. "Clicked it, then turned it into code" is the clearest story in the series. But settle the choice (objection 3).
3. Yes. Upload, table, UPDATE and time travel all fit in the first hour, though the tick waits for verify.py on day 2. These teach nothing about Databricks: the parsing tests, the local-melt route, the version rule, and `changes` (a second gold table). None needs its own post.
4. No. Bronze means a pipeline, Auto Loader, the melt, ISO dates and reruns that add no duplicates: two days. Silver, plus finding the `Version:` label, the Decimal rule and the parsing tests: two days.

**Phase order** (line 35 becomes "about twelve working days plus two days' buffer")
1. Day 1: sources and first-table in the workspace; verify.py's oracle, keyed compare and known-bad fixtures
2. Day 2: those checks pass; Excel-read spike. Post 1
3. Days 3–4: bronze-counts. Post 2
4. Days 5–6: silver-provenance and parsing tests. Post 3
5. Day 7: expectations. Post 4
6. Days 8–9: scd2. Post 5
7. Day 10: changes and lineage. Post 6
8. Day 11: job-ui. Post 7
9. Day 12: bundle generate, bind, deploy, then refresh. Post 8
10. Days 13–14: buffer (one quota shutdown)

TURN: skeptic · round 2

### skeptic · round 2

**New objections**
1. **Learner r2 objection 3, "both are deleted and redeployed".** Deleting a pipeline drops the tables it publishes, SCD2 history included. That is the full refresh from every snapshot that lines 80–81 exist to avoid, paid from the quota. Nor does a failed job bind justify deleting a pipeline that bound. Replace line 75's last sentence with:
   "After job-ui is ticked, the bundle adopts the pipeline and job made by hand (`databricks bundle generate`, then `databricks bundle deployment bind`, never `--force`), using the catalog and schema in DECISIONS.md with no per-target schema. If the pipeline will not bind, it is deleted before the bundle deploys its own, its tables are rebuilt from every snapshot, and DECISIONS.md records it. A job that will not bind is deleted alone."
2. **Line 82 with data engineer r2 answer 1.** The integer is the snapshot's only identity, and line 17 says releases are "quietly revised". A same-version re-upload, or a 2025 correction arriving after `2026012`, is skipped while the update stays green. Add to Constraints:
   "The snapshot source fails the update, never skips, when the volume holds an unprocessed sha256 whose version integer is at or below the latest processed one. The integer comes from the cell's float, not its stored text, and versions of 100 or more are rejected."
   - [ ] Named parsing tests pass without a workspace — `pytest tests/unit/test_parse.py::test_blank_is_null tests/unit/test_parse.py::test_text_zero_is_number tests/unit/test_parse.py::test_release_version_sort tests/unit/test_parse.py::test_stale_version_fails`
3. **Line 35, learner r2 schedule.** The buffer is not honest (answer 2). Delete line 47 and add to Out of scope:
   "- **Lineage from `system.access.table_lineage`**: system tables are not confirmed on Free Edition. It is stretch, tried only after `refresh` is ticked."

**Answers**
1. All five commands exist. `generate` will "Generate bundle configuration from existing Databricks resources". `pipeline` takes `--existing-pipeline-id` and `job` takes `--existing-job-id`, with `--key`. Both download notebooks to `src`, and `-f` will "Force overwrite existing files". `deployment` lists `bind`, `migrate` and `unbind`. `bind KEY RESOURCE_ID` takes `--auto-approve` and `--force-lock`, and warns: "manual changes made in the workspace UI may be overwritten on deployment." A one-step `--bind` appears in the examples but in neither subcommand's flag list, so use `bind`. Each command needs a bundle root and a login. Adopting is safe on Free Edition, because bind creates nothing and one pipeline exists throughout. The fallback is safe only as delete, then deploy. They cannot coexist: deploying first either hits "one active pipeline per type" (existing vs running is still unconfirmed) or fails writing tables the first pipeline owns (one pipeline per table; not re-checked).
2. No. The learner prices verify.py at two or three days but schedules it inside day 1, which is about a day short. A quota shutdown costs a day, and a pipeline-bind fallback means a full rebuild. That is three days against two. Move `lineage` to stretch (objection 3), and run generate and bind on day 11 beside job-ui so a fallback still has day 12.
3. Ascending order is fine (`2025010` < `2026012`). What breaks is the skip: it is silent, and a quiet same-version revision maps to the same integer (objection 2).
4. Binding makes line 48's "a job the bundle did not deploy" false for good, so tick job-ui first. A `mode: development` target renames adopted resources `[dev …]`. The learner's added outcome makes 14 lines, against the convener's twelve.

TURN: tester · round 2

### tester · round 2

**Probed** (read-only, 2026-09-15: openpyxl on both DESNZ files, `databricks … --help`, local pytest 6.2.5)

**New objections**
1. **Line 48, job-ui (skeptic r2 answer 4).** No command stays true once the job is bound. `jobs get` then shows a bundle-managed job, and neither `get-run` nor `list-runs` records who deployed the job at run time. Job run history is also documented as kept for 60 days (not confirmed on Free Edition), so re-reading the day-11 run fails around day 71 even without a bind. This outcome has to be plain words, captured once, before the bind.
2. **Line 87, "rejects data from runs older than the checked-out commit"** (my round-1 guarantee, now applied to every check). Every later PROGRESS.md or tick commit then fails all the workspace outcomes until the pipeline reruns and spends quota. Anchor freshness to the newest commit that touches pipeline or bundle code.
3. **Learner r2, `test_known_bad.py`.** pytest exits 0 when tests are skipped or xfailed. 6.2.5 has `--runxfail` but no flag that fails on skips. A comparison that always fails also passes every known-bad case, and so does an unrelated `KeyError` or one altered row shared by all subcommands. The fix: generate the cases from verify.py's list of subcommands. Each case first passes on the unaltered oracle, then must raise the comparison's own mismatch naming the altered key. Load the no-skip guard with `-p` (not run here), so deleting it fails the command.
4. **Skeptic r2 objection 2, `test_stale_version_fails`.** It proves only that a function raises when handed a fake latest version. It does not show that the flow passes that version on Free Edition, or that a raise fails the update rather than being retried or skipped. Proving it live costs one failed update on the only pipeline, so it becomes plain words. The unit test should still assert its own exception naming both integers, alongside a newer-version control.
5. **Data engineer r2, bronze-counts.** (a) If "number" means "the bronze text parses", every ID counts as one. `float('1_100_1000_15_1')` is 11001000151.0, and all 8,740 IDs parse this way in both years, so a bronze `11001000151` would pass. The type has to come from openpyxl's cell. (b) Both `2025-06-10` and `2025-06-10T00:00:00` are ISO 8601, so the check must name one form. Dates confirmed: 2025 B17; 2026 C14 and C20.
6. **Data engineer r2, version label.** In 2025 the label is A5 `'Version:'` but A16 `'Version: '`, with a trailing space. An exact match finds one copy, so "both agree" passes without a second copy to compare. A substring match hits A1 and A8 ("Conversion") and 2026 D14. No outcome checks the integers: 2025001 would still sort below 2026012 and pass everything, and line 80 makes that mistake permanent.
7. **Line 42, "columns present".** Columns that are all null still pass, yet `publisher` is half of the key that can never change.

**Replacement lines**
- [ ] After two refreshes, bronze equals openpyxl's set of (sha256, sheet, row, column, value) for both DESNZ files, 76,124 and 76,130 cells, with no duplicates; a value compares as float64 where openpyxl's cell is int or float, as isoformat() text where it is a datetime, as exact text otherwise — `python scripts/verify.py bronze-counts`
- [ ] Each DESNZ release has 8,740 silver rows, joined back by file, sheet, row and column: null exactly where openpyxl sees blank, equal as float64 elsewhere, publisher DESNZ on every row, gas and gwp_basis present, and releases 2025010 and 2026012 read from exactly two stripped "Version:" labels per file — `python scripts/verify.py silver-provenance`
- [ ] Every verify.py subcommand has a known-bad case that passes on the unaltered oracle and fails with its own mismatch naming the altered key, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`
- [ ] The refresh job's newest run, started after the newest commit touching pipeline or bundle code, succeeded and left gold at the oracle's row count — `python scripts/verify.py refresh`
- Plain words, replacing line 48: - [ ] Before the bind, a job made by hand ran the pipeline and succeeded; its run ID, result state and rows written are in PROGRESS.md, captured by verify.py job-ui that day
- Plain words, beside the parsing tests: - [ ] A stale-version upload failed a Free Edition pipeline update instead of being skipped; the update ID and error are in PROGRESS.md, the file is removed and the next update succeeded
- Line 87 clause: "rejects data from runs older than the newest commit touching pipeline or bundle code (paths fixed in verify.py)".

**Agree / disagree with round 2**
- Data engineer: agree with the version rule and the row range, given objections 5 and 6.
- Learner: agree with a shared comparison and a slot for verify.py, given objection 3.
- Skeptic: agree with objection 1, with objection 2's rule (not its proof) and with lineage as stretch. No remaining outcome depends on lineage, CI or revision. EPA's columns need objection 7.

TURN: convener (round 2 complete)

### convener · after round 2

The plan body above was revised again. Every critique below it, from both rounds, is unchanged.
Before adopting the tester's type rule, the convener checked it: `float('1_100_1000_15_1')` returns
`11001000151.0` in Python 3.13.

**Accepted**
- Data engineer 1 with tester 5: bronze compares by openpyxl's cell type — float64 for numbers,
  `isoformat()` for datetimes, exact text otherwise. The tester's line names one date form, where
  "ISO 8601" allowed two.
- Data engineer's settled answers: the version integer rule, and the row range derived rather than
  hardcoded. The tester's blank counts were right.
- Tester 6 and 7: `Version:` found by stripped exact match, two per file, both agreeing; silver
  asserts `2025010` and `2026012` and `publisher` = DESNZ on every row, since a wrong integer or an
  all-null key column could never be fixed later.
- Learner 1 with tester 3: verify.py gets days 1–2 and its own outcome; one shared comparison and
  oracle; known-bad cases generated per subcommand, each passing unaltered and failing with its own
  mismatch, no skips or xfails.
- Learner 2: eight posts, one Databricks concept each, not one post per outcome.
- Skeptic 1, replacing learner 3's fallback: adopt after job-ui, never `--force`; if the pipeline
  will not bind, delete it before the bundle deploys its own. Deleting and redeploying both would
  have dropped the SCD2 history.
- Skeptic 2 with tester 4: snapshots fail rather than skip; the unit test proves the function, and
  a separate plain-words outcome records one live failed update on Free Edition.
- Skeptic 3: lineage moves to stretch, which pays for the honest schedule (12 days plus 2).
- Tester 1: job-ui is plain words, captured once before the bind. No command stays true afterwards,
  and Pulse would report it as a regression forever.
- Tester 2: freshness anchors to the newest commit touching pipeline or bundle code, so a
  PROGRESS.md commit no longer fails every workspace outcome.
- Skeptic answer 4: the bundle target's mode is decided up front, because development mode renames
  adopted resources.

**Rejected, and why**
- Learner 3's fallback, "both are deleted and redeployed": it destroys the pipeline's tables and
  history. Skeptic 1's order replaces it.
- Data engineer's round-2 bronze wording ("datetimes as ISO 8601 text"): superseded by the
  tester's `isoformat()`, which names one form.
- Skeptic answer 4's concern about 14 outcome lines: kept. Lineage is gone, three lines are plain
  words recording one-time events, and posts are now counted per concept, so the line count no
  longer drives the schedule.

**Open for round 3**
- The skeptic flagged two claims as not re-checked: whether an existing but idle pipeline counts
  toward "one active pipeline per type", and that a table can be owned by only one pipeline. The
  delete-before-deploy order is safe either way; say if anything else depends on them.
- `-p tests.verify.no_skip` needs `tests/` and `tests/verify/` to be importable packages; the
  tester did not run it.
- Is anything in the body now inconsistent with itself after two revisions — an outcome, a
  constraint or the day plan that contradicts another?

TURN: data engineer · round 3

### data engineer · round 3

**New objections**
1. **Line 50, `test_text_zero_is_number`, contradicts line 104.** The Constraints say a value is a number because of openpyxl's cell type, never because its text parses. This test asserts that text becomes a number. It is left over from EPA's text `"0"`s. DESNZ's value column holds no text cell in either file, so a text value is a bad row, not a zero.
   - [ ] Named parsing tests pass without a workspace — `pytest tests/unit/test_parse.py::test_blank_is_null tests/unit/test_parse.py::test_text_value_is_not_number tests/unit/test_parse.py::test_release_version_sort tests/unit/test_parse.py::test_stale_version_fails`
2. **Line 95: "year" has no stated source, and the integer cannot be changed later.** Each file states it twice, as an int beside a stripped `Year:` label (2025 D5 and B21; 2026 E5 and C18), and it matches the `GHG Conversion Factor <year>` header. Wrong years sit close by: 2025 B4 and B23 say "June 2026", and 2026 C20 is the datetime 2027-06-01. Add to line 106:
   "Version and year are the cells to the right of the `Version:` and `Year:` labels. `Year:` is found and checked the same way as `Version:`, and must equal the year in the `GHG Conversion Factor <year>` header — never the filename or any date."
3. **Line 91: "unit" covers two columns.** A factor's unit is `UOM` (per km) together with `GHG/Unit` (kg CO2e; kg CO2e of CH4 per unit; kWh). If only one is fed, a changed gas or denominator looks like an unchanged factor, and fixing the feed later means a full refresh. Replace "fed only ID, value, unit and cell state" with "fed only ID, value, `UOM`, `GHG/Unit` and cell state". Neither column changed from 2025 to 2026, so no figure moves.
4. **Line 65: nothing checks the type 1 table.** It feeds the current lookup (line 11), yet a lookup still showing 2025 labels for all 1,962 relabelled IDs passes every outcome.
   - [ ] After loading 2025, then 2026, then a repeat refresh, 2,890 IDs have one closed and one current version and 5,850 have one, including every relabel-only ID, and the type 1 table equals 2026's Scope, Level 1–4 and Column Text for all 8,740 IDs — `python scripts/verify.py scd2`

**Re-verified** (openpyxl 3.1.5, read-only, 2026-09-15)
1. Holds. 2025: 69,090 text + 525 int + 6,508 float + 1 datetime = 76,124. 2026: 69,089 + 524 + 6,515 + 2 = 76,130. No other cell types, no blank strings, no formulas.
2. Holds. Header row 6, last ID row 8746, `END` in row 8748. `END` sits in column B, not the ID column. That leaves 8,740 rows with no null ID, and the same IDs on the same rows in both years.
3. Holds. 2,884 revised + 6 filled = 2,890. 4,145 unchanged + 1,705 blank in both years = 5,850. None emptied, and float64 and exact comparison agree. Of the 1,962 relabelled IDs, 942 were also revised; the other 1,020 are relabel-only, all inside the 5,850.
4. Holds for both files. There are exactly two labels per file, both on the Front page: 2025 A5 `Version:` and A16 `Version: `; 2026 B5 and B13. The values beside them agree (int 1 twice; float 1.2 twice) and give 2025010 and 2026012. For the year, see objection 2.
5. Wrong in three places: objections 1, 3 and 4. Two things are consistent: `publisher` DESNZ on every row with key `(publisher, ID)`, since IDs are unique per file, and the bronze type rule with every Front page cell (2026 C4 "June 2027" is text under a date format).

TURN: learner · round 3

### learner · round 3

**New objections**
1. **Line 57, the live stale-version failure, has no day or post.** Line 37 says "in build order", so listed last it lands on day 12 beside deploy and refresh, far from the SCD2 lesson it proves. It cannot run beside the parsing tests either: the snapshot flow does not exist until days 8–9. Nor does it say what to upload. Re-uploading the 2025 file triggers nothing, because its sha256 is already processed. Move it to follow line 52, worded:
   - [ ] Before the bind, a copy of the 2025 upload with one factor value edited (new sha256, still 2025010) failed a Free Edition pipeline update instead of being skipped; the update ID and error are in PROGRESS.md, the copy is removed from the volume and the next update succeeded
   Day plan: "days 8–9 SCD2 · day 10 the stale-version failure, then changes ·"
2. **Lines 38 and 42: known-bad cases are scheduled for days 1–2, but line 46 is only true once every subcommand exists.** A beginner will either treat the harness as finished on day 2 or save it for day 12. Replace line 42's last clause with: "and grows one subcommand per outcome, each with its known-bad case written the same day; the known-bad outcome is ticked on day 2 and re-run whenever a subcommand is added."
3. **Lines 29–31 name three pairings, not the eight posts.** Sources, the known-bad harness, the type 1 table and the stale-version failure have no post. Replace from "eight posts:" to the end of the paragraph with: "eight posts: a table by hand (with sources and verify.py's known-bad cases), bronze (with the Excel-read route), silver (with the parsing tests), expectations, SCD Type 2 (with the type 1 table and the stale-version failure), what changed, the job made by hand, and the bundle (with refresh)."

**Answers**
1. It holds, with no day added. On day 2 only `sources` and `first-table` exist, so the generator and `no_skip` are small, and objection 2 spreads the rest. The `Year:` label joins days 5–6 and the type 1 check joins days 8–9. The unit columns and the renamed test take no time. The stale-version failure takes part of day 10, which carries one gold table.
2. Not yet. With objection 3, all fourteen lines map to a post and each of the eight posts has an outcome.
3. Yes, all three. The Excel-read route is days 1–2, posted with bronze, and what serverless can import is a real lesson. job-ui is day 11, post 7. The stale-version failure is unplaced until objection 1 puts it on day 10, where it proves the SCD2 post's claim that snapshots fail rather than skip.
4. Objections 1 (which file) and 2 (when to tick). One question for the tester, not a change: job-ui captures a run and has no oracle, so a beginner generating cases "from its list of subcommands" cannot tell what job-ui's known-bad case alters.

TURN: skeptic · round 3

### skeptic · round 3

**New objections**
1. **Learner r3 objection 1, the edited 2025 copy.** The update fails in the snapshot flow, which runs after bronze. Bronze's Auto Loader watches the same volume. Flows that finish before another flow fails probably keep their commits (not confirmed on Free Edition). If they do, the copy's 76,124 cells stay in bronze for good: Auto Loader never removes rows for a deleted file. `bronze-counts`, ticked on days 3–4, then fails permanently, and silver may fail with it. The only repair is the full refresh from every snapshot that Constraints exist to avoid, on day 10 of a quota account. Nothing catches a copy left behind either: `sources` checks each manifest row against the volume, but not the volume against the manifest. Delete line 57 and add to Out of scope:
   "- **A live stale-version failure** on the only pipeline. An edited copy can reach bronze before the snapshot flow fails, and removing the file removes no rows. `test_stale_version_fails` is the evidence. The live test is stretch, tried only after `refresh` is ticked, with `--refresh-selection` naming only the SCD2 table (not confirmed on Free Edition)."
   Replace line 44:
   - [ ] The volume holds exactly the manifest's files, and each manifest row has a gov.uk URL, a licence and a date, and one sha256 shared by the local file, the volume copy and PROGRESS.md 2026-09-15 — `python scripts/verify.py sources`
2. **Lines 93–96 leave out what round 3 made permanent.** Replace "the SCD2 key `(publisher, ID)`; the snapshot version integer," with:
   "the SCD2 key `(publisher, ID)`; the columns fed to the snapshot flow; the type 1 table's key and columns; the snapshot version integer, with year and version read beside the `Year:` and `Version:` labels,"

**Answers**
1. Not confirmed. The page (re-read 2026-09-15) says nothing about failed updates, what spends quota, or pipeline state after a failure. A failed update uses serverless compute until it stops, and retries add to that. The flow only moves its latest version forward when it succeeds. The body never says where the set of processed sha256s is kept, though. If it comes from bronze, the contaminated copy counts as processed, and the next update succeeds with the copy still in the volume: a skip. A copy left behind fails every later update, the refresh job included. The replaced `sources` line is the guard.
2. Not honest while the live failure sits on day 10: one slip costs a rebuild that the two buffer days cannot absorb on top of a quota shutdown. With it in stretch, the rest holds. `Year:`, the unit columns and the type 1 check are small and irreversible, so they stay.
3. Objection 2. Table names are already on the list.
4. Still not confirmed. The page says only "One active pipeline per pipeline type" and nothing about table ownership. No outcome depends on either: one pipeline exists throughout, bind creates nothing, and the fallback deletes before it deploys.

TURN: tester · round 3

### tester · round 3

**Probed** (read-only, 2026-09-15): openpyxl on both DESNZ files; `databricks pipelines start-update --help`, CLI v1.16.1.

**New objections**
1. **Skeptic r3 objection 1's Out-of-scope wording** names `--refresh-selection`. The CLI lists only `--full-refresh`, `--validate-only` and `--json`. Its "tried after `refresh` is ticked" is also exactly when contaminating bronze would break outcomes that are already ticked.
2. **Skeptic r3's stricter `sources` line.** Local files sit in year subfolders (`desnz/2025/…`), so a non-recursive listing misses a copy one level down. A manifest sha256 at a second path passes a sha256-set compare, but Auto Loader ingests by path. Under the local-melt route, the cells CSV has no gov.uk URL, so the line either fails forever or invites an exclusion.
3. **Line 50.** Plain `pytest` exits 0 when `test_stale_version_fails` is skipped or xfailed. `no_skip` and `--runxfail` guard line 46 only.
4. **Line 46 with learner r3 objection 2.** Nothing says the known-bad cases run without a workspace. A case that goes through login or the freshness guard turns red after every pipeline commit or quota stop, and Pulse reads that as a regression.
5. **DE r3 objection 1.** `test_text_value_is_not_number` passes if a text cell becomes null, which fakes a blank.
6. **DE r3 objection 3.** `UOM` and `GHG/Unit` never changed, so `scd2` passes with either one missing from the feed.
7. **DE r3 objection 4.** Each file has 60 edge-whitespace cells (Level 3: 55, Level 4: 5). A check that strips passes a table that strips.

**Answers**
1. The skeptic holds. The FAQ says files are processed "exactly once", `cleanSource` is off, and neither page removes rows for a deleted file. Any edited copy adds a third sha256 to bronze, so `bronze-counts` fails whichever cell is edited. No version runs clean on the one pipeline. Delete line 57 and the learner's day-10 line.
2. Objection 2; line below.
3. Growth alone is no false regression, and day 2 stays falsifiable if cases come from the dispatch table: a subcommand without a case fails rather than skips. The false red is objection 4. Line 42's clause: "and grows one subcommand per outcome, its known-bad case written the same day; the known-bad outcome is ticked on day 2 and re-run each time a subcommand is added."
4. Exclude job-ui and name that exclusion in the outcome. The test hardcodes the exclusion set as exactly `{job-ui}`, so any further exclusion needs a visible PLAN.md edit. job-ui still exits non-zero unless the run succeeded and wrote rows.
5. `Year:` holds. The cell right of the label is int 2025 (C5→D5, A21→B21) or 2026 (D5→E5, B18→C18); the DE's addresses are the value cells. The rest: objections 5–7.

**Replacement lines**
- [ ] Listed recursively, the volume path named in DECISIONS.md holds exactly one file per manifest row, matched by path and sha256; each source row has a gov.uk URL, a licence, a date and the sha256 of the local file and PROGRESS.md 2026-09-15; a cells CSV, if that route is chosen, is a row naming its source row's sha256 — `python scripts/verify.py sources`
- [ ] Every subcommand in verify.py's dispatch table except job-ui has a known-bad case, fed the oracle's own rows without a workspace, that passes unaltered and fails with its own mismatch naming the altered key; the exclusion set is exactly {job-ui}, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`
- [ ] Named parsing tests pass without a workspace, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/unit/test_parse.py::test_blank_is_null tests/unit/test_parse.py::test_text_value_is_bad_row tests/unit/test_parse.py::test_release_version_sort tests/unit/test_parse.py::test_stale_version_fails`
- Constraints, after line 102: "`test_text_value_is_bad_row` asserts a text value cell is neither 0 nor null but a bad row under its rule name, beside a numeric control."
- [ ] After loading 2025, then 2026, then a repeat refresh, 2,890 IDs have one closed and one current version and 5,850 have one, including every relabel-only ID; the history table's columns are the key, value, UOM, GHG/Unit, cell state, `__START_AT` and `__END_AT`; and the type 1 table equals 2026's Scope, Level 1–4 and Column Text as exact text for all 8,740 IDs — `python scripts/verify.py scd2`
- Out of scope, replacing line 57: "- **A live stale-version failure.** On the one pipeline an edited copy reaches bronze before the snapshot flow fails, and deleting the file removes no rows. No CLI route is confirmed. `test_stale_version_fails` is this plan's only evidence, and it does not show that a raise fails a Free Edition update rather than being retried or skipped. Trying it live needs a revision to this plan first."

TURN: convener (round 3 complete)

### convener · after round 3

The plan body above was revised a third time; every critique below it, from all three rounds, is
unchanged. Two of the tester's data claims were checked by the convener before they became
constraints (openpyxl, read-only, 2026-09-15): the `Year:` labels sit at 2025 C5 and A21 and 2026
D5 and B18, with the integer year in the cell to the right; and both files have exactly 60
description cells with leading or trailing whitespace (Level 3: 55, Level 4: 5). The convener also
read the Auto Loader FAQ and options pages (files processed "exactly once"; `cleanSource` off by
default) and `databricks pipelines start-update --help` on CLI v1.16.1 (no `--refresh-selection`).

**Accepted**
- Skeptic 1 with tester 1, on that evidence: the live stale-version failure leaves Done and goes to
  Out of scope in the tester's wording. An edited copy's cells would stay in bronze for good.
- Tester 2: `sources` lists the volume recursively, matches by path and sha256, and gives a cells
  CSV its own manifest row.
- Tester 3 and 4, answering the learner's question: parsing tests run through `no_skip` and
  `--runxfail`; known-bad cases run offline on the oracle's rows, with `{job-ui}` as the only,
  hardcoded exclusion.
- Data engineer 2: year and version are read beside their labels and the year must match the
  header.
- Data engineer 3 with tester 6: `UOM` and `GHG/Unit` are both fed, and `scd2` names the history
  table's columns so a missing one fails.
- Data engineer 4 with tester 7: `scd2` checks the type 1 table as exact text; descriptions are
  never stripped.
- Tester 5, replacing data engineer 1's test: `test_text_value_is_bad_row`, because a text value
  turned into null would fake a blank.
- Learner 2 with the tester's wording: each subcommand's known-bad case is written the same day it
  is.
- Learner 3: the eight posts are listed in Why.
- Skeptic 2: the columns fed to the snapshot flow, the type 1 table's key and columns, and the
  volume path join the list decided before the first run.

**Rejected, and why**
- Learner 1, the live stale-version failure on day 10 with an edited 2025 copy: on the docs
  evidence above, it would contaminate bronze permanently on the only pipeline.
- Skeptic 1's Out-of-scope wording naming `--refresh-selection`: CLI v1.16.1 does not list it.
- Data engineer 1's `test_text_value_is_not_number`: it passes if text becomes null.

**For round 4, the last round the skill allows**
- The body now has 13 outcome lines: 11 with a command and 2 in plain words.
- Each seat either writes `No new objection.` or names what is still wrong. If round 4 still adds
  objections, the plan is too big to agree on in one piece, and the seat should say how it would
  split it.

TURN: data engineer · round 4

### data engineer · round 4

**New objections**
1. **Line 54, `scd2`: "exact text" means nothing for a blank description.** In rows 7–8746 of `Factors by Category`, both files have blank cells in three columns: Level 3 in 3 rows, Level 4 in 8,306 and Column Text in 1,298. That is 9,607 cells that openpyxl returns as `None`, and none hold an empty or whitespace-only string. If the type 1 table writes `''` there, or the oracle turns them into strings with `str()`, the check still counts them as "exact text". Line 51 pins null only for values.
   - [ ] After loading 2025, then 2026, then a repeat refresh, 2,890 IDs have one closed and one current version and 5,850 have one, including every relabel-only ID; the history table's columns are the key, value, UOM, GHG/Unit, cell state, `__START_AT` and `__END_AT`; and the type 1 table equals 2026's Scope, Level 1–4 and Column Text for all 8,740 IDs, as exact text where openpyxl's cell is text and null where it is blank (9,607 cells) — `python scripts/verify.py scd2`

   Split, if this cannot close: plan 1 runs from sources through expectations (ingest and silver, 8 outcome lines). Plan 2 holds scd2, changes, job-ui, bundle and refresh (5 lines). Plan 2 is argued only once `silver-provenance` is ticked, because its permanent choices (the feed columns and the type 1 columns) depend on silver's schema.

**Checked**
1. Holds. The page's two snapshot examples ("Process snapshots using pipeline ingestion time" and "Process snapshots using version functions") show the target's columns as `userId, city, __START_AT, __END_AT`. In the version-function example those two columns hold snapshot versions (1, then 2). The "Process SCD Type 2 updates" section names the same two columns. The page does not give their data type.
2. Holds. In both files, row 6 of `Factors by Category` reads exactly `ID`, `Scope`, `Level 1`, `Level 2`, `Level 3`, `Level 4`, `Column Text`, `UOM`, `GHG/Unit`, `GHG Conversion Factor <year>` across A–J. The sheet's dimension is A1:J8748 and nothing is filled beyond J. C5 `Category` is a title above the description columns, not a column of its own. Every description cell is text. The type 1 table drops no column; its only gap is objection 1.

TURN: learner · round 4

### learner · round 4

**New objections**
1. **Line 100: one deadline for every permanent choice, wrong at both ends for a learner.** `sources` needs the volume path on day 1, and a volume needs its catalog and schema first, so "before the first pipeline run" (day 3) is too late for them. For the snapshot-flow columns, the type 1 table and the bundle mode it is too early. On day 3 those concepts are a week away, so the entry gets copied from PLAN.md, not decided. Replace the bullet's text with:
   "**Decided in DECISIONS.md before the step that first creates what they name, because changing them afterwards means a full refresh from every snapshot:** before the first upload, the catalog, schema and volume path; before the first pipeline run, the table names and the snapshot version integer, with year and version read beside the `Year:` and `Version:` labels, as `year × 1000 + round(Decimal(str(version)) × 10)`, rejecting a version with more than one decimal place or of 100 or more (2025 v1 → `2025010`, 2026 v1.2 → `2026012`); before the SCD2 table exists, the key `(publisher, ID)`, the columns fed to the snapshot flow and the type 1 table's key and columns; before `databricks bundle generate`, the bundle target's mode, since a `mode: development` target renames adopted resources with a `[dev …]` prefix."

**Answers**
1. Plan 1 ends at a clean silver table with its bad rows caught. That is postable, but one topic short of the course, which ends with a job. Move job-ui to the end of Plan 1: it still comes before the bind and needs nothing from Plan 2. Plan 1 is then 9 lines, 8 days plus 1 buffer and 5 posts (a table by hand, bronze, silver, expectations, the job made by hand), which is the whole free course finished and shown. Plan 2 is scd2, changes, bundle deploy and refresh: 5 days plus 1 buffer and 3 posts, all past the course. That is one buffer day more than now. Splitting beats freezing the whole plan. A chapter finished in nine days actually gets posted, and Plan 2's SCD2 choices get argued after he has used silver.
2. Yes, day 1. DECISIONS.md does not exist yet, and the CLI is not logged in (PROGRESS.md 2026-09-15: "needs the workspace URL"). The body also never says where the manifest lives. `data/raw/` holds both EPA files too, and their epa.gov rows would fail line 46. Insert before "days 1–2 sources":
   "day 1 opens, before any notebook, with the CLI logged in, DECISIONS.md naming the catalog, schema and volume path, and a committed manifest outside the git-ignored `data/raw/`, holding only the two DESNZ files, its path in DECISIONS.md ·"

TURN: skeptic · round 4

### skeptic · round 4

**New objections**
1. **Line 88, Constraints, under either split.** Nothing rules out a continuous pipeline, a scheduled job or a file-arrival trigger, and a split leaves the workspace idle for weeks. A continuous pipeline spends serverless compute the whole time. Over quota, compute stops "for the rest of the day (and in extreme cases, the rest of the month)"; what counts against the quota is not confirmed. A file-arrival trigger ingests an accidental upload before `sources` can catch it. After "only one pipeline ever exists." add:
   "The pipeline is triggered, never continuous, and no pipeline or job has a schedule or a file-arrival trigger; every update is started by hand or by `databricks bundle run`."

**Answers**
1. **The data engineer's.** His line keeps job-ui and the bind in one plan, a day apart, as round 2 settled. The learner's line leaves the bind's targets waiting for weeks on an account that "may" be deleted after inactivity "for a prolonged period", with no period given. If that happens, job-ui's tick names a job that no longer exists, and the adoption constraint cannot be met without revising the plan.
2. **Yes, Plan 2 can need a silver change.** Before the SCD2 table exists, that costs one full refresh re-reading two files: quota, not history. After it exists, `--full-refresh` is the only confirmed CLI route, and it rebuilds SCD2 too. The five columns are not enough, because the feed and the type 1 table also read other columns. Plan 1's silver line should add:
   "Silver also carries ID, value, cell state, the release integer, and Scope, Level 1–4 and Column Text as exact text, null where blank, so Plan 2 reads silver and never changes it."
3. **Yes, under either route.** Auto Loader processes a file exactly once and never removes rows for a deleted one, and `sources` only notices the file afterwards. Add to Constraints:
   "Until the EPA plan is frozen, the two EPA spreadsheets live in `data/held/epa/`, outside `data/raw/` but in the same backup. Files reach the volume one manifest row at a time, never by copying a folder, and `python scripts/verify.py sources` passes before any pipeline update starts."

TURN: tester · round 4

### tester · round 4

**Probed** (read-only, 2026-09-15): openpyxl on both DESNZ files; `databricks pipelines get --help`, `databricks jobs get --help`; `.gitignore` read.

**New objections**
1. **Line 53, `expectations`, against lines 46, 50 and 90.** Rows 7–8746 hold only int, float or None values (2025: 521 / 6,508 / 1,711; 2026: 522 / 6,513 / 1,705), and no blank UOM or GHG/Unit. That makes the fixture quarantine's only evidence, and nothing says how it reaches the one pipeline. Uploaded to the volume, its cells stay in bronze for good, and its good rows reach silver and the snapshot flow as a third release. `sources` and `bronze-counts` then fail forever, or pass by filtering to the two sha256s, which also hides a stale copy.
2. **Line 128, freshness paths.** `bundle generate` writes notebooks to `src` (skeptic r2 answer 1). If verify.py's fixed paths miss that folder, commits there never move the anchor, and every workspace tick passes on data from older code. A list of excluded paths fails red, never green.
3. **Line 48.** No known-bad case has to alter a null. A shared compare that runs `fillna(0)` or `fillna('')` on both sides passes every changed-value case, and that is the CarbonWise bug.
4. **Line 97, "cell state".** Its values are never defined. A constant passes every outcome, and it is fed to SCD2 permanently.
5. **Skeptic r4 answer 3.** `.gitignore` ignores only `data/raw/`, so one `git add -A` commits the spreadsheets in `data/held/epa/` (line 80).

**Answers**
1. (a) Command: the data engineer's `scd2` line, provided objection 3 adds a null→'' case. Confirmed: 9,607 None per file, and the same cells are blank in both years.
   (b) Plain words. `pipelines get` takes one ID and names no fields. `jobs get` returns "all properties" and offers `--include-trigger-state`. No single command lists every ID without a `|`, and a mistyped key path returns None, which reads as "not continuous". "Never" is a claim about history. A current-state check waits until a real `-o json` response names the keys.
   (c) Checkable now: the columns and values against openpyxl, cell state included (objection 4). "Never changes it" is a promise that a full refresh rewriting identical rows would pass. Plain words.
   (d) Plain words: the deadlines, because commit dates can be edited, and the login, because an expired token would show as a regression. `sources` already rejects epa.gov rows, and `bronze-counts` needs both DESNZ files. `sources` should read the manifest path from DECISIONS.md and fail if the manifest is untracked.
   (e) The ignore is checkable (line below). "One row at a time" is plain words, and its effect is caught afterwards by `sources` and objection 1's sha256 guard.
2. **The data engineer's line.** No Plan 1 tick regresses under Plan 2, provided silver-provenance asserts named columns rather than the exact set, and objection 1 is fixed. Plan 2's pipeline commits turn Plan 1's workspace ticks red until the next run, under either line. The EPA plan must revise `sources` and `bronze-counts` first. The learner's line captures job-ui on a pipeline with no SCD2 or changes, so Plan 2 binds a job that never ran what it adopts. That tick has no command, so Pulse never notices.
3. Objections 1–5.

**Replacement lines**
- [ ] After two refreshes, bronze equals openpyxl's set of (sha256, sheet, row, column, value) for both DESNZ files, 76,124 and 76,130 cells, with no duplicates and no row carrying any other sha256; a value compares as float64 where openpyxl's cell is int or float, as isoformat() text where it is a datetime, as exact text otherwise — `python scripts/verify.py bronze-counts`
- [ ] A committed 10-row fixture with 3 seeded bad rows, built inside the pipeline into its own tables (never read from the volume) under silver's expectation definitions, puts exactly those 3 in its quarantine under their rule names, and its silver plus quarantine equals its parsed rows — `python scripts/verify.py expectations`
- [ ] Every subcommand in verify.py's dispatch table except job-ui has a known-bad case, fed the oracle's own rows without a workspace, that passes unaltered and fails with its own mismatch naming the altered key; silver-provenance, scd2 and changes also fail on a null turned into 0 and on a null turned into ''; the exclusion set is exactly {job-ui}, none skipped or xfailed — `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`
- [ ] Each DESNZ release has 8,740 silver rows, joined back by file, sheet, row and column: value null exactly where openpyxl sees blank, equal as float64 elsewhere; cell state one of two values named in DECISIONS.md, one where openpyxl's value cell is int or float, the other where it is None; Scope, Level 1–4 and Column Text exact text, null where blank; publisher DESNZ on every row, gas and gwp_basis present, and releases 2025010 and 2026012 read from exactly two stripped "Version:" labels per file — `python scripts/verify.py silver-provenance`
- [ ] The held EPA folder is git-ignored — `git check-ignore -q data/held/epa`
- Constraints, line 127–128 clause: "rejects data from runs older than the newest commit touching any path except PLAN.md, TASKS.md, PROGRESS.md, DECISIONS.md and README.md".
- Plain words, in Constraints: the skeptic's trigger sentence as written.

TURN: convener (round 4 complete — decision to Vishrut)

### convener · after round 4

Round 4 added new objections from all four seats, so the argument did not close in four rounds.
Vishrut chose the split, on the line the data engineer, skeptic and tester all argued for: part one
is sources through expectations, part two is argued once `silver-provenance` is ticked. The plan
body above is now part one only; part two's outcomes are listed unchecked under "Part two" so
nothing is ticked against work that has not been argued.

**Applied from round 4**
- Tester 1, with the skeptic's warning: the expectations fixture is built inside the pipeline and is
  never read from the volume, and `bronze-counts` now rejects a row carrying any other sha256.
- Tester 3: known-bad cases must include a null turned into 0 and a null turned into '' — the
  CarbonWise bug, in the checker itself.
- Tester 4: cell state has exactly two named values, checked against openpyxl's cell type.
- Tester 5 and the skeptic's answer 3: the EPA files move to `data/held/epa/`, with a check that the
  folder is git-ignored — `.gitignore` covered only `data/raw/`.
- Tester 2: freshness lists the paths that do not count (the house files), so a new code folder
  cannot silently stop moving the anchor.
- Tester's answer (d): `sources` reads the manifest path from DECISIONS.md and fails if the manifest
  is untracked.
- Skeptic 1: triggered, never continuous; no schedule, no file-arrival trigger.
- Skeptic's answer 2: silver carries part two's columns from the start, so part two reads silver and
  never changes it.
- Learner 1: each permanent choice is decided before the step that creates it, not all on day 3.
- Learner's answer 2: day 1 has a concrete opener — login, DECISIONS.md, a committed manifest.
- Data engineer 1: the type 1 table's null-versus-text rule travels with part two's outcome, and the
  blank-cell counts (9,607 per file) are recorded in Constraints.

**Not applied**
- The learner's split line (job-ui inside part one): the tester showed it would capture a job on a
  pipeline that part two then replaces, with no command able to notice, and the skeptic showed the
  bind's targets would sit idle for weeks on an account that may be deleted for inactivity.

Part one is 8 checked outcomes and 1 plain-words outcome, about 7 days plus a buffer day, and four
posts. Part two gets its own argument — starting from this file's history, not from scratch.

## Options considered
For part two, 2026-12-23. Four frames (manager, reader, tester, data engineer) sketched twelve
options without seeing each other, and one critic read them all. **Not frozen, and nothing here is
built.** Part one above stays frozen as signed.

**What the two files hold.** Counted again on 2026-12-23 from the workbooks with openpyxl, using
nothing from `src/pipeline`: 8,740 IDs in each release, the same set. 2,884 revised, 6 filled,
4,145 unchanged, 1,705 blank in both, none added, removed, emptied or with a changed unit. 1,962
have different descriptions, 942 of those also revised.

**The options, in four clusters**
- **Compare the two releases (recommended, first and alone).** One gold table, `gold_factor_changes`,
  read straight from silver, and one README answer. It answers the question in "Why" and keeps no
  state, so a mistake is fixed by rebuilding it.
- **History first, with changes read from it.** SCD Type 2 through AUTO CDC FROM SNAPSHOT, then gold
  on top. Rejected as the first step: silver already keeps both releases, so nothing is lost by
  waiting, and the simple answer would inherit any mistake in the untested feature. It gets its own
  freeze, opened by a spike on whether the snapshot flow can read a table of the same pipeline.
- **Machinery first.** The job, the bundle and a registry of incoming files. Rejected for now: the
  files change once a year and are uploaded by hand, there is no third file to accept, and binding
  the bundle puts the only working pipeline at risk.
- **Stop at part one.** Rejected: honest and free, but the README's main question stays unanswered.

**Smaller choices rejected**
- Only the changed rows: a row lost by a bug would look the same as an unchanged one.
- Columns named for 2025 and 2026: a third release would force a new table shape.
- A summary by category first: it cannot be checked without the rows beneath it.
- A percentage column: a change from zero has none. The README query can work it out.
- A history view made with window functions: a second history to retire later.

**Traps the critic named, each checked in the files or the code**
- "The known-bad test covers it." It feeds three generic rows to each comparison and never goes
  through the code that builds the rows, so a broken builder would still pass.
- "Real data is the best test." Every ID sits on the same row in both files, so a join on row number
  would pass, and added, removed, emptied and unit-changed never occur. The fixture must hold them.
- "A stale release fails the update." Out of scope says so, but only `tests/unit/test_parse.py`
  calls `assert_newer_release`; the pipeline does not. Uploading 2026 v1.0 would add a third release.
- "A fresh update ran the current code." The check compares times only. An update run without
  uploading the new code would pass on the old code.
- "Update, then merge." A rebase merge gives the code a new commit time and makes the live checks
  stale. Merge first, then run the updates.
- "Same ID, same activity." `27_306_3135_4_1` went from "All artics" to "Average refrigerated
  artics" and its value changed too, so a revised row must show whether its description moved.
- "2,884 activities changed." They are rows: 1,261 are `kg CO2e`, 1,222 are single gases and 401 are
  kWh.
- "6.9 to 0 was emptied." The cell holds the number 0, so it is revised. The files do not say
  whether the publisher meant it.

### draft · part two

**What would be built.** `gold_factor_changes`, one row per publisher, ID, earlier release and later
release: 8,740 rows today. Each row has one change state, a flag for a changed description, and both
versions of the value, cell state, unit, GHG unit, source file hash and source row. Scope, Level 1–4
and Column Text come from the later release, or the earlier one where the ID was removed.

**Change states, first match wins:** `added`, `removed`, `unit_changed`, `blank_both`, `filled`,
`emptied`, `revised`, `unchanged`. Values compare as exact float64 with no tolerance, and null is
compared as null. The description flag is separate, and null for an added or removed ID.

**Which releases are compared.** Each publisher's releases in order of the release integer, each
with the one just before it. Never by the order files arrived. Two files for one release are out of
scope, and the check rejects a repeated key.

**One text for the rule.** The SQL is a single string that Spark runs in the pipeline and sqlite
runs in the tests, as `RULES` already is.

**Steps, each with a place to stop**
1. Decide the table's name, key, states and release rule in DECISIONS.md. Nothing is built yet.
2. SQL, a hand-typed fixture, the check and its known-bad cases on a branch. `dev` is unchanged.
3. The table and its fixture table in `src/pipeline/ledger.py`, merged as one batch.
4. Vishrut logs in, the code is uploaded, two updates run, then every live check.
5. The README gets the counts, one query and the attribution the licence asks for.

**Outcomes proposed, as bullets until they are signed**
- Every fixture row gets its hand-typed state, across three releases listed out of order, IDs on
  different rows in each, every state, a removed ID that comes back, a number to 0 and 0 to a number,
  a unit change alone and with a value change, a tiny revision, and a second publisher —
  `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_changes.py`
- All 8,740 live rows match openpyxl field by field: 2,884 revised, 6 filled, 4,145 unchanged, 1,705
  blank in both, no other state, 1,962 with a changed description — `python scripts/verify.py changes`
- `changes` has known-bad cases that alter the rows before they are built: a blank turned into 0, the
  releases swapped, a row missing, and 6.9 to 0 called emptied —
  `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py`
- The three part-one checks still pass on the new code — `python scripts/verify.py bronze-counts`,
  then `silver-provenance`, then `expectations`

**Vishrut's to decide**
- Does part two end after this table and the README? Recommended: yes, and history is argued next.
- All 8,740 rows, or only the 2,890 that moved? Recommended: all. This replaces "nothing else" above.
- Is a changed unit its own state? Recommended: yes, ahead of `revised`, because the two numbers no
  longer measure the same thing.
- Do the four owed posts come before this? Recommended: the first two before step 3.

TURN: reader · part two

### reader · part two · round 1
I copied a factor from the 2025 file. I open this repo to learn whether it moved. My counts below are
from both workbooks, read with openpyxl on 2026-12-23.

1. **I cannot open the table.** `gold_factor_changes` lives in Vishrut's workspace. The README would
   give me counts and a query I cannot run, and the spreadsheets are not in the repo. So "2,884
   revised" tells me something moved, not whether mine did. **Change:** step 5 also commits the table
   as one CSV, all 8,740 rows, with the DESNZ attribution beside it, and `changes` checks that file
   against openpyxl too. The README links it first. If the CSV is refused, the README must say
   plainly that you cannot look up a single factor here without your own workspace.
2. **The table drops the words I would search for.** It keeps descriptions from the later release
   only. For 1,962 IDs the 2025 description, with its units, matches no 2026 row at all. 1,854 of
   those had a 2025 value, so somebody could have copied it. I search "HGV (all diesel)", find
   nothing for my rigid lorry, and decide it was removed. It was renamed "HGV (non-refrigerated, all
   diesel)". **Change:** keep both versions of Scope, Level 1–4 and Column Text, as the draft already
   does for value and unit. The flag says the words moved. It does not say from what.
3. **`unchanged` can hide a changed meaning.** 912 rows keep the same number under a different
   description. If I filter on state alone, I read those as safe. **Change:** the README gives the 912
   beside the 4,145, and its query shows the description flag next to the state.
4. **The counts do not say how much.** 1,354 of the 2,884 moved by less than 1%, and only 4 by 50% or
   more. UK electricity generated went from 0.177 to 0.13096, down 26%. Average petrol car per km went
   from 0.16272 to 0.16152, down 0.7%. One total makes these look alike. **Change:** no percentage
   column, as the draft says, but the README query works it out, sorts by it, and shows those two
   rows as worked examples.
5. **"Revised" sounds like a correction.** I would think my 2025 number had been wrong. This compares
   two yearly editions, and the files do not say why a number moved. **Change:** call the state
   `value_changed`, or keep `revised` and define it in one README sentence next to the counts.
6. **I may hold a release that is not here.** Only 2025 v1 and 2026 v1.2 are loaded. Somebody who
   copied from 2026 v1.0 gets no answer and will not know it. **Change:** the README names both
   releases that way, not as `2025010` and `2026012`, and says 2026 v1.0 is not held.
7. **A zero and a blank need words.** R511A (Kyoto products only) goes from 6.9 to 0, and I may copy
   the 0. **Change:** the README names it, says the file does not explain it, and says `blank_both`
   means DESNZ printed no number, not zero.

**Agreed:** compare first, one row per ID with nothing left out, exact values, a separate description
flag, no percentage column, and counting 6.9 to 0 as a changed value.

**Vishrut's to decide, from this seat**
- End after this table and the README? Yes, if the CSV is part of it. History adds nothing for me yet.
- All rows or 2,890? All. If mine is missing, I cannot tell "unchanged" from "not covered".
- A changed unit as its own state? Yes. It is the change most likely to break my calculator.
- Posts first? No view. They change nothing I can find in the repo.
- Not checked: how GitHub shows a CSV this size, and what DESNZ says outside the two files.

TURN: data engineer · part two

### data engineer · part two · round 1
Checked on 2026-12-23: a trial query on 29 made-up rows gave the same 20 results in sqlite 3.45.3 and
local Spark 4.1.1. Counts below come from both workbooks. Nothing ran on Databricks.

1. **A repeated key gives a wrong table, not an error.** Silver has no rule for one row per
   publisher, release and ID. Two files for one release gave me two rows for one ID, one `unchanged`
   and one `value_changed`. The check sees that only when somebody runs it. **Change:** the SQL counts
   copies per key on each side, and `@dp.expect_or_fail` requires 1. A corrected file with the same
   version then stops the update; one with a higher version is a new release.
2. **`removed` can be false.** Silver drops a row that breaks a rule. If a later file holds text in a
   value cell, that ID leaves silver and gold calls it `removed`, though the file still has it.
   **Change:** `changes` fails if `silver_quarantine` holds any row for a compared release.
3. **Spark is never tested on four of the states.** Live data has no added, removed, emptied or
   unit-changed row, and the fixture outcome runs only in sqlite. **Change:** `changes` also compares
   a live `fixture_changes` table with the hand-typed states.
4. **Pair releases, not rows.** `lag` over each ID would compare 2025 with 2027 when an ID skips 2026,
   and lose the removal and the return. **Change:** pair neighbours in each publisher's list of distinct
   releases, then join both sides on publisher, release and ID. One release gives zero rows, three give
   two pairs, publishers never mix. The draft's key is right: publisher, ID, earlier and later release.
5. **A late older file rewrites the answer.** Loading 2026 v1.0 replaces the 2025 to 2026 v1.2 pair
   with two others, and the README counts vanish. **Change:** `changes` requires exactly one pair,
   2025010 to 2026012. Three releases stay fixture-only: part one's checks accept only these two.
6. **`unit_changed` is too early in the order.** It would hide a cell that went from blank to a number.
   **Change:** put it after `emptied` and before `revised`, where there are always two numbers.
7. **One SQL string works, inside limits.** The table name must be a parameter. Use `IS DISTINCT FROM`
   for descriptions: sqlite rejects `<=>`. sqlite accepts a missing GROUP BY and Spark does not, so a
   green sqlite test does not prove Spark. The flag is 1 in sqlite and true in Spark, so the check must
   convert it. Exact float comparison is safe: the smallest of the 2,884 moves is 5 parts in a million.
8. **The steps can turn part one red.** One bad query can fail the whole update. After the merge, all
   three live checks stay red until two updates finish. **Change:** before merging, run the SQL in local
   Spark, upload the branch and do a validate-only update, which `verify.py` already ignores. `changes`
   also compares the uploaded files with the commit. To go back, upload the previous commit's files.
9. **Refresh and undo.** Gold keeps no state, so a repeat or a full refresh of it gives the same rows, if
   it has no timestamp column. A full refresh of bronze rereads the volume, so a file no longer there is
   lost: refresh gold alone. Hard to undo: the names, key and states once the README and CSV use them.

**To the reader**
- 1, CSV: accept, but not in step 5. A CSV commit counts as code and makes every live check stale. Build
  it offline with the same SQL in step 2, merge it in step 3, and let `changes` check it as asked.
- 2, both descriptions: accept. The flag can then be checked from the row itself.
- 3, 6 and 7, the 912, the releases held, zero and blank: accept, README only. I also count 912.
- 4, percentage: accept, with `nullif`. 176 rows are 0 in both files, and Spark stops on x / 0.
- 5, the name: accept `value_changed`, in step 1. It is free now and costly later.

**Vishrut's to decide, from this seat**
- End after this table and README? Yes. History can come later. All rows? Yes: a gap then means a bug.
- A changed unit as its own state? Yes, in the order in 6. Posts first? No step here depends on them.
- Not checked: `expect_or_fail`, validate-only and refresh on this workspace, and the size of the CSV.

TURN: tester · part two

### tester · part two · round 1
Checked on 2026-12-23: openpyxl gives the draft's four counts and 1,962. A trial SQL, in sqlite only,
was then broken in 20 ways. Nothing ran on Databricks and nothing was added to the repo.

1. **The live counts stay green on broken SQL.** On the two real files, 16 of the 20 broken versions gave
   all 8,740 rows right: join on row number, inner join, unit never tested, rounding to 5 places, pairing
   by arrival. A 37-row trial fixture caught all 20. **Change:** the fixture decides, live counts second.
   Accept the data engineer's 3: `changes` also reads `fixture_changes`, or Spark is untested.
2. **No check can tell which code the last update ran.** `fresh_updates` compares times. The data
   engineer's file comparison (8) is not enough: update on old code, upload, check, and both pass.
   **Change:** the pipeline hashes its own files as it runs and writes them to a small table, `code_ran`.
   `changes` compares that with the commit and refuses an update that refreshed only some tables. Keep
   the time check. Not checked: that Databricks rewrites `code_ran` whenever only a hash changes.
3. **The known-bad outcome is green with nothing written.** I registered an empty `changes` check in
   memory and every generic case passed. **Change:** name the new tests in the command. A missing name
   exits 4; a deleted test in a whole-file command goes unseen. The same goes for the fixture outcome.
4. **"Hand-typed" cannot be checked.** No command knows who typed a state. **Change:** Vishrut types them
   from the rule list in DECISIONS.md, committed before the SQL exists. They log the file's sha256 in
   PROGRESS.md and a test requires it. That shows later edits, not who typed: a task they read and sign.
5. **The known-bad cases need changing.** Run them on the fixture through the real row builders, since
   `data/raw/` is not in a clone. What each catches that no other does:
   - blank turned into 0: a builder that fills nulls. Keep.
   - values swapped under the right key: earlier and later crossed. Swapping the key too proves nothing.
   - 6.9 to 0 called `emptied`: an expected side that treats 0 as blank and agrees with SQL that does too.
   - row missing: nothing new, the generic case has it. Use the same key twice: no test covers `unique`.
   - add each column altered alone: a column the builder forgot to compare. The likeliest silent gap.
6. **The CSV and the table can drift.** Any later update or edit does it, and only a run shows it.
   **Change:** accept the CSV, built in step 2 as the data engineer says, with its own offline command.
   `changes` also compares it with the live rows, so one pass covers both at one moment. About 2.6 MB
   without the file hashes. An empty field can mean null: neither file holds an empty text today.
7. **README numbers have no check.** **Change:** `changes-csv` works out each count the README gives,
   the reader's 912 and 1,354 included, and fails if the README differs. I did not recount those two.

**To the others.** Reader 2 and 5: accept, both texts make the flag checkable. Data engineer 1: accept, but
only the copy count is testable, not that the update stops. 2: today a dropped row already fails as
`removed`; keep it for the clearer message. 4, 5 and 6: accept, each needs its own fixture row. 7: accept.

**What I would sign** (`value_changed` is the draft's `revised`)
- Each fixture row gets its typed state and flag, the 20 broken SQLs each fail, and the fixture's sha256 is in PROGRESS.md — `python -m pytest --runxfail -p tests.verify.no_skip tests/pipeline/test_changes.py::test_typed_states tests/pipeline/test_changes.py::test_broken_sql_fails tests/pipeline/test_changes.py::test_fixture_is_signed`. Lies if the typed states share the SQL's mistake. No login.
- On the committed code, live `fixture_changes` equals the typed states; `gold_factor_changes` equals openpyxl and the CSV in every column for 2025010 to 2026012 only: 2,884 `value_changed`, 6 `filled`, 4,145 `unchanged`, 1,705 `blank_both`, 1,962 flagged — `python scripts/verify.py changes`. Lies if `code_ran` is stale. Login.
- `changes` and `changes-csv` fail, naming the key, on the five cases in 5 — `python -m pytest --runxfail -p tests.verify.no_skip tests/verify/test_known_bad.py::test_changes_blank_to_zero tests/verify/test_known_bad.py::test_changes_values_swapped tests/verify/test_known_bad.py::test_changes_zero_is_not_emptied tests/verify/test_known_bad.py::test_changes_repeated_key tests/verify/test_known_bad.py::test_changes_each_column`. Lies if a case skips the builders. No login.
- The committed CSV equals openpyxl in every column for 8,740 IDs, and the README's counts equal the CSV's — `python scripts/verify.py changes-csv`. Lies about the live table, which it never reads. No login, but needs `data/raw/`.
- Part one still holds. Three commands cannot be one outcome, so re-run its three lines as they are worded: `python scripts/verify.py bronze-counts` (two updates), `python scripts/verify.py silver-provenance`, `python scripts/verify.py expectations`. They lie about which code ran, as in 2. Login.

**Vishrut's to decide, from this seat.** End here? Yes, nothing above needs history. All rows? Yes, or a lost
row looks unchanged. Unit as its own state? Yes, in the data engineer's order; only the fixture tests it.
Posts first? No check depends on them, but take their numbers from a fresh pass: TASKS.md 2.6 and 2.7 are open.

TURN: convener · part two

### convener · part two · paused after round 1
Paused on 2026-12-23, after one full round. The draft above has **not** been revised yet, nothing is
frozen, and nothing is built. The three critics accept each other's points, with two limits from the
tester: no test shows that a repeated key stops the update, and the quarantine check only gives a
clearer message.

- **Next step:** revise the draft with the accepted points, then ask each critic only for new objections.
- **Checked by the convener:** the reader's 912 and 1,354, which the tester did not recount, came out the
  same in a separate count of the two files. The tester's 20 broken SQLs were not rerun.
- **Open:** whether Databricks rewrites `code_ran` when only a hash changes. It needs the login.
