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

## D3 — The Excel-read route · taken for bronze, factor table as proposed · claude · 2026-09-15, bronze 2026-12-02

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

**Bronze, decided 2026-12-02: melted locally, uploaded as a cells CSV, read by Auto Loader.**
`scripts/melt_cells.py` runs `src/bronze/melt.py` over each source workbook in the manifest on
Vishrut's machine. It writes `data/cells/<workbook stem>.cells.csv` (git-ignored) and prints the
manifest row the CSV needs. The CSV reaches the volume like any other file, one manifest row at a
time after `sources` passes, and the pipeline's bronze table reads it with Auto Loader
(`src/pipelines/bronze.py`). A cells CSV's manifest row names its workbook's sha256 in
`derived_from`, carries the same publisher, release and licence, and has no URL. `sources` now
checks that.

*Why this route, from the evidence that exists:*
- **Native Excel cannot give bronze's key.** That is the spike above: one rectangular range of
  one sheet, columns named by header text, rows relative to the range. Bronze needs every sheet,
  `Front page` included, keyed by absolute row and column letter.
- **openpyxl on serverless is unconfirmed, and nothing here can confirm it.** Nothing in this repo
  shows a Free Edition pipeline installing a PyPI package. PLAN.md's tester round 1 lists that
  reachability as unconfirmed, and Free Edition's outbound access does not reach gov.uk (PLAN.md,
  Out of scope). This route was **not tried and not disproved**. It was not chosen because it
  could not be verified without spending workspace quota.
- **The local melt is checkable offline, and was checked.** In a session with no workspace and no
  raw files, it was compared cell for cell with the independent oracle on generated workbooks.
  Those workbooks cover several sheets (one hidden), blank against 0 against the text `"0"`,
  numbers, datetimes, booleans, error cells, text with edge whitespace, quotes, newlines and
  non-ASCII, absolute coordinates as far as `AB300`, and both files' hashes. The output is
  byte-identical when rerun. See PROGRESS.md, 2026-12-02.
- **On the real workbooks it matches the oracle exactly.** The CSVs melted from both DESNZ
  files equal openpyxl's cells, 76,124 and 76,130, in value and in type:
  `python scripts/verify.py cells-csv`, PROGRESS.md 2026-12-02, later entry. The Free Edition
  half, Auto Loader reading those CSVs, is still unrun.

*Found while building it:* openpyxl's read-only mode trusts the sheet's stored `<dimension>`
tag. A workbook whose tag claimed `A1:B2` lost 5 of its 7 cells with no error. The melt calls
`reset_dimensions()` on every sheet, and a test builds exactly that workbook.

*What would reverse it:* `bronze-counts` failing on the real files for a reason the CSV causes.
One such reason was found and fixed before any upload. On local Spark 4.1.1 the CSV reader turns a
quoted `""` into null, because its default `nullValue` is `""`. The pipeline now sets `nullValue`
to U+0000, which no `.xlsx` can contain (XML 1.0 forbids it) and which the melt refuses.
`scripts/spark_bronze_local.py synthetic` runs in CI and fails, naming the cell, when that option
is removed.

*Consequence to remember:* Auto Loader ingests each file once and never removes its rows. If the
melt's output for a workbook ever changes (a melt fix, or an openpyxl upgrade that reads
something differently), uploading the new CSV puts every cell in bronze twice. `bronze-counts`
then fails on duplicates. `melt_cells.py` refuses to proceed when a regenerated CSV's sha256
differs from the one the manifest already records, so the change is seen before upload. The fix
then is a full refresh, which is a decision, not a rerun.

## D4 — The bronze table and its row contract · taken · Vishrut · 2026-12-02

PLAN.md requires table names before the first pipeline run. Proposed by claude, confirmed by
Vishrut on 2026-12-02 ("D4 confirmed, bronze_cells is fine"), before any pipeline exists:

- **Table:** `workspace.factor_ledger.bronze_cells`.
- **Columns:** `source_file`, `source_sha256` (the sha256 of the workbook bytes the melt parsed,
  computed by the melt, not copied from the manifest), `sheet`, `cell_row` (1-based worksheet row,
  INT), `cell_column` (Excel letter), `value_type`, `value` (text), and `ingested_path` (the
  volume file Auto Loader read, from `_metadata.file_path`).
- **`value_type`** is one of `number`, `datetime`, `text`, `boolean`, `error`. It comes from
  openpyxl's cell, never from parsing text. A number is written as Python's shortest round-trip
  `repr` (`str` for an int), so it reads back as the same float64. A datetime is `isoformat()`
  text. Text is exact, never stripped. A boolean is `TRUE` or `FALSE`. An error is its code
  (`#N/A`).
- **Only blank cells are absent.** A cell is omitted only when openpyxl reads no value. A formula
  with no cached value fails the melt, and so does a time-only or duration cell: PLAN.md defines
  datetimes only, so those need a decision before they can be loaded.
- **The CSV:** UTF-8, a header row, every field quoted, `"` doubled inside a field, `\n` line ends,
  ordered by sheet (workbook order), row, then column index. The same workbook gives the same bytes.
  The pipeline reads it with `nullValue` set to U+0000, so an empty text cell stays `''`. A cell
  holding U+0000 fails the melt (added 2026-12-02, after Vishrut's confirmation: it changes how
  the CSV is read, not the table name or its columns).

**Alternative rejected:** cell values stored only as text, with the type left for silver to infer.
`"0"` and `0`, or `"1_100_1000_15_1"` and a number, would then differ only in how silver guesses.
Here they differ in a column that `bronze-counts` checks against openpyxl's type.
