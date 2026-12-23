"""Fail the run when a test is skipped or xfailed.

PLAN.md's known-bad outcome is only honest if every case really ran. `pytest` exits 0 when tests
skip, so a deleted fixture or a missing workspace would read as green. This plugin is loaded with
`-p tests.verify.no_skip`, which means deleting it changes the command and fails loudly rather
than quietly weakening the check.
"""

_soft: list[str] = []


def pytest_runtest_logreport(report):
    if report.skipped or getattr(report, "wasxfail", None) is not None:
        _soft.append(report.nodeid)


def pytest_collectreport(report):
    """A file skipped while being imported runs no test, so no test report would mention it."""
    if report.skipped:
        _soft.append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    if _soft:
        print("\nno_skip: these tests did not run as real assertions:")
        for nodeid in sorted(set(_soft)):
            print(f"  {nodeid}")
        session.exitstatus = 1
