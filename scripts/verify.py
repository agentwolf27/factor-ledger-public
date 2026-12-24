#!/usr/bin/env python3
"""Check what is true, and say what was compared.

    python scripts/verify.py sources
    python scripts/verify.py first-table
    python scripts/verify.py bronze-counts
    python scripts/verify.py silver-provenance
    python scripts/verify.py expectations

Rules PLAN.md fixes here: every subcommand compares through `compare_keyed` against the oracle,
which reads the spreadsheets itself; a missing file, a missing credential, zero rows or any
exception exits non-zero; nothing is skipped; and the numbers on both sides are printed even when
a check passes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.checks.compare import Mismatch, compare_keyed          # noqa: E402
from src.checks.oracle import Workbook, load_manifest, sha256_of  # noqa: E402

PROFILE = "factor-ledger"
FIRST_TABLE = "workspace.factor_ledger.first_table"
VALUE_HEADER_PREFIX = "GHG Conversion Factor"   # matched ignoring case, spaces and underscores
PIPELINE = "factor-ledger"                # D4, with the table names below
PIPELINE_TARGET = ("workspace", "factor_ledger")
BRONZE = "workspace.factor_ledger.bronze_cells"
SILVER = "workspace.factor_ledger.silver_factors"
FIXTURE_TABLES = "workspace.factor_ledger.fixture_"        # + parsed, silver, quarantine
FIXTURE_JSON = "src/pipeline/fixtures/expectations.json"
CELLS_PER_RELEASE = {2025010: 76124, 2026012: 76130}       # PLAN.md, counted with openpyxl
FACTORS_PER_RELEASE = 8740
NOT_CODE = ("PLAN.md", "TASKS.md", "PROGRESS.md", "DECISIONS.md", "README.md")
EXCLUDED_FROM_KNOWN_BAD = {"job-ui"}     # captures evidence, compares nothing


class CheckFailed(Exception):
    """Anything that makes the outcome untrue."""


# ---------------------------------------------------------------- the workspace, read by CLI
def databricks(*args: str, parse_json: bool = True):
    result = subprocess.run(
        ["databricks", *args, "-p", PROFILE, *(["-o", "json"] if parse_json else [])],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise CheckFailed(f"databricks {' '.join(args)} failed: {result.stderr.strip()[:400]}")
    return json.loads(result.stdout or "null") if parse_json else result.stdout


def uri(volume: str, relative: str = "") -> str:
    """The CLI addresses a volume with a scheme; DECISIONS.md names the path without one."""
    base = "dbfs:" + volume.rstrip("/")
    return f"{base}/{relative}" if relative else base


def volume_files(volume: str) -> dict:
    """Every file under the volume, keyed by path relative to it.

    The walk tracks its own relative prefix rather than parsing the CLI's `path` field, so a
    change in how paths are printed cannot quietly turn a subfolder into an ignored one.
    """
    found, pending = {}, [""]
    while pending:
        prefix = pending.pop()
        for entry in databricks("fs", "ls", uri(volume, prefix)) or []:
            name = str(entry.get("name") or "").rstrip("/").split("/")[-1]
            if not name:
                raise CheckFailed(f"a listing entry under {prefix or '/'} has no name: {entry!r}")
            relative = f"{prefix}/{name}".lstrip("/")
            if entry.get("is_directory"):
                pending.append(relative)
            else:
                found[relative] = entry.get("size")
    return found


def volume_sha256(volume: str, relative: str) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        local = Path(tmp) / Path(relative).name
        databricks("fs", "cp", uri(volume, relative), str(local), parse_json=False)
        if not local.exists():
            raise CheckFailed(f"could not download {relative} from the volume")
        return sha256_of(local)


def sql(statement: str) -> list[dict]:
    warehouses = databricks("warehouses", "list") or []
    if not warehouses:
        raise CheckFailed("no SQL warehouse in this workspace")
    warehouse = next((w for w in warehouses if w.get("state") == "RUNNING"), warehouses[0])
    payload = json.dumps(
        {"warehouse_id": warehouse["id"], "statement": statement, "wait_timeout": "50s"}
    )
    response = databricks("api", "post", "/api/2.0/sql/statements", "--json", payload)
    base = f"/api/2.0/sql/statements/{response.get('statement_id')}"
    deadline = time.monotonic() + 600                    # a stopped warehouse takes a while
    while (state := (response.get("status") or {}).get("state")) in ("PENDING", "RUNNING"):
        if time.monotonic() > deadline:
            raise CheckFailed(f"statement still {state} after 10 minutes: {statement[:120]}")
        time.sleep(5)
        response = databricks("api", "get", base)
    if state != "SUCCEEDED":
        error = ((response.get("status") or {}).get("error") or {}).get("message", "")
        raise CheckFailed(f"statement did not succeed ({state}): {statement[:120]} {error[:300]}")
    manifest = response["manifest"]
    columns = [c["name"] for c in manifest["schema"]["columns"]]
    rows = list((response.get("result") or {}).get("data_array") or [])
    for index in range(1, manifest.get("total_chunk_count") or 0):
        rows += databricks("api", "get", f"{base}/result/chunks/{index}").get("data_array") or []
    if manifest.get("truncated") or len(rows) != manifest.get("total_row_count", len(rows)):
        raise CheckFailed(f"got {len(rows)} of {manifest.get('total_row_count')} rows: "
                          f"{statement[:120]}")
    return [dict(zip(columns, row)) for row in rows]


def fresh_updates(needed: int) -> None:
    """The one pipeline's newest update completed, and `needed` of them ran on committed code."""
    paths = [".", *(f":(exclude){name}" for name in NOT_CODE)]
    git = ["git", "-C", str(ROOT)]
    dirty = subprocess.run([*git, "status", "--porcelain", "--", *paths],
                           capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        raise CheckFailed(f"uncommitted code, so no update can be tied to a commit:\n{dirty}")
    committed = int(subprocess.run([*git, "log", "-1", "--format=%ct", "--", *paths],
                                   capture_output=True, text=True, check=True).stdout)

    # Other projects in the workspace may have pipelines; only one may write to this schema.
    ours = []
    for listed in databricks("pipelines", "list-pipelines") or []:
        spec = (databricks("pipelines", "get", listed["pipeline_id"]) or {}).get("spec") or {}
        schema = spec.get("schema") or spec.get("target")
        if spec.get("name") == PIPELINE or (spec.get("catalog"), schema) == PIPELINE_TARGET:
            ours.append((spec.get("name"), listed["pipeline_id"]))
    if [name for name, _ in ours] != [PIPELINE]:
        raise CheckFailed(f"expected one pipeline on {'.'.join(PIPELINE_TARGET)}, {PIPELINE!r}; "
                          f"found {ours}")
    listing = databricks("pipelines", "list-updates", ours[0][1]) or {}
    updates = [u for u in listing.get("updates") or [] if not u.get("validate_only")]
    updates.sort(key=lambda u: u["creation_time"], reverse=True)
    if not updates or updates[0]["state"] != "COMPLETED":
        raise CheckFailed(f"newest update: {updates[0] if updates else 'none'}")
    fresh = [u for u in updates
             if u["state"] == "COMPLETED" and u["creation_time"] > committed * 1000]
    print(f"  newest update {updates[0]['update_id']}; {len(fresh)} completed since the last "
          f"code commit, {needed} needed")
    if len(fresh) < needed:
        raise CheckFailed(f"{len(fresh)} completed updates since the last code commit, "
                          f"{needed} needed")


# ---------------------------------------------------------------- what DECISIONS.md decided
def decided_paths() -> tuple[str, str]:
    text = (ROOT / "DECISIONS.md").read_text(encoding="utf-8")
    volume = re.search(r"/Volumes/[A-Za-z0-9_./-]+", text)
    manifest = re.search(r"`(data/[A-Za-z0-9_./-]+\.csv)`", text)
    if not volume or not manifest:
        raise CheckFailed("DECISIONS.md does not name both the volume path and the manifest")
    return volume.group(0).rstrip("/"), manifest.group(1)


def is_tracked(path: str) -> bool:
    return subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "--error-unmatch", path],
        capture_output=True, text=True,
    ).returncode == 0


