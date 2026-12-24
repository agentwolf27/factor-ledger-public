# Decisions

## D1 — Catalog, schema, volume and manifest paths · taken · claude · 2026-09-15

PLAN.md requires these before the first upload, because changing them later means rebuilding from
every snapshot.

- **Catalog:** `workspace` — the workspace's own managed catalog. `databricks catalogs list` on
  2026-09-15 returned exactly four: `workspace` (MANAGED_CATALOG), `system` and `samples` (system),
  and `dbacademy` (created by the Databricks Academy course).
- **Schema:** `factor_ledger`.
- **Volume:** `raw`, so uploads land under `/Volumes/workspace/factor_ledger/raw/`.
- **Manifest:** `data/manifest.csv`, tracked in git, one row per uploaded file.

**Alternative rejected:** a project-specific catalog (`factor_ledger.raw.…`). Whether Free Edition
permits creating a catalog is not confirmed, and a failed creation on day 1 would block the first
upload. The schema name carries the project instead.

**Open until confirmed:** the catalog's real name; whether the volume must be created in the UI or
can be created from a notebook.

## D2 — Cell state has exactly two values: `number` and `blank` · taken · Vishrut · 2026-09-15

PLAN.md's silver outcome requires cell state to be one of two named values, one where openpyxl's
value cell is int or float, the other where it is `None`. Proposed: `number` and `blank`.

**Alternative rejected:** a boolean `is_blank`. A boolean cannot carry a third state later (a text
value cell is a bad row today, but the EPA plan has `NA` strings), and renaming a column that feeds
SCD Type 2 means a full refresh.

**Why it is written down at all:** the whole plan exists because a blank became a 0 in CarbonWise.
A column whose values are undefined is how that happens twice.

## D3 — The Excel-read route · taken for `first_table` only, closed by D6 · claude · 2026-09-15

PLAN.md's spike asked whether a workbook can be read on Free Edition's serverless compute, and
offered two routes: openpyxl on serverless, or melted locally and uploaded as CSV. The spike
found a third, and it changes the answer for one half of the plan but not the other.

**Proved, on Vishrut's serverless SQL warehouse, against the file already in the volume:**
native Excel reading works. `read_files(…, format => 'excel')` returns the factor rectangle.
Both DESNZ files give 8,742 rows in the data range and 8,740 with an `ID` — the plan's figure,
reached independently of openpyxl.

**The option rules, which are not the ones the library's own syntax suggests:**
- `dataAddress` takes `Sheet name!TopLeft:BottomRight`. A **full range** or a **bare sheet name**.
- An open-ended address (`Factors by Category!A6`) is not parsed as an address at all. It is
  taken as a sheet name, and fails with `EXCEL_DATA_ADDRESS_SHEET_NOT_FOUND` quoting the whole
  string back — an error that reads as "wrong sheet" when the fault is the missing bottom corner.
- The sheet name is **not** quoted. `'Factors by Category'!A6:J8748` fails the same way.
- A range that overshoots the data is padded with all-null rows, not clamped, so the row count
  of a generous range means nothing. `ID IS NOT NULL` is what selects the 8,740.
- `headerRows => '1'` consumes the first row of the range as column names.

**Proposed route, split by what each half needs:**
- **The factor table (first-table, silver):** native Excel, `read_files` with an explicit
  `dataAddress` range and `headerRows => '1'`. No openpyxl in the workspace, no CSV round trip.
- **Bronze (cells):** *not settled by this spike.* `oracle.cells()` keys every non-empty cell by
  (sheet, absolute row, **column letter**) across **all** sheets, including `Front page`. A
  rectangular read of one sheet's data range cannot produce that key: it starts at row 6, names
  columns by header text, and never sees the other sheet. Either bronze changes its key, or the
  cells come from openpyxl or a local melt. Whichever, it is decided before bronze is built.

**Alternative rejected for the factor table:** the DataFrame reader,
`spark.read.format("excel").option(…)`. Same engine, but it **ignores an option name it does not
recognise**, in silence. `read_files` refuses one by name (`ROUTINE_PARAMETER_NOT_FOUND`, with
suggestions). On a plan whose entire subject is values that change without anyone noticing, a
reader that silently drops the instruction that selects the sheet is the wrong tool. This is not
hypothetical: it is how the first attempt at the first table read `Front page` and reported
success — see PROGRESS.md, 2026-09-15.

