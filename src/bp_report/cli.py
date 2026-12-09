"""
bp - Import Omron blood pressure exports and summarize them.

Usage:
    bp import [FILE ...]
    bp legacy WORKBOOK
    bp stats [--from DATE] [--to DATE]
    bp report [--from DATE] [--to DATE]
    bp trend [--from YEAR] [--to YEAR]

Args:
    import:  Merge exports into bp.csv. Without FILE, imports every CSV/XLSX in
             data/inbox/ and moves it to data/imported/ under a date-sortable
             name. Given FILEs are imported but left in place.
    legacy:  Merge the "BP Data" sheet of the old Excel workbook into bp.csv.
    stats:   Print daily averages and the average of daily averages.
    report:  Write the PDF report to reports/BP_<first day>_<last day>.pdf.
    trend:   Write the long-term trend report (one page, all years by
             default) to reports/BP_trend_<first year>_<last year>.pdf.
    --from:  First date of the period (YYYY-MM-DD); default: first reading
             (stats) or 90 days before --to (report).
    --to:    Last date of the period (YYYY-MM-DD); default: last reading.

Examples:
    bp import
    bp legacy "Blood Pressure.xlsx"
    bp stats --from 2026-06-01 --to 2026-12-06
    bp report --from 2026-06-01
    bp trend --from 2023

All paths are relative to the data folder set by BP_HOME in the .env file
in the repo root (see .env.example); a BP_HOME environment variable wins.
"""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

from bp_report import data, report, stats, trend


#------------------------------------------------------------------------------
# - All files are loaded and merged before anything is written or moved, so a
#   crash aborts the run without changing bp.csv or the inbox.
# - Files without the expected columns (e.g. hand-edited copies) are skipped
#   with a warning and stay in the inbox.
#------------------------------------------------------------------------------
def cmd_import(files: list[Path]) -> None:
    """Merge the given exports (or the inbox) into bp.csv."""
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
            readings = data.load_export(path)
        except ValueError as err:
            print(f"SKIPPED {path.name}: {err}", file=sys.stderr)
            continue

        master, added = data.merge(master, readings)
        loaded.append((path, readings))
        print(f"{path.name}: {len(readings)} readings, {added} new")

    # 2. Save, then archive the inbox files
    data.write_master(master)
    print(f"bp.csv: {len(master)} readings")

    if from_inbox:
        for path, readings in loaded:
            print(f"  -> {data.archive(path, readings).relative_to(data.HOME)}")


def cmd_legacy(workbook: Path) -> None:
    """Merge the legacy Excel sheet into bp.csv."""
    readings = data.load_legacy(workbook)
    master, added = data.merge(data.read_master(), readings)
    data.write_master(master)

    print(f"{workbook.name}: {len(readings)} readings, {added} new")
    print(f"bp.csv: {len(master)} readings")


def cmd_stats(start: str | None, end: str | None) -> None:
    """Print daily averages and the period average."""
    daily = stats.daily_means(data.read_master(), start, end)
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
    master = data.read_master()
    end = end or master["date"].max()
    start = start or (date.fromisoformat(end) - timedelta(days=90)).isoformat()

    try:
        print(report.build(master, start, end))
    except ValueError as err:
        sys.exit(str(err))


def cmd_trend(first: int | None, last: int | None) -> None:
    """Write the long-term trend report and print its path."""
    try:
        print(trend.build(data.read_master(), first, last))
    except ValueError as err:
        sys.exit(str(err))


def iso_date(text: str) -> str:
    """Validate a YYYY-MM-DD argument."""
    return date.fromisoformat(text).isoformat()


def main() -> None:
    """Parse the command line and run the chosen command."""
    parser = argparse.ArgumentParser(prog="bp", description=__doc__.split("\n")[1])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", help="merge exports into bp.csv")
    p.add_argument("files", nargs="*", type=Path, metavar="FILE")

    p = sub.add_parser("legacy", help="merge the old Excel workbook into bp.csv")
    p.add_argument("workbook", type=Path)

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
        cmd_import(args.files)
    elif args.command == "legacy":
        cmd_legacy(args.workbook)
    elif args.command == "stats":
        cmd_stats(args.start, args.end)
    elif args.command == "report":
        cmd_report(args.start, args.end)
    else:
        cmd_trend(args.first, args.last)


if __name__ == "__main__":
    main()