# ---------------------------------------------------------------- the checks
def check_sources() -> None:
    volume_path, manifest_path = decided_paths()
    print(f"  volume {volume_path}\n  manifest {manifest_path}")
    if not is_tracked(manifest_path):
        raise CheckFailed(f"{manifest_path} is not tracked in git")

    rows = load_manifest(ROOT, manifest_path)
    progress = (ROOT / "PROGRESS.md").read_text(encoding="utf-8")
    for row in rows:
        host = row.url.split("/")[2] if "//" in row.url else ""
        if not host.endswith("gov.uk"):
            raise CheckFailed(f"{row.name}: url host {host!r} is not gov.uk")
        if not row.licence.strip():
            raise CheckFailed(f"{row.name}: no licence")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", row.retrieved):
            raise CheckFailed(f"{row.name}: retrieved {row.retrieved!r} is not a date")
        local = ROOT / row.path
        if not local.exists():
            raise CheckFailed(f"{row.path} is in the manifest but not on disk")
        local_hash = sha256_of(local)
        if local_hash != row.sha256:
            raise CheckFailed(f"{row.name}: local sha256 {local_hash[:12]}… ≠ manifest")
        if row.sha256 not in progress:
            raise CheckFailed(f"{row.name}: its sha256 is not recorded in PROGRESS.md")

    # the volume is flat, so two files with one name would hide each other
    expected = unique("manifest", ((row.name, row.sha256) for row in rows))
    actual = {name: volume_sha256(volume_path, name) for name in volume_files(volume_path)}
    COMPARISONS["sources"](expected, actual)


