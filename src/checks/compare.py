"""Comparison that cannot quietly agree.

Every check in scripts/verify.py compares through `compare_keyed`. One function, so one place
has to be right — and one place gets the known-bad cases in tests/verify/.

The rule that matters: a blank is not a zero and not an empty string. That is the bug this whole
project exists because of (a missing quantity stored as 0 km, priced at 0 kg, with a real citation
attached), and a comparison that fills nulls before comparing would let it back in silently.
"""

from __future__ import annotations

import datetime as _dt
import math


class Mismatch(Exception):
    """Raised when two keyed sets disagree. Its message names the keys."""


def same_value(expected, actual) -> bool:
    """True when two cell values are the same value.

    None equals only None — never 0, never ''. Numbers compare as float64. Datetimes compare as
    ISO text, because one side has been through a warehouse and back. Booleans are not numbers:
    True == 1 in Python, and an accidental boolean should be caught, not absorbed.
    """
    if expected is None or actual is None:
        return expected is None and actual is None
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(expected) is type(actual) and expected == actual
    if isinstance(expected, _dt.datetime) or isinstance(actual, _dt.datetime):
        return _iso(expected) == _iso(actual)
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        a, b = float(expected), float(actual)
        if math.isnan(a) or math.isnan(b):
            return False
        return a == b
    if isinstance(expected, (int, float)) != isinstance(actual, (int, float)):
        return False  # "12" is not 12: the type comes from the cell, not from parsing text
    return expected == actual


def _iso(value) -> str:
    if isinstance(value, _dt.datetime):
        return value.isoformat()
    return str(value)


def describe(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, str):
        return repr(value)
    return f"{value!r}"


def compare_keyed(name: str, expected: dict, actual: dict, *, sample: int = 3) -> None:
    """Compare two keyed sets and print what was compared. Raise Mismatch naming the first keys.

    Counts alone can match while every row is wrong, so this compares the sets themselves. It
    prints the numbers on both sides even when it passes: a check that says nothing is a check
    nobody can sanity-read.
    """
    missing = sorted(set(expected) - set(actual), key=repr)
    extra = sorted(set(actual) - set(expected), key=repr)
    differing = sorted(
        (k for k in set(expected) & set(actual) if not same_value(expected[k], actual[k])),
        key=repr,
    )
    print(
        f"  {name}: expected {len(expected)} rows, actual {len(actual)}; "
        f"missing {len(missing)}, extra {len(extra)}, differing {len(differing)}"
    )
    if not (missing or extra or differing):
        return

    lines = [f"{name}: {len(missing)} missing, {len(extra)} extra, {len(differing)} differing"]
    for key in missing[:sample]:
        lines.append(f"  missing key {key!r} (expected {describe(expected[key])})")
    for key in extra[:sample]:
        lines.append(f"  unexpected key {key!r} (actual {describe(actual[key])})")
    for key in differing[:sample]:
        lines.append(
            f"  key {key!r}: expected {describe(expected[key])}, actual {describe(actual[key])}"
        )
    raise Mismatch("\n".join(lines))
