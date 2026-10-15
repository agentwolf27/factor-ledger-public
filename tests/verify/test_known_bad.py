"""Every comparison must fail on bad data, offline, or it is not a check.

The cases feed the oracle's own shape of rows to the same comparison the real check uses, alter
one row, and require the failure to name the altered key. No workspace, no credentials: a case
that needed either would turn red on an expired token and read as a regression.
"""

import pytest

from scripts import verify
from src.checks.compare import Mismatch, compare_keyed

CHECKED = sorted(set(verify.DISPATCH) - verify.EXCLUDED_FROM_KNOWN_BAD)


def rows() -> dict:
    """Oracle-shaped rows: a number, a blank, and a piece of text."""
    return {"1_100_1000_15_1": 0.13096, "2_200_2000_15_1": None, "3_300_3000_15_1": "kWh"}


def test_exclusion_set_is_exactly_job_ui():
    """Widening the exclusion set has to be a visible edit here and in PLAN.md."""
    assert verify.EXCLUDED_FROM_KNOWN_BAD == {"job-ui"}


@pytest.mark.parametrize("name", CHECKED)
def test_every_subcommand_has_a_comparison(name):
    assert name in verify.COMPARISONS, f"{name} has no comparison, so it has no known-bad case"


@pytest.mark.parametrize("name", CHECKED)
def test_passes_unaltered(name):
    verify.COMPARISONS[name](rows(), dict(rows()))


@pytest.mark.parametrize("name", CHECKED)
def test_fails_on_one_altered_value(name):
    altered = dict(rows())
    altered["1_100_1000_15_1"] = 0.13097
    with pytest.raises(Mismatch) as caught:
        verify.COMPARISONS[name](rows(), altered)
    assert "1_100_1000_15_1" in str(caught.value)


@pytest.mark.parametrize("name", CHECKED)
def test_fails_on_a_missing_row(name):
    altered = dict(rows())
    del altered["2_200_2000_15_1"]
    with pytest.raises(Mismatch) as caught:
        verify.COMPARISONS[name](rows(), altered)
    assert "2_200_2000_15_1" in str(caught.value)


@pytest.mark.parametrize("name", CHECKED)
def test_fails_on_an_extra_row(name):
    altered = dict(rows())
    altered["9_999_9999_99_9"] = 1.0
    with pytest.raises(Mismatch) as caught:
        verify.COMPARISONS[name](rows(), altered)
    assert "9_999_9999_99_9" in str(caught.value)


@pytest.mark.parametrize("name", CHECKED)
def test_fails_when_a_null_becomes_zero(name):
    """The CarbonWise bug, in the checker: a blank filled with 0 must not compare equal."""
    altered = dict(rows())
    altered["2_200_2000_15_1"] = 0
    with pytest.raises(Mismatch) as caught:
        verify.COMPARISONS[name](rows(), altered)
    assert "2_200_2000_15_1" in str(caught.value)


@pytest.mark.parametrize("name", CHECKED)
def test_fails_when_a_null_becomes_an_empty_string(name):
    altered = dict(rows())
    altered["2_200_2000_15_1"] = ""
    with pytest.raises(Mismatch) as caught:
        verify.COMPARISONS[name](rows(), altered)
    assert "2_200_2000_15_1" in str(caught.value)


def test_text_that_parses_as_a_number_is_not_that_number():
    """float('1_100_1000_15_1') is 11001000151.0 — a factor ID must never compare as a number."""
    with pytest.raises(Mismatch):
        compare_keyed("types", {"k": 11001000151.0}, {"k": "1_100_1000_15_1"})
    with pytest.raises(Mismatch):
        compare_keyed("types", {"k": 12.0}, {"k": "12"})


def test_a_datetime_compares_as_iso_text():
    import datetime

    compare_keyed(
        "dates",
        {"k": datetime.datetime(2025, 6, 10)},
        {"k": "2025-06-10T00:00:00"},
    )
    with pytest.raises(Mismatch):
        compare_keyed("dates", {"k": datetime.datetime(2025, 6, 10)}, {"k": "2025-06-10"})
