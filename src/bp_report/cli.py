"""
bp - Blood pressure report generator.

Merge readings from CSV or XLSX files, show statistics in the terminal
and create PDF reports.

Usage:
    bp [-h] [-V] [--demo] COMMAND ...
    bp import [--source NAME] [FILE ...]
    bp add SYS/DIA [PULSE] [-d DATE] [-t HH:MM]
    bp stats [--from DATE | --last N] [--to DATE] [-D | -M | -Q | -Y] [--csv | --xlsx]
    bp report [--from DATE | --last N] [--to DATE]
    bp trend [--from YEAR] [--to YEAR]
    bp demo

Options:
    -h, --help     Show help
    -V, --version  Show the version
    --demo         Use the demo data folder instead of BP_HOME

Commands:
    import  Merge CSV or XLSX files, e.g. Omron exports, into `bp.csv`
    add     Add one reading by hand
    stats   Show statistics in terminal, or export them to CSV or XLSX
    report  Create a PDF report for a period (default: last 90 days)
    trend   Create a PDF report of the long-term trend
    demo    Reset the demo data folder with fresh synthetic readings

Examples:
    bp import
    bp stats -M --last 12
    bp report -n 30
    bp trend --from 2023
    bp stats --demo

Run `bp COMMAND -h` for help on a command.
Data is read from and saved to the folder set by `BP_HOME` (see `.env.example`).
The file formats are specified in `docs/data-format.md`.
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

from bp_report import console, data, demo, export, report, stats, trend
from bp_report import messages as msg
from bp_report.cli_args import REPORT_DAYS, build_parser
from bp_report.datadir import DataDir, DataDirError


#------------------------------------------------------------------------------
# HELPERS
#------------------------------------------------------------------------------
def open_data_dir(must_exist: bool = True) -> DataDir:
    """Return the data folder from BP_HOME, or exit with an error."""
    try:
        return DataDir.from_env(must_exist)
    except DataDirError as err:
        msg.die(str(err))


#------------------------------------------------------------------------------
# - The demo folder is in the user cache, so it never needs BP_HOME or .env,
#   and demo commands never touch real data.
# - The folder belongs to bp, so a rebuild deletes it whole.
# - A folder without bp.csv counts as missing, so a broken build is redone.
# - Notes go to stderr, so stdout stays clean for the report paths.
#------------------------------------------------------------------------------
def open_demo_dir(rebuild: bool = False) -> DataDir:
    """Return the demo folder, built if missing or if asked to rebuild."""
    folder = DataDir.demo()
    if folder.master.is_file() and not rebuild:
        return folder

    shutil.rmtree(folder.root, ignore_errors=True)
    demo.create(folder.root)
    msg.success(f"Demo data written to {folder.root}")
    return folder


#------------------------------------------------------------------------------
# CMD IMPORT
#------------------------------------------------------------------------------
# - All files are loaded and merged before anything is written or moved, so a
#   crash aborts the run without changing bp.csv or the inbox.
# - Files that don't match the import format are skipped with a warning and
#   stay where they are.
# - Implausible readings are listed on stderr; the rest of the file is merged.
# - Manual readings that an imported reading covers are dropped and listed.
# - bp.csv is backed up once a day before it changes.
# - Imported files are moved to the archive, except those already in it, so a
#   rebuild from the archive keeps its file names.
#------------------------------------------------------------------------------
def cmd_import(folder: DataDir, files: list[Path], source: str | None) -> None:
    """Merge the given import files (or the inbox) into bp.csv."""
    if not files:
        folder.inbox.mkdir(parents=True, exist_ok=True)
        files = folder.inbox_files()

        if not files:
            print(f"Nothing to import in {folder.inbox}")
            return

    # 1. Load and merge every file in memory, each file once
    files = list({p.resolve(): p for p in files}.values())
    master = data.read_master(folder.master)
    loaded = []
    for path in files:
        archived = path.resolve().is_relative_to(folder.imported.resolve())
        file_source = source or (data.archive_label(path) if archived else None)

        try:
            readings, rejected = data.load_export(path, file_source)
        except ValueError as err:
            msg.warning(f"Skipped {path.name}: {err}")
            continue

        master, added = data.merge(master, readings)
        loaded.append((path, readings, archived))
        print(f"{path.name}: {len(readings)} readings, {added} new")

        if not rejected.empty:
            msg.warning(f"{len(rejected)} implausible readings skipped:")
            cols = ["date", "time", "sys", "dia", "pulse"]
            print(rejected[cols].to_string(index=False), file=sys.stderr)

    # 2. Drop manual copies of imported readings, back up, then save
    master, dropped = data.drop_manual_duplicates(master)
    if not dropped.empty:
        msg.warning(f"{len(dropped)} manual readings replaced by imported ones:")
        cols = ["date", "time", "sys", "dia", "pulse"]
        print(dropped[cols].to_string(index=False), file=sys.stderr)

    data.backup_master(folder.master, folder.backups)
    data.write_master(master, folder.master)
    print(f"bp.csv: {len(master)} readings")

    # 3. Move the files to the archive, unless they are already in it
    for path, readings, archived in loaded:
        if not archived:
            target = data.archive(path, readings, folder.imported)
            print(f"  -> {target.relative_to(folder.root)}")


#------------------------------------------------------------------------------
# CMD ADD
#------------------------------------------------------------------------------
# - The reading goes through normalize() and merge() like an import, so the
#   plausibility check and the duplicate rules are the same.
# - Without a date, the reading is dated now; a date alone leaves the time
#   unknown rather than inventing one.
# - The reading is also logged in manual.csv among the imported files, so a
#   rebuild of bp.csv from them keeps it.
#------------------------------------------------------------------------------
def cmd_add(
    folder: DataDir,
    reading: tuple[int, int],
    pulse: int | None,
    day: str | None,
    clock: str | None,
) -> None:
    """Add one reading to bp.csv, dated now unless a date or time is given."""
    now = datetime.now()
    if day is None:
        day = now.date().isoformat()
        clock = clock or now.strftime("%H:%M")

    sys_, dia = reading
    when = f"{day} {clock}" if clock else day
    label = f"{sys_}/{dia} on {when}"
    if (day, clock or "00:00") > (now.date().isoformat(), now.strftime("%H:%M")):
        msg.die(f"{when} is in the future.")

    # 1. Check the reading like an import row
    raw = pd.DataFrame([{
        "date": day,
        "time": clock,
        "sys": sys_,
        "dia": dia,
        "pulse": pulse
    }])
    readings, rejected = data.normalize(raw, "manual")
    if not rejected.empty:
        msg.die(f"Implausible reading {label}.")

    # 2. Merge it, unless bp.csv already has it or an imported copy of it
    master, added = data.merge(data.read_master(folder.master), readings)
    master, dropped = data.drop_manual_duplicates(master)
    if not added or not dropped.empty:
        msg.warning(f"{label} is already in bp.csv")
        return

    # 3. Log it in manual.csv, back up bp.csv, then save
    journal, _ = data.merge(data.read_master(folder.manual), readings)
    data.write_master(journal, folder.manual)

    data.backup_master(folder.master, folder.backups)
    data.write_master(master, folder.master)
    pulse_text = f" (pulse {pulse})" if pulse else ""
    msg.success(f"Added {sys_}/{dia}{pulse_text} on {when}")
    print(f"bp.csv: {len(master)} readings")


#------------------------------------------------------------------------------
# CMD STATS
#------------------------------------------------------------------------------
# - With --last, the start is counted back in calendar units of the view, so
#   days without readings give fewer rows, and the current period may be
#   partial.
# - An export writes the table of the view only; the dashboard mixes several
#   tables, so it can't be exported.
#------------------------------------------------------------------------------
def cmd_stats(
    folder: DataDir,
    start: str | None,
    end: str | None,
    freq: str | None,
    last_n: int | None,
    fmt: str | None,
) -> None:
    """Print the dashboard or the averages of a period, or export the table."""
    master = load_readings(folder)
    if not (start or end or freq or last_n):
        if fmt:
            msg.die(f"`--{fmt}` needs a period or a view, e.g. `bp stats -M --{fmt}`.")

        console.OUT.print(console.dashboard(master, folder.master))
        return

    if last_n:
        end = end or str(master["date"].max())
        start = last_start(end, freq or "D", last_n)

    check_period(start, end)
    daily = stats.daily_means(master, start, end)
    if daily.empty:
        msg.die("No readings in this period.")

    if fmt:
        print(export.build(daily, freq or "D", fmt, folder))
    elif freq in console.PERIOD_TITLES:
        console.OUT.print(console.period_view(daily, freq))
    else:
        console.OUT.print(console.daily_view(daily))


def check_period(start: str | None, end: str | None) -> None:
    """Exit with an error if the period starts after it ends."""
    if start and end and start > end:
        msg.die(f"`--from {start}` is after the end of the period, {end}.")


def load_readings(folder: DataDir) -> pd.DataFrame:
    """Read bp.csv, or exit with a hint if there is nothing to summarize."""
    master = data.read_master(folder.master)
    if master.empty:
        msg.die(f"No readings in {folder.master}; run `bp import` first.")

    return master


def last_start(end: str, freq: str, count: int) -> str:
    """Return the first day of the last count periods (D, M, Q or Y) up to end."""
    first = pd.Period(end, freq) - (count - 1)
    return first.start_time.date().isoformat()


#------------------------------------------------------------------------------
# CMD REPORT
#------------------------------------------------------------------------------
def cmd_report(
    folder: DataDir, start: str | None, end: str | None, last_n: int | None
) -> None:
    """Write the PDF report and print its path."""
    master = load_readings(folder)
    end = end or str(master["date"].max())
    start = start or last_start(end, "D", last_n or REPORT_DAYS)
    check_period(start, end)

    try:
        print(report.build(master, start, end, folder))
    except ValueError as err:
        msg.die(str(err))


#------------------------------------------------------------------------------
# CMD TREND
#------------------------------------------------------------------------------
def cmd_trend(folder: DataDir, first: int | None, last: int | None) -> None:
    """Write the long-term trend report and print its path."""
    try:
        print(trend.build(load_readings(folder), first, last, folder))
    except ValueError as err:
        msg.die(str(err))


def warn_inbox(folder: DataDir, import_cmd: str) -> None:
    """Warn if import files are still waiting in the inbox."""
    waiting = folder.inbox_files()
    if not waiting:
        return

    noun = "file" if len(waiting) == 1 else "files"
    msg.warning(
        f"{len(waiting)} un-imported {noun} in {folder.inbox.resolve()}",
        hint=f"Run `{import_cmd}` to merge the inbox.",
    )

    # Keep the warning apart from the command's own output
    print(file=sys.stderr)


#------------------------------------------------------------------------------
# ENTRY POINT
#------------------------------------------------------------------------------
# - Help, version and argument errors exit inside parse_args(), before the
#   data folder is looked up, so they work without BP_HOME.
# - The --demo option works before or after the command.
# - The data folder is found once here and handed to the command, so no
#   module keeps it as global state.
#------------------------------------------------------------------------------
def main() -> None:
    """Parse the command line and run the chosen command."""
    parser = build_parser()
    args = parser.parse_args()

    # Without a command, show the full help rather than a bare usage error
    if args.command is None:
        parser.print_help()
        sys.exit(2)

    # Demo data never needs BP_HOME; `bp demo` rebuilds it at once
    use_demo = args.demo or args.command == "demo"
    if use_demo:
        folder = open_demo_dir(rebuild=args.command == "demo")
    else:
        folder = open_data_dir()

    # Warn first, so long output can't hide it; import empties the inbox itself
    if args.command != "import":
        warn_inbox(folder, "bp --demo import" if use_demo else "bp import")

    # No case for demo: open_demo_dir() has already rebuilt the folder
    match args.command:
        case "import":
            cmd_import(folder, args.files, args.source)
        case "add":
            cmd_add(folder, args.reading, args.pulse, args.day, args.clock)
        case "stats":
            cmd_stats(folder, args.start, args.end, args.freq, args.last_n, args.fmt)
        case "report":
            cmd_report(folder, args.start, args.end, args.last_n)
        case "trend":
            cmd_trend(folder, args.first, args.last)


if __name__ == "__main__":
    main()
