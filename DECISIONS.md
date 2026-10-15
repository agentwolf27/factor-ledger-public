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

## D3 — The Excel-read route · proposed · claude · 2026-09-15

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
