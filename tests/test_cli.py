"""
Smoke tests: run the bp command on the demo data folder.

They check that the commands work together end to end (exit codes, files
written and moved), not the numbers or the PDF layout: the unit tests cover
the numbers, and the PDFs are checked by eye. Each command runs in its own
process with BP_HOME set to a temporary folder, just as from the shell.
"""

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from bp_report import data, demo


#------------------------------------------------------------------------------
# Helpers and fixtures
#------------------------------------------------------------------------------
def bp(home: Path | str, *args: str) -> subprocess.CompletedProcess[str]:
    """Run bp with the given data folder ("" for unset) and return its result."""
    return subprocess.run(
        [sys.executable, "-m", "bp_report.cli", *args],
        env=os.environ | {"BP_HOME": str(home)},
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create the demo data folder and import its inbox, once for this file."""
    home = tmp_path_factory.mktemp("demo")
    for command in ("demo", "import"):
        result = bp(home, command)
        assert result.returncode == 0, result.stderr

    return home


#------------------------------------------------------------------------------
# bp demo
#------------------------------------------------------------------------------
def test_demo_refuses_folder_with_files(tmp_path: Path) -> None:
    (tmp_path / "bp.csv").write_text("real data")

    result = bp(tmp_path, "demo")

    assert result.returncode != 0
    assert "new or empty folder" in result.stderr
    assert (tmp_path / "bp.csv").read_text() == "real data"


def test_demo_is_repeatable(tmp_path: Path) -> None:
    # A fixed end, so a run across midnight can't change the dates
    demo.create(tmp_path / "a", end=date(2026, 12, 15))
    demo.create(tmp_path / "b", end=date(2026, 12, 15))

    # XLSX files hold their creation time, so compare the text files only
    for path in sorted((tmp_path / "a").rglob("*.*")):
        if path.suffix != ".xlsx":
            twin = tmp_path / "b" / path.relative_to(tmp_path / "a")
            assert path.read_bytes() == twin.read_bytes(), path.name


#------------------------------------------------------------------------------
# bp import
#------------------------------------------------------------------------------
def test_import_archives_inbox(home: Path) -> None:
    assert not any((home / "data" / "inbox").iterdir())
    assert len(list((home / "data" / "imported").iterdir())) == len(demo.EXPORTS)


def test_import_builds_clean_master(home: Path) -> None:
    master = pd.read_csv(home / "data" / "bp.csv", dtype=data.DTYPES)

    assert not master.duplicated(data.KEY).any()  # The overlap is counted once
    assert not data.implausible(master).any()  # The broken reading is skipped
    assert master["date"].max() == str(date.today() - timedelta(days=1))
    assert set(master["source"]) == {"legacy", "omron"}


def test_reimport_adds_nothing(home: Path) -> None:
    archived = sorted((home / "data" / "imported").iterdir())[0]

    result = bp(home, "import", str(archived))

    assert result.returncode == 0, result.stderr
    assert "0 new" in result.stdout


#------------------------------------------------------------------------------
# bp stats, report and trend
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "args",
    [
        [],
        ["-D", "--last", "14"],
        ["-M", "--last", "12"],
        ["-Q"],
        ["-Y"],
        ["--from", "2026-06-01", "--to", "2026-08-31"],
    ],
    ids=lambda args: " ".join(args) or "dashboard",
)
def test_stats(home: Path, args: list[str]) -> None:
    result = bp(home, "stats", *args)

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip()


@pytest.mark.parametrize("command", ["report", "trend"])
def test_pdf_commands(home: Path, command: str) -> None:
    result = bp(home, command)

    assert result.returncode == 0, result.stderr
    pdf = Path(result.stdout.strip())
    assert pdf.parent == home / "reports"
    assert pdf.read_bytes().startswith(b"%PDF")


def test_stats_without_readings(tmp_path: Path) -> None:
    result = bp(tmp_path, "stats")

    assert result.returncode != 0
    assert "bp import" in result.stderr


# An empty BP_HOME counts as unset and keeps the repo's .env from filling it in
@pytest.mark.parametrize("option", ["--help", "--version", "demo --help"])
def test_help_without_data_dir(option: str) -> None:
    result = bp("", *option.split())

    assert result.returncode == 0
    assert result.stdout


@pytest.mark.parametrize("command", ["import", "stats", "report", "trend", "demo"])
def test_commands_without_data_dir(command: str) -> None:
    result = bp("", command)

    assert result.returncode == 1
    assert result.stderr == "ERROR: BP_HOME not set (see .env.example)\n"


def test_missing_data_dir(tmp_path: Path) -> None:
    result = bp(tmp_path / "missing", "stats")

    assert result.returncode == 1
    assert result.stderr.startswith("ERROR: Data folder not found")