**Open until confirmed:** whether `read_files`' `_rescued_data` column should be kept in the
factor table or dropped at the read.

## D4 — Pipeline and table names · taken · Vishrut · 2026-12-02

PLAN.md requires table names here before the first pipeline run, because renaming one later means
a full refresh. All are in `workspace.factor_ledger`, made by one pipeline named `factor-ledger`.

- `bronze_cells`: every non-empty cell: `sha256`, `file`, `sheet`, `row`, `column`, `value_type`,
  `value`. `value` is text; `value_type` is the cell's own type, never guessed from the text.
- `silver_factors`: one row per good factor, with part two's columns.
- `silver_quarantine`: rows that broke a rule, with `failed_rules`.
- `fixture_parsed`, `fixture_silver`, `fixture_quarantine`: the committed 10-row fixture.

Rule names: `id_present`, `value_is_number_or_blank`, `uom_present`, `ghg_unit_present`.

**Alternative rejected:** separate `bronze`, `silver` and `gold` schemas. D1 already fixed one
schema, and the prefix says the same thing.

## D5 — Workbook to cell rows: openpyxl inside the pipeline · taken · Vishrut · 2026-12-02

The half D3 left open. Auto Loader reads each xlsx as `binaryFile`, and a Python UDF melts it with
openpyxl, installed through the pipeline's `environment.dependencies`. Both sheets, absolute rows
and column letters are kept, which a rectangular `read_files` cannot do.

**Alternative rejected:** melt locally and upload a CSV. It puts a derived file in the volume with
its own manifest row, and bronze would then hold what this machine wrote, not what the publisher did.
It stays the fallback if openpyxl will not install on Free Edition.

**Consequence for D3:** silver reads bronze's cells, not `read_files`, because silver has to join
back to the cell. Native Excel reading stays the route for the hand-made first table only.

**Open until confirmed:** whether it runs on Free Edition's serverless compute. Nothing has been run
there yet, so PLAN.md's route outcome stays unticked.

**Confirmed 2026-12-02 (closes the open question above):** it runs. Pipeline
`449059b8-fa24-4fb8-94b8-f5beaa0f8d95`, update `35710300-9846-4724-9c75-fa05e2d73d22`: COMPLETED in
under two minutes on Free Edition serverless, with `openpyxl==3.1.5` from
`environment.dependencies`. Bronze came out equal to the oracle on both files. The code was not yet
committed, so this settles the route and not the `bronze-counts` outcome.

## D6 — D3 is closed: native Excel reading made `first_table` and is used nowhere else · taken · claude · 2026-12-23

D3 stayed `proposed` with two things open. Neither is open now.

- **Bronze's half** was settled by D5: openpyxl inside the pipeline. Silver reads bronze's cells, so
  D3's line "the factor table (first-table, silver)" is true only of `first_table`.
- **`_rescued_data`, keep or drop:** leave `first_table` as it is. It is the notebook exercise behind
  one outcome, no later table reads it, and `first-table` compares only the ID and value columns.
  Whether the column is there was not checked: that needs the workspace login.

**Alternative rejected:** remaking `first_table` without the column. That would replace the history
its outcome is about, to tidy a table nothing reads.

## D7 — A number float64 cannot hold is a bad row, not an infinity · proposed · claude · 2026-12-24

D2 gives the state `number` to every value cell openpyxl reads as int or float. That includes `1E+999`,
which openpyxl reads as infinity, and a whole number of 400 digits, which Python holds but a float64
does not. Both reached silver as infinity, and no rule caught them. Proposed: such a cell is a bad row.
It has no state and no value, and the existing rule `value_is_number_or_blank` quarantines it. D2's two
states stay as they are, and so does bronze. Neither DESNZ release has such a cell.

**Alternative rejected:** refusing the whole file. One bad value cell already quarantines its own row, as
text does, and refusing the file would lose every good row in it.

**Known limit:** for `1E+999`, bronze and quarantine show `inf`, because openpyxl has already dropped the
text. For a 400-digit whole number, bronze keeps every digit, but `bronze-counts` stops with an
OverflowError instead of naming the cell. It fails, so nothing wrong passes.