def check_first_table() -> None:
    history = sql(f"DESCRIBE HISTORY {FIRST_TABLE}")
    updates = [h for h in history if (h.get("operation") or "").upper() == "UPDATE"]
    if not updates:
        raise CheckFailed(f"{FIRST_TABLE} has no UPDATE in its history")
    update_version = max(int(h["version"]) for h in updates)
    print(f"  {FIRST_TABLE}: UPDATE at version {update_version}")

    columns = [r["col_name"] for r in sql(f"DESCRIBE {FIRST_TABLE}") if r.get("col_name")]
    id_column, value_column = _columns(columns)
    print(f"  key column `{id_column}`, value column `{value_column}`")

    before = sql(
        f'SELECT `{id_column}` AS k, `{value_column}` AS v '
        f'FROM {FIRST_TABLE} VERSION AS OF {update_version - 1}'
    )
    after = sql(f'SELECT `{id_column}` AS k, `{value_column}` AS v FROM {FIRST_TABLE}')
    row = next(r for r in load_manifest(ROOT, decided_paths()[1]) if r.release == 2025010)
    oracle = Workbook(ROOT / row.path, row.sha256).factors()

    before_by_key = {r["k"]: (None if r["v"] is None else float(r["v"])) for r in before}
    if len(before_by_key) != len(before):
        raise CheckFailed(f"{FIRST_TABLE} has duplicate keys: {len(before)} rows, "
                          f"{len(before_by_key)} distinct")
    expected = {key: factor.value for key, factor in oracle.items()}
    COMPARISONS["first-table"](expected, before_by_key)

    if len(after) != len(before):
        raise CheckFailed(f"the UPDATE changed the row count: {len(before)} → {len(after)}")
    if {r["k"] for r in after} != set(before_by_key):
        raise CheckFailed("the UPDATE changed the keys, not only a value")
    changed = [r["k"] for r in after if not _same(r["v"], before_by_key.get(r["k"]))]
    print(f"  rows changed by the UPDATE: {len(changed)}")
    if len(changed) != 1:
        raise CheckFailed(f"expected exactly one changed row, found {len(changed)}")


