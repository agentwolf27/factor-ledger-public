"""The parsing rules PLAN.md names, tested without a workspace."""

import pytest

from src.checks.oracle import (
    BLANK,
    NUMBER,
    BadRow,
    StaleRelease,
    assert_newer_release,
    release_integer,
    value_state,
)


def test_blank_is_null():
    """An empty value cell is blank, and blank is null — not zero."""
    assert value_state(None) == (BLANK, None)
    state, number = value_state(0)
    assert (state, number) == (NUMBER, 0.0)          # a real 0 is still a number
    assert value_state(None)[1] is not 0             # noqa: F632 - identity is the point
    assert value_state(None)[1] != 0.0


def test_text_value_is_bad_row():
    """Text in a value cell is a bad row: never 0, never null. A number is the control."""
    with pytest.raises(BadRow) as caught:
        value_state("0")
    assert "text" in str(caught.value)
    with pytest.raises(BadRow):
        value_state("")
    with pytest.raises(BadRow):
        value_state(True)                            # booleans are not numbers
    assert value_state(0.13096) == (NUMBER, 0.13096)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), 10**400, -10**400],
                         ids=["inf", "-inf", "401 digits", "-401 digits"])
def test_a_number_beyond_float64_is_bad_row(value):
    """It is a bad row, not an infinity. The largest float64 is the control."""
    with pytest.raises(BadRow, match="beyond float64"):
        value_state(value)
    assert value_state(1.7976931348623157e308) == (NUMBER, 1.7976931348623157e308)


def test_release_version_sort():
    """The release integer sorts, and refuses what it cannot tell apart."""
    assert release_integer(2025, 1) == 2025010       # the 2025 file states version 1
    assert release_integer(2026, 1.2) == 2026012     # the 2026 file states version 1.2
    assert release_integer(2025, 1) < release_integer(2026, 1.2)
    assert release_integer(2026, 1.1) < release_integer(2026, 1.9)
    with pytest.raises(ValueError):
        release_integer(2026, 1.25)                  # two decimal places cannot be represented
    with pytest.raises(ValueError):
        release_integer(2026, 100)


@pytest.mark.parametrize("version", ["NaN", "Infinity", float("nan"), float("-inf")])
def test_a_version_that_is_not_a_finite_number_is_refused(version):
    with pytest.raises(ValueError, match="is not a finite number"):
        release_integer(2026, version)


def test_stale_version_fails():
    """A release at or below the newest processed one fails, naming both integers."""
    with pytest.raises(StaleRelease) as caught:
        assert_newer_release(2026012, 2025010)
    message = str(caught.value)
    assert "2025010" in message and "2026012" in message
    with pytest.raises(StaleRelease):
        assert_newer_release(2026012, 2026012)       # the same version re-uploaded
    assert assert_newer_release(2025010, 2026012) == 2026012   # the control: newer is fine
