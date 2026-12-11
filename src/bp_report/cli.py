"""
bp - Import blood pressure exports and summarize them.

Usage:
    bp import [FILE ...] [--source NAME]
    bp stats [--from DATE] [--to DATE]
    bp report [--from DATE] [--to DATE]
    bp trend [--from YEAR] [--to YEAR]
    bp --version

Args:
    import:   Merge import files into bp.csv. Without FILE, imports every
              CSV/XLSX in data/inbox/ and moves it to data/imported/ under a
              date-sortable name. Given FILEs are imported but left in place.
    stats:    Print daily averages and the average of daily averages.
    report:   Write the PDF report to
              reports/BP_report_<first day>_to_<last day>.pdf.
    trend:    Write the long-term trend report (one page, all years by
              default) to reports/BP_trend_<first year>_to_<last year>.pdf.
    --source: Source label for readings without their own "source" column;
              default: omron.
    --from:   First date of the period (YYYY-MM-DD); default: first reading
              (stats) or 90 days before --to (report).
    --to:     Last date of the period (YYYY-MM-DD); default: last reading.

Examples:
    bp import
    bp import --source wrist wrist-monitor.csv
    bp stats --from 2026-06-01 --to 2026-12-06
    bp report --from 2026-06-01
    bp trend --from 2023

All paths are relative to the data folder set by BP_HOME in the .env file
in the repo root (see .env.example); a BP_HOME environment variable wins.
The file formats are specified in docs/data-format.md.
"""

import argparse
import sys
from datetime import date, timedelta
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from bp_report import data, report, stats, trend


def require_home() -> None:
    """Exit with a hint if the data folder from BP_HOME doesn't exist."""
    if not data.HOME.is_dir():
        sys.exit(
            f"Data folder not found: {data.HOME}\n"
            f"Create it, or check BP_HOME in {data.ENV_FILE}"
        )


#------------------------------------------------------------------------------
# - All files are loaded and merged before anything is written or moved, so a
#   crash aborts the run without changing bp.csv or the inbox.
# - Files that don't match the import format are skipped with a warning and
#   stay in the inbox.
# - Implausible readings are listed on stderr; the rest of the file is merged.
#------------------------------------------------------------------------------
def cmd_import(files: list[Path], source: str) -> None:
    """Merge the given import files (or the inbox) into bp.csv."""
    require_home()

    from_inbox = not files
    if from_inbox:
        data.INBOX.mkdir(parents=True, exist_ok=True)
        files = sorted(
            p for p in data.INBOX.iterdir() if p.suffix.lower() in {".csv", ".xlsx"}
        )

        if not files:
            print(f"Nothing to import in {data.INBOX}")
            return

    # 1. Load and merge every file in memory
    master = data.read_master()
    loaded = []
    for path in files:
        try:
            readings, rejected = data.load_export(path, source)
        except ValueError as err:
            print(f"SKIPPED {path.name}: {err}", file=sys.stderr)
            continue

        master, added = data.merge(master, readings)
        loaded.append((path, readings))
        print(f"{path.name}: {len(readings)} readings, {added} new")

        if not rejected.empty:
            print(f"  {len(rejected)} implausible readings skipped:", file=sys.stderr)
            cols = ["date", "time", "sys", "dia", "pulse"]
            print(rejected[cols].to_string(index=False), file=sys.stderr)

    # 2. Save, then archive the inbox files
    data.write_master(master)
    print(f"bp.csv: {len(master)} readings")

    if from_inbox:
        for path, readings in loaded:
            print(f"  -> {data.archive(path, readings).relative_to(data.HOME)}")


def load_readings() -> pd.DataFrame:
    """Read bp.csv, or exit with a hint if there is nothing to summarize."""
    require_home()

    master = data.read_master()
    if master.empty:
        sys.exit(f"No readings in {data.MASTER}; run `bp import` first.")

    return master


def cmd_stats(start: str | None, end: str | None) -> None:
    """Print daily averages and the period average."""
    daily = stats.daily_means(load_readings(), start, end)
    if daily.empty:
        sys.exit("No readings in this period.")

    print(daily.round(1).to_string())

    summary = stats.period_mean(daily)
    print(
        f"\n{daily.index[0]} to {daily.index[-1]}: {summary['days']} days, "
        f"average {summary['sys']:.0f}/{summary['dia']:.0f} mmHg"
    )


def cmd_report(start: str | None, end: str | None) -> None:
    """Write the PDF report and print its path."""
    master = load_readings()
    end = end or str(master["date"].max())
    start = start or (date.fromisoformat(end) - timedelta(days=90)).isoformat()

    try:
        print(report.build(master, start, end))
    except ValueError as err:
        sys.exit(str(err))


def cmd_trend(first: int | None, last: int | None) -> None:
    """Write the long-term trend report and print its path."""
    try:
        print(trend.build(load_readings(), first, last))
    except ValueError as err:
        sys.exit(str(err))


def iso_date(text: str) -> str:
    """Validate a YYYY-MM-DD argument."""
    return date.fromisoformat(text).isoformat()


def main() -> None:
    """Parse the command line and run the chosen command."""
    summary = __doc__.split("\n")[1] if __doc__ else None
    parser = argparse.ArgumentParser(prog="bp", description=summary)
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {version('bp-report')}"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", help="merge import files into bp.csv")
    p.add_argument("files", nargs="*", type=Path, metavar="FILE")
    p.add_argument("--source", default="omron", metavar="NAME")

    # Stats and report share the same date range options
    for name, text in (("stats", "print daily and period averages"),
                       ("report", "write the PDF report")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--from", dest="start", type=iso_date, metavar="DATE")
        p.add_argument("--to", dest="end", type=iso_date, metavar="DATE")

    p = sub.add_parser("trend", help="write the long-term trend report")
    p.add_argument("--from", dest="first", type=int, metavar="YEAR")
    p.add_argument("--to", dest="last", type=int, metavar="YEAR")

    # Dispatch to the chosen command
    args = parser.parse_args()
    if args.command == "import":
        cmd_import(args.files, args.source)
    elif args.command == "stats":
        cmd_stats(args.start, args.end)
    elif args.command == "report":
        cmd_report(args.start, args.end)
    else:
        cmd_trend(args.first, args.last)


if __name__ == "__main__":
    main()
