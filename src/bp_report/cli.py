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
    -h, --help     Show this help
    -V, --version  Show the version
    --demo         Use the demo data folder instead of `BP_HOME`

Commands:
    import  Merge CSV or XLSX files, e.g. OMRON exports, into `bp.csv`
    add     Add one reading by hand
    stats   Show statistics in the terminal, or export to CSV or XLSX
    report  Create a PDF report for a period (default: last 90 days)
    trend   Create a PDF report of the long-term trend
    demo    Reset the demo data folder with fresh synthetic readings

Examples:
    bp import                     # Import all files from data/inbox/
    bp add 132/84 72              # Add one reading with pulse, dated now
    bp stats                      # Print the terminal dashboard
    bp stats -M --last 12 --xlsx  # Export last 12 months to XLSX
    bp report --last 90           # Write a 90-day PDF visit report
    bp trend --from 2023          # Write a long-term trend PDF from 2023

Run `bp COMMAND -h` for help on a command.
Data is read from and saved to `BP_HOME` (environment variable or `.env`).
The file formats are specified in `docs/data-format.md`.
"""

import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from rich.text import Text

from bp_report import console, data, demo, export, report, stats, trend
from bp_report import messages as msg
from bp_report.cli_args import REPORT_DAYS, build_parser
from bp_report.datadir import DataDir, DataDirError


@dataclass
class ImportEntry:
    """Result of loading and archiving one import file."""
    path: Path
    archived: bool
    readings: pd.DataFrame | None = None
    rejected: pd.DataFrame | None = None
    added: int = 0
    error: str | None = None
    target: Path | None = None


#------------------------------------------------------------------------------
# HELPERS
#------------------------------------------------------------------------------
def plural(count: int, noun: str) -> str:
    """Format a count with its singular or plural noun."""
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def warn_inbox(folder: DataDir, import_cmd: str) -> None:
    """Warn if import files are still waiting in the inbox."""
    waiting = folder.inbox_files()
    if not waiting:
        return

    count = plural(len(waiting), "un-imported file")
    msg.warning(
        Text.assemble(f"{count} in ", msg.file_link(folder.inbox)),
        hint=f"Run `{import_cmd}` to merge the inbox.",
    )


#------------------------------------------------------------------------------
# CMD IMPORT
#------------------------------------------------------------------------------
# - Atomicity: load and merge all files in memory before writing or moving.
# - Errors: skip invalid files in place; leave bp.csv untouched if none load.
# - Archive: keep files already in data/imported/ as is (for rebuilds).
# - Output: print after archiving so each file shows its final archive path.
#------------------------------------------------------------------------------
def cmd_import(folder: DataDir, files: list[Path], source: str | None) -> None:
    """
    Merge import files into bp.csv, archive them, and print a summary.

    Args:
        folder: Data folder containing bp.csv, inbox, archive, and backups.
        files:  Files to import; an empty list imports all files in inbox.
        source: Fallback source label for rows without one, or None for auto.
    """
    if not files:
        folder.inbox.mkdir(parents=True, exist_ok=True)
        files = folder.inbox_files()

        if not files:
            console.OUT.print(
                Text.assemble("Nothing to import in ", msg.file_link(folder.inbox)),
                soft_wrap=True,
            )
            return

    # 1. Load and merge every file in memory, each file once
    files = list({p.resolve(): p for p in files}.values())
    master = data.read_master(folder.master)
    entries: list[ImportEntry] = []
    loaded: list[ImportEntry] = []
    total_added = 0

    for path in files:
        archived = path.resolve().is_relative_to(folder.imported.resolve())
        file_source = source or (data.archive_label(path) if archived else None)
        entry = ImportEntry(path=path, archived=archived)
        entries.append(entry)

        try:
            readings, rejected = data.load_export(path, file_source)
        except ValueError as err:
            entry.error = str(err)
            continue

        master, added = data.merge(master, readings)
        entry.readings = readings
        entry.rejected = rejected
        entry.added = added
        total_added += added
        loaded.append(entry)

    # 2. Drop manual copies of imported readings, back up, then save
    dropped = pd.DataFrame()
    if loaded:
        master, dropped = data.drop_manual_duplicates(master)
        data.backup_master(folder.master, folder.backups)
        data.write_master(master, folder.master)

        # 3. Move the files to the archive, unless they are already in it
        for entry in loaded:
            if entry.archived or entry.readings is None:
                entry.target = entry.path
            else:
                entry.target = data.archive(entry.path, entry.readings, folder.imported)

    # 4. Print per-file results and the master table summary
    for i, entry in enumerate(entries):
        if i:
            console.OUT.print()

        console.OUT.print(f"Importing: {entry.path.name}")
        if entry.error is not None or entry.readings is None or entry.target is None:
            console.OUT.print(
                Text(f"  WARNING: Skipped ({entry.error})", style="yellow"),
                soft_wrap=True,
            )
            console.OUT.print(
                Text.assemble("  Left in ", msg.file_link(entry.path)), soft_wrap=True
            )
            continue

        console.OUT.print(
            f"  {plural(len(entry.readings), 'reading')}, {entry.added} new"
        )
        if entry.rejected is not None and not entry.rejected.empty:
            label = plural(len(entry.rejected), "implausible reading")
            console.OUT.print(Text(f"  WARNING: {label} skipped", style="yellow"))
            print_reading_rows(entry.rejected, indent="    ", with_reason=True)

        verb = "Kept in" if entry.archived else "Archived to"
        console.OUT.print(
            Text.assemble(f"  {verb} ", msg.file_link(entry.target)), soft_wrap=True
        )

    if loaded:
        if not dropped.empty:
            console.OUT.print()
            label = plural(len(dropped), "manual reading")
            console.OUT.print(
                Text(f"WARNING: {label} replaced by import", style="yellow")
            )
            print_reading_rows(dropped, indent="  ")

        console.OUT.print()
        if total_added:
            count = plural(total_added, "new reading")
            headline = f"Added {count} ({len(master)} total) to master table:"
        else:
            headline = f"No new readings added ({len(master)} total) in master table:"

        console.OUT.print(Text(headline, style="green"))
        console.OUT.print(
            Text.assemble("  ", msg.file_link(folder.master), style="green"),
            soft_wrap=True,
        )


def print_reading_rows(
    rows: pd.DataFrame, indent: str, with_reason: bool = False
) -> None:
    """
    Print skipped or replaced readings in aligned yellow columns.

    Args:
        rows:        Table of readings in the master schema.
        indent:      Leading spaces printed before each line.
        with_reason: Append an implausibility reason column per row.
    """

    def cell(value: Any) -> str:
        return "" if pd.isna(value) else str(value)

    headers = ["Date", "Time", "SYS", "DIA", "Pulse"]
    if with_reason:
        headers.append("Reason")

    records: list[list[str]] = []
    for _, row in rows.iterrows():
        values = [cell(row[col]) for col in ("date", "time", "sys", "dia", "pulse")]
        if with_reason:
            values.append(data.implausible_reason(row))
        records.append(values)

    widths = [max(len(h), *(len(r[i]) for r in records)) for i, h in enumerate(headers)]
    right = {2, 3, 4}

    def format_row(values: list[str]) -> str:
        parts = [
            v.rjust(w) if i in right else v.ljust(w)
            for i, (v, w) in enumerate(zip(values, widths, strict=True))
        ]
        return "  ".join(parts).rstrip()

    for line in [format_row(headers), *(format_row(r) for r in records)]:
        console.OUT.print(Text(f"{indent}{line}", style="yellow"), soft_wrap=True)


#------------------------------------------------------------------------------
# CMD ADD
#------------------------------------------------------------------------------
# - Validation: reuse normalize() and merge() for identical checks and dedup.
# - Journal: also append to data/imported/manual.csv so rebuilds keep it.
#------------------------------------------------------------------------------
def cmd_add(
    folder: DataDir,
    reading: tuple[int, int],
    pulse: int | None,
    day: str | None,
    clock: str | None,
) -> None:
    """
    Add one manual reading to bp.csv and log it in manual.csv.

    Args:
        folder:  Data folder containing bp.csv, manual.csv, and backups.
        reading: (sys, dia) pressure pair in mmHg.
        pulse:   Optional pulse in bpm.
        day:     ISO date; defaults to today (and time to now if clock is None).
        clock:   24-hour HH:MM time; omitted with a date leaves time unknown.
    """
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
# - Rolling window: --last counts back in calendar units of the view, so
#   missing days shrink the row count and the latest period may be partial.
#------------------------------------------------------------------------------
def cmd_stats(
    folder: DataDir,
    start: str | None,
    end: str | None,
    freq: str | None,
    last_n: int | None,
    fmt: str | None,
) -> None:
    """
    Print the dashboard or a period table, or export the view to CSV/XLSX.

    Args:
        folder: Data folder containing bp.csv and reports/.
        start:  First ISO date (inclusive), or None for the first reading.
        end:    Last ISO date (inclusive), or None for the last reading.
        freq:   View alias ("D", "M", "Q", "Y"), or None for dashboard/daily.
        last_n: Number of trailing units (matching freq, default days).
        fmt:    Export format ("csv" or "xlsx"), or None for terminal output.
    """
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
        path = export.build(daily, freq or "D", fmt, folder)
        console.OUT.print(msg.file_link(path), soft_wrap=True)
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
        msg.die(
            Text.assemble(
                "No readings in ",
                msg.file_link(folder.master),
                "; run `bp import` first.",
            )
        )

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
        console.OUT.print(
            msg.file_link(report.build(master, start, end, folder)), soft_wrap=True
        )
    except ValueError as err:
        msg.die(str(err))


#------------------------------------------------------------------------------
# CMD TREND
#------------------------------------------------------------------------------
def cmd_trend(folder: DataDir, first: int | None, last: int | None) -> None:
    """Write the long-term trend report and print its path."""
    try:
        console.OUT.print(
            msg.file_link(trend.build(load_readings(folder), first, last, folder)),
            soft_wrap=True,
        )
    except ValueError as err:
        msg.die(str(err))


#------------------------------------------------------------------------------
# OPEN DATA DIR (BP_HOME)
#------------------------------------------------------------------------------
def open_data_dir(must_exist: bool = True) -> DataDir:
    """Return the data folder from BP_HOME, or exit with an error."""
    try:
        return DataDir.from_env(must_exist)
    except DataDirError as err:
        msg.die(str(err))


#------------------------------------------------------------------------------
# - Missing bp.csv triggers a rebuild to recover from incomplete builds.
# - Rebuild wipes the whole demo folder (owned by bp in the user cache).
#------------------------------------------------------------------------------
def open_demo_dir(rebuild: bool = False) -> DataDir:
    """
    Return the demo data folder, building it if missing or requested.

    Args:
        rebuild: Delete and recreate the folder even if it already exists.
    Returns:
        The demo data folder.
    """
    folder = DataDir.demo()
    if folder.master.is_file() and not rebuild:
        return folder

    shutil.rmtree(folder.root, ignore_errors=True)
    demo.create(folder.root)
    msg.success(Text.assemble("Demo data written to ", msg.file_link(folder.root)))
    return folder


#------------------------------------------------------------------------------
# ENTRY POINT
#------------------------------------------------------------------------------
# - Startup: parse_args() handles -h/-V/errors before resolving BP_HOME.
# - State: resolve DataDir once here and pass it down (no global state).
#------------------------------------------------------------------------------
def main() -> None:
    """Parse the command line and dispatch to the chosen command."""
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
