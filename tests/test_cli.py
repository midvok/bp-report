"""
Smoke tests: run the bp command on the demo data folder.

They check that the commands work together end to end (exit codes, files
written and moved), not the numbers or the PDF layout: the unit tests cover
the numbers, and the PDFs are checked by eye. Each command runs in its own
process with BP_HOME set to a temporary folder, just as from the shell; the
demo commands get a temporary cache folder through XDG_CACHE_HOME (not on
Windows, which ignores it).
"""

import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

from bp_report import data, demo
from bp_report.datadir import user_env_file


#------------------------------------------------------------------------------
# Helpers and fixtures
#------------------------------------------------------------------------------
def bp(home: Path | str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    """Run bp with a data folder ("" for unset) and extra environment variables."""
    return subprocess.run(
        [sys.executable, "-m", "bp_report.cli", *args],
        env=os.environ | {"BP_HOME": str(home)} | env,
        capture_output=True,
        text=True,
    )


@pytest.fixture(scope="module")
def home(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create the demo data folder and import its inbox, once for this file."""
    home = tmp_path_factory.mktemp("demo")
    demo.create(home)

    result = bp(home, "import")
    assert result.returncode == 0, result.stderr
    return home


#------------------------------------------------------------------------------
# Demo data
#------------------------------------------------------------------------------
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
    assert archived.exists()  # Files already in the archive keep their name


def test_import_file_is_archived(tmp_path: Path) -> None:
    export = tmp_path / "wrist-monitor.csv"
    export.write_text("date,time,sys,dia\n2026-12-14,07:30,132,84\n")

    result = bp(tmp_path, "import", "--source", "wrist", str(export))

    assert result.returncode == 0, result.stderr
    assert not export.exists()
    archived = tmp_path / "data" / "imported" / "2026-12-14_to_2026-12-14_wrist.csv"
    assert archived.exists()


def test_rebuild_keeps_source_label(tmp_path: Path) -> None:
    export = tmp_path / "wrist-monitor.csv"
    export.write_text("date,time,sys,dia\n2026-12-14,07:30,132,84\n")
    bp(tmp_path, "import", "--source", "wrist", str(export))
    (tmp_path / "data" / "bp.csv").unlink()

    # Rebuild without --source: the label comes from the archived file name
    imported = sorted((tmp_path / "data" / "imported").iterdir())
    result = bp(tmp_path, "import", *map(str, imported))

    assert result.returncode == 0, result.stderr
    master = data.read_master(tmp_path / "data" / "bp.csv")
    assert master["source"].tolist() == ["wrist"]


def test_import_missing_file(tmp_path: Path) -> None:
    result = bp(tmp_path, "import", str(tmp_path / "missing.csv"))

    assert result.returncode == 2
    assert "file not found" in result.stderr


def test_inbox_warning(tmp_path: Path) -> None:
    demo.create(tmp_path)
    inbox = (tmp_path / "data" / "inbox").resolve()

    result = bp(tmp_path, "stats")

    assert result.returncode == 0, result.stderr
    assert result.stderr == (
        f"WARNING: {len(demo.EXPORTS)} un-imported files in {inbox}\n"
        "         Run `bp import` to merge the inbox.\n"
    )


#------------------------------------------------------------------------------
# bp add
#------------------------------------------------------------------------------
def test_add_reading(tmp_path: Path) -> None:
    result = bp(tmp_path, "add", "132/84", "72", "-d", "2026-12-15", "-t", "7:30")
    assert result.returncode == 0, result.stderr

    row = data.read_master(tmp_path / "data" / "bp.csv").iloc[0]
    assert (row["date"], row["time"]) == ("2026-12-15", "07:30")
    assert (row["sys"], row["dia"], row["pulse"]) == (132, 84, 72)
    assert row["source"] == "manual"


def test_add_twice_adds_nothing(tmp_path: Path) -> None:
    args = ["add", "132/84", "-d", "2026-12-15", "-t", "07:30"]
    bp(tmp_path, *args)
    result = bp(tmp_path, *args)

    assert result.returncode == 0
    assert "already in bp.csv" in result.stderr
    assert len(data.read_master(tmp_path / "data" / "bp.csv")) == 1


def test_add_logs_manual_journal(tmp_path: Path) -> None:
    bp(tmp_path, "add", "132/84", "-d", "2026-12-15", "-t", "07:30")
    (tmp_path / "data" / "bp.csv").unlink()

    # Rebuild bp.csv from the imported files alone
    journal = tmp_path / "data" / "imported" / "manual.csv"
    result = bp(tmp_path, "import", str(journal))

    assert result.returncode == 0, result.stderr
    master = data.read_master(tmp_path / "data" / "bp.csv")
    assert master[["sys", "dia", "source"]].values.tolist() == [[132, 84, "manual"]]


def test_add_backs_up_master(tmp_path: Path) -> None:
    bp(tmp_path, "add", "132/84", "-d", "2026-12-14")
    bp(tmp_path, "add", "128/80", "-d", "2026-12-15")

    backup = tmp_path / "data" / "backups" / f"bp.bak-{date.today().isoformat()}.csv"
    assert len(data.read_master(backup)) == 1  # bp.csv before the second add


def test_import_output(tmp_path: Path) -> None:
    demo.create(tmp_path)
    result = bp(tmp_path, "import")

    assert result.returncode == 0, result.stderr
    assert "Importing: Your Requested OMRON Report" in result.stdout
    assert "WARNING: 1 implausible reading skipped" in result.stdout
    assert "SYS < 60 (60–300)" in result.stdout
    assert f"Archived to {(tmp_path / 'data' / 'imported').resolve()}" in result.stdout
    assert "to master table:" in result.stdout
    assert str((tmp_path / "data" / "bp.csv").resolve()) in result.stdout


def test_import_invalid_file_leaves_master_untouched(tmp_path: Path) -> None:
    broken = tmp_path / "broken-export.csv"
    broken.write_text("date,sys\n2026-12-14,132\n")

    result = bp(tmp_path, "import", str(broken))

    assert result.returncode == 0, result.stderr
    assert "Importing: broken-export.csv" in result.stdout
    assert "WARNING: Skipped" in result.stdout
    assert f"Left in {broken.resolve()}" in result.stdout
    assert not (tmp_path / "data" / "bp.csv").exists()


def test_import_replaces_manual_copy(tmp_path: Path) -> None:
    bp(tmp_path, "add", "132/84", "72", "-d", "2026-12-15", "-t", "07:32")

    export = tmp_path / "export.csv"
    export.write_text("Date,Time,SYS,DIA,Pulse\n2026-12-15,07:30,132,84,72\n")
    result = bp(tmp_path, "import", str(export))

    assert result.returncode == 0, result.stderr
    assert "1 manual reading replaced" in result.stdout
    master = data.read_master(tmp_path / "data" / "bp.csv")
    assert master["time"].tolist() == ["07:30"]

    # The journal keeps it, but a manual add of it is now refused
    assert (tmp_path / "data" / "imported" / "manual.csv").exists()
    result = bp(tmp_path, "add", "132/84", "72", "-d", "2026-12-15", "-t", "07:40")
    assert "already in bp.csv" in result.stderr


@pytest.mark.parametrize(
    "args",
    [["84/132"], ["132-84"], ["132/84", "-t", "25:00"], ["132/84", "-d", "2999-01-01"]],
    ids=["implausible", "format", "time", "future"],
)
def test_add_rejects(tmp_path: Path, args: list[str]) -> None:
    result = bp(tmp_path, "add", *args)

    assert result.returncode != 0
    assert not (tmp_path / "data" / "bp.csv").exists()


#------------------------------------------------------------------------------
# bp demo and bp --demo
#------------------------------------------------------------------------------
# BP_HOME is unset in both: demo commands must work without it
def test_demo_command_rebuilds(tmp_path: Path) -> None:
    old_report = tmp_path / "bp-report" / "demo" / "reports" / "old.pdf"

    for _ in range(2):
        result = bp("", "demo", XDG_CACHE_HOME=str(tmp_path))

        assert result.returncode == 0, result.stderr
        assert "Demo data written" in result.stderr
        assert not old_report.exists()

        old_report.parent.mkdir(exist_ok=True)
        old_report.write_text("old report")


def test_demo_flag_after_command(tmp_path: Path) -> None:
    result = bp("", "stats", "--demo", XDG_CACHE_HOME=str(tmp_path))

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "bp-report" / "demo" / "data" / "bp.csv").is_file()


def test_demo_flag(tmp_path: Path) -> None:
    first = bp("", "--demo", "stats", XDG_CACHE_HOME=str(tmp_path))
    again = bp("", "--demo", "stats", XDG_CACHE_HOME=str(tmp_path))

    assert first.returncode == 0, first.stderr
    assert "Demo data written" in first.stderr
    assert again.returncode == 0, again.stderr
    assert "Demo data written" not in again.stderr  # Built once, so not rebuilt
    assert (tmp_path / "bp-report" / "demo" / "data" / "bp.csv").is_file()


#------------------------------------------------------------------------------
# bp stats and bp report
#------------------------------------------------------------------------------
PREV_YEAR = date.today().year - 1


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["-D", "-n", "14"],
        ["-D", "--count", "14"],
        ["-M", "-n", "12"],
        ["-M", "--from", str(PREV_YEAR), "-n", "6"],
        ["-M", "--to", str(PREV_YEAR), "-n", "6"],
        ["-Q"],
        ["-Y"],
        ["--from", f"{PREV_YEAR}-06-01", "--to", f"{PREV_YEAR}-08-31"],
    ],
    ids=lambda args: " ".join(args) or "dashboard",
)
def test_stats(home: Path, args: list[str]) -> None:
    result = bp(home, "stats", *args)

    assert result.returncode == 0, result.stderr
    assert not result.stderr  # Inbox imported, so no warning
    assert result.stdout.strip()


@pytest.mark.parametrize(
    ("view", "fmt"),
    [("-D", "csv"), ("-M", "xlsx"), ("-Y", "csv")],
)
def test_stats_export(home: Path, view: str, fmt: str) -> None:
    result = bp(home, "stats", view, f"--{fmt}")
    assert result.returncode == 0, result.stderr

    path = Path(result.stdout.strip())
    assert path.parent == (home / "reports").resolve()
    table = pd.read_csv(path) if fmt == "csv" else pd.read_excel(path)
    assert table.columns[0] == ("date" if view == "-D" else "period")
    assert not table.empty


def test_stats_export_needs_view(home: Path) -> None:
    result = bp(home, "stats", "--csv")

    assert result.returncode == 1
    assert "needs a period or a view" in result.stderr


@pytest.mark.parametrize(
    ("args", "expected_name"),
    [
        (["report"], None),
        (["report", "-n", "3"], None),
        (
            ["report", "--from", str(PREV_YEAR)],
            f"BP_report_{PREV_YEAR}-01_to_{PREV_YEAR}-12.pdf",
        ),
        (
            ["report", "--from", f"{PREV_YEAR}-03", "-n", "3"],
            f"BP_report_{PREV_YEAR}-03_to_{PREV_YEAR}-05.pdf",
        ),
        (
            ["report", "--to", str(PREV_YEAR), "-n", "6"],
            f"BP_report_{PREV_YEAR}-07_to_{PREV_YEAR}-12.pdf",
        ),
        (["report", "-Y"], None),
        (
            ["report", "-Y", "--from",
             str(PREV_YEAR - 1), "-n", "2"],
            f"BP_report_yearly_{PREV_YEAR - 1}_to_{PREV_YEAR}.pdf",
        ),
        (["report", "-Y", "-n", "3"], None),
    ],
    ids=lambda item: " ".join(item) if isinstance(item, list) else (item or "auto"),
)
def test_pdf_commands(home: Path, args: list[str], expected_name: str | None) -> None:
    result = bp(home, *args)

    assert result.returncode == 0, result.stderr
    pdf = Path(result.stdout.strip())
    assert pdf.parent == (home / "reports").resolve()
    if expected_name is not None:
        assert pdf.name == expected_name
    elif "-Y" in args:
        assert pdf.name.startswith("BP_report_yearly_")
    else:
        assert pdf.name.startswith("BP_report_") and "yearly" not in pdf.name
    assert pdf.read_bytes().startswith(b"%PDF")


def test_report_filename_uses_requested_period(tmp_path: Path) -> None:
    bp(tmp_path, "add", "130/82", "-d", "2025-02-15", "-t", "08:00")
    bp(tmp_path, "add", "128/80", "-d", "2025-11-10", "-t", "08:00")
    bp(tmp_path, "add", "129/81", "-d", "2026-01-10", "-t", "08:00")

    result = bp(tmp_path, "report", "--from", "2025")

    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()).name == "BP_report_2025-01_to_2025-12.pdf"


@pytest.mark.parametrize(
    ("args", "expected_error"),
    [
        (["stats", "--from", f"{PREV_YEAR}-06-10", "--to", f"{PREV_YEAR}-06-01"
          ], "is after the end of the period"),
        (["report", "--from", f"{PREV_YEAR}-06", "--to", f"{PREV_YEAR}-03"
          ], "is after the end of the period"),
        (["report", "--from", f"{PREV_YEAR}-06-01"], "not a month or year"),
        (["report", "-Y", "--from", f"{PREV_YEAR}-03"], "four-digit years"),
        (["report", "--from",
          str(PREV_YEAR - 1), "--to",
          str(PREV_YEAR), "-n", "6"], "cannot all be combined"),
        (["stats", "--from",
          str(PREV_YEAR - 1), "--to",
          str(PREV_YEAR), "-n", "6"], "cannot all be combined"),
    ],
    ids=lambda item: " ".join(item) if isinstance(item, list) else "err",
)
def test_invalid_periods(home: Path, args: list[str], expected_error: str) -> None:
    result = bp(home, *args)

    assert result.returncode != 0
    assert expected_error in result.stderr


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


@pytest.mark.parametrize("command", ["import", "stats", "report"])
def test_commands_without_data_dir(command: str) -> None:
    result = bp("", command)

    # Join lines: the console wraps the message at 80 characters
    stderr = " ".join(result.stderr.split())
    expected = f"ERROR: BP_HOME not set: export it or add it to {user_env_file()}"

    assert result.returncode == 1
    assert stderr == expected


def test_no_command_shows_help() -> None:
    result = bp("")

    assert result.returncode == 2
    assert "commands:" in result.stdout


def test_missing_data_dir(tmp_path: Path) -> None:
    result = bp(tmp_path / "missing", "stats")

    assert result.returncode == 1
    assert result.stderr.startswith("ERROR: Data folder not found")
