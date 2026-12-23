"""no_skip must fail a run that left tests out, including a whole file skipped at collection.

pytest is run in a subprocess, because the plugin changes the exit status of the run it is in.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CLEAN = "def test_runs():\n    assert True\n"


def run(folder: Path, **files: str) -> subprocess.CompletedProcess:
    for name, source in files.items():
        (folder / f"{name}.py").write_text(source)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-p", "tests.verify.no_skip",
         f"--rootdir={folder}", str(folder)],
        cwd=folder, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(ROOT)})


def test_a_file_skipped_at_collection_fails_the_run_and_is_named(tmp_path):
    result = run(tmp_path, test_clean=CLEAN,
                 test_gone="import pytest\n\npytest.importorskip('not_a_module')\n")
    assert result.returncode == 1, result.stdout
    assert "test_gone.py" in result.stdout.partition("no_skip:")[2], result.stdout


def test_a_clean_file_still_passes(tmp_path):
    result = run(tmp_path, test_clean=CLEAN)
    assert result.returncode == 0, result.stdout
    assert "no_skip:" not in result.stdout


@pytest.mark.parametrize("body", [
    "@pytest.mark.skip\ndef test_soft():\n    pass\n",
    "def test_soft():\n    pytest.skip()\n",
    "def test_soft():\n    pytest.xfail()\n",
    "@pytest.mark.xfail\ndef test_soft():\n    assert True\n",
], ids=["skip mark", "skip call", "xfail call", "xpass"])
def test_a_soft_test_fails_the_run_and_is_named(tmp_path, body):
    result = run(tmp_path, test_clean=CLEAN, test_other="import pytest\n\n\n" + body)
    assert result.returncode == 1, result.stdout
    assert "test_other.py::test_soft" in result.stdout.partition("no_skip:")[2], result.stdout