def _normalise(name: str) -> str:
    """Delta refuses spaces in column names, so the table may carry the header verbatim or
    snake_cased. Neither spelling changes what is being compared."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _columns(columns: list[str]) -> tuple[str, str]:
    ids = [c for c in columns if _normalise(c) == "id"]
    values = [c for c in columns if _normalise(c).startswith(_normalise(VALUE_HEADER_PREFIX))]
    if len(ids) != 1 or len(values) != 1:
        raise CheckFailed(
            f"{FIRST_TABLE} needs exactly one `ID` column and one `{VALUE_HEADER_PREFIX} …` "
            f"column; found {ids} and {values}"
        )
    return ids[0], values[0]


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return float(a) == float(b)


def oracle_workbooks() -> list[tuple]:
    """(manifest row, workbook) for both DESNZ files, with the release read from each workbook."""
    rows = load_manifest(ROOT, decided_paths()[1])
    if {r.release for r in rows} != set(CELLS_PER_RELEASE):
        raise CheckFailed(f"manifest releases are {[r.release for r in rows]}")
    out = []
    for row in rows:
        book = Workbook(ROOT / row.path, row.sha256)
        if book.release() != row.release:
            raise CheckFailed(f"{row.name}: workbook says {book.release()}, manifest {row.release}")
        out.append((row, book))
    return out


def unique(name: str, pairs) -> dict:
    """A dict, refusing duplicate keys instead of collapsing them."""
    out = {}
    for key, value in pairs:
        if key in out:
            raise CheckFailed(f"{name}: duplicate key {key!r}")
        out[key] = value
    return out


def only_manifest_files(table: str, books) -> None:
    held = {r["sha256"] for r in sql(f"SELECT DISTINCT sha256 FROM {table}")}
    if held != {row.sha256 for row, _ in books}:
        raise CheckFailed(f"{table} holds files {sorted(map(str, held))}, not the manifest's two")


def read_as(convert, text):
    """`text` converted, or left alone when it cannot be, so the comparison names its row."""
    try:
        return convert(text)
    except (TypeError, ValueError):
        return text


# bronze
def bronze_expected(sha256: str, book: Workbook) -> dict:
    """Numbers and text as they are. A date or boolean keeps its type beside its text."""
    def typed(value):
        if isinstance(value, bool):
            return "boolean", str(value)
        return ("datetime", value.isoformat()) if isinstance(value, dt.datetime) else value

    return {(sha256, *key): typed(value) for key, value in book.cells().items()}


def bronze_actual(sha256: str, rows) -> dict:
    """Bronze says what type each cell was; a wrong type then fails the comparison."""
    def typed(kind, text):
        value = read_as(float, text) if kind == "number" else text
        plain = isinstance(value, float) if kind == "number" else kind == "text"
        return value if plain else (kind, text)

    return unique("bronze", (
        ((sha256, r["sheet"], int(r["row"]), r["column"]), typed(r["value_type"], r["value"]))
        for r in rows
    ))


def check_bronze_counts() -> None:
    fresh_updates(2)
    books = oracle_workbooks()
    only_manifest_files(BRONZE, books)
    for row, book in books:
        expected = bronze_expected(row.sha256, book)
        if len(expected) != CELLS_PER_RELEASE[row.release]:
            raise CheckFailed(f"{row.name}: openpyxl sees {len(expected)} cells, PLAN.md says "
                              f"{CELLS_PER_RELEASE[row.release]}")
        actual = bronze_actual(row.sha256, sql(
            f"SELECT sheet, `row`, `column`, value_type, value FROM {BRONZE} "
            f"WHERE sha256 = '{row.sha256}'"))
        print(f"  release {row.release}")
        COMPARISONS["bronze-counts"](expected, actual)


# silver
SILVER_TEXT = ("id", "cell_state", "uom", "ghg_unit", "publisher", "gas", "gwp_basis",
               "scope", "level_1", "level_2", "level_3", "level_4", "column_text")
SILVER_COLUMNS = ("sheet", "row", "value_column", "release", "value", *SILVER_TEXT)


def as_text(value):
    """What silver's text column holds for a cell with a number or a boolean in it.

    A number too large for a float has lost its digits, so it stays a number and fails the check.
    """
    if isinstance(value, float) and not math.isfinite(value):
        return value
    return str(value) if isinstance(value, (bool, int, float)) else value


def silver_expected(row, book: Workbook) -> dict:
    out = {}
    for key, f in book.factors().items():
        fields = {
            "id": key, "cell_state": f.cell_state, "uom": f.uom, "ghg_unit": f.ghg_unit,
            "publisher": "DESNZ", "gas": None, "gwp_basis": None,
            **dict(zip(SILVER_TEXT[-6:], map(as_text, f.descriptions))),
            "value": f.value, "release": row.release,
        }
        place = (row.sha256, "Factors by Category", f.row, book.value_column_letter)
        out.update({(*place, name): value for name, value in fields.items()})
    return out


def silver_actual(sha256: str, rows) -> dict:
    def pairs():
        for r in rows:
            place = (sha256, r["sheet"], int(r["row"]), r["value_column"])
            yield (*place, "value"), read_as(float, r["value"])
            yield (*place, "release"), read_as(int, r["release"])
            for name in SILVER_TEXT:
                yield (*place, name), r[name]
    return unique("silver", pairs())


def check_silver_provenance() -> None:
    fresh_updates(1)
    books = oracle_workbooks()
    only_manifest_files(SILVER, books)
    columns = ", ".join(f"`{c}`" for c in SILVER_COLUMNS)
    for row, book in books:
        print(f"  release {row.release}: rows {book.header_row + 1}–{book.last_row}")
        expected = silver_expected(row, book)
        factors = len(expected) // (len(SILVER_TEXT) + 2)
        if factors != FACTORS_PER_RELEASE:
            raise CheckFailed(f"{row.name}: openpyxl sees {factors} factors")
        rows = sql(f"SELECT {columns} FROM {SILVER} WHERE sha256 = '{row.sha256}'")
        print(f"  factors: expected {factors}, actual {len(rows)}; compared field by field")
        COMPARISONS["silver-provenance"](expected, silver_actual(row.sha256, rows))


# expectations
def expectations_expected(records: list[dict]) -> dict:
    """The fixture says which rule each row breaks; row 1 of its sheet is the header."""
    out = {}
    for number, record in enumerate(records, start=2):
        key, value, rule = record["cells"][0], record["cells"][-1], record["breaks"]
        out["parsed", number] = key
        out["quarantine" if rule else "silver", number] = rule or key
        if not rule:
            out["silver value", number] = value
    return out


def expectations_actual(parsed, silver, quarantine) -> dict:
    def pairs():
        for r in parsed:
            yield ("parsed", int(r["row"])), r["id"]
        for r in silver:
            yield ("silver", int(r["row"])), r["id"]
            yield ("silver value", int(r["row"])), read_as(float, r["value"])
        for r in quarantine:
            yield ("quarantine", int(r["row"])), r["rules"]
    return unique("fixture", pairs())


def check_expectations() -> None:
    fresh_updates(1)
    if not is_tracked(FIXTURE_JSON):
        raise CheckFailed(f"{FIXTURE_JSON} is not tracked in git")
    records = json.loads((ROOT / FIXTURE_JSON).read_text(encoding="utf-8"))["rows"]
    seeded = sum(1 for r in records if r["breaks"])
    print(f"  fixture: {len(records)} rows, {seeded} seeded bad")
    if (len(records), seeded) != (10, 3):
        raise CheckFailed("the fixture must hold 10 rows, 3 of them bad")
    COMPARISONS["expectations"](expectations_expected(records), expectations_actual(
        sql(f"SELECT `row`, id FROM {FIXTURE_TABLES}parsed"),
        sql(f"SELECT `row`, id, value FROM {FIXTURE_TABLES}silver"),
        sql(f"SELECT `row`, array_join(failed_rules, ',') AS rules "
            f"FROM {FIXTURE_TABLES}quarantine"),
    ))


# ---------------------------------------------------------------- registries
COMPARISONS = {
    "sources": lambda expected, actual: compare_keyed("volume files", expected, actual),
    "first-table": lambda expected, actual: compare_keyed(
        "first table, version before the update", expected, actual
    ),
    "bronze-counts": lambda expected, actual: compare_keyed("bronze cells", expected, actual),
    "silver-provenance": lambda expected, actual: compare_keyed("silver fields", expected, actual),
    "expectations": lambda expected, actual: compare_keyed("fixture rows", expected, actual),
}

DISPATCH = {
    "sources": check_sources,
    "first-table": check_first_table,
    "bronze-counts": check_bronze_counts,
    "silver-provenance": check_silver_provenance,
    "expectations": check_expectations,
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=sorted(DISPATCH))
    name = parser.parse_args().check
    print(f"{name}:")
    try:
        DISPATCH[name]()
    except (CheckFailed, Mismatch) as failure:
        print(f"\nFAILED {name}: {failure}")
        return 1
    except Exception as unexpected:                      # nothing is skipped, ever
        print(f"\nFAILED {name}: unexpected {type(unexpected).__name__}: {unexpected}")
        return 1
    print(f"PASSED {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
