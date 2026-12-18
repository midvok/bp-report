"""
Command-line options and help texts of bp.

Builds the argparse parser that `bp -h` and `bp COMMAND -h` show, with the
validators for dates, times, years, counts and readings. Running the commands
is up to cli.py.
"""

import argparse
import re
from datetime import date, datetime
from importlib.metadata import version
from pathlib import Path
from textwrap import dedent

import pandas as pd

from bp_report import data

# Day and month without a year, e.g. "13/12", "13.12." or "13-12"
DAY_MONTH = re.compile(r"(\d{1,2})[./-](\d{1,2})\.?")


#------------------------------------------------------------------------------
# - Accept the dates of the import format (see data.parse_date()), read day
#   first, so "03/04/2026" is 3 April.
# - A day and month without a year get the current year.
# - Other dates without a year ("13 Dec") are refused, because pandas would
#   put them in year 1.
#------------------------------------------------------------------------------
def loose_date(text: str) -> str:
    """Validate a date argument, e.g. 2026-12-13 or 13/12, and return it as ISO."""
    value = text.strip()
    if match := DAY_MONTH.fullmatch(value):
        value = f"{match[1]}.{match[2]}.{date.today().year}"

    parsed = data.parse_date(pd.Series([value])).iloc[0]
    if pd.isna(parsed) or parsed < "1900":
        raise argparse.ArgumentTypeError(
            f"not a date: '{text}' (e.g. 2026-12-13, 13.12.2026 or 13/12)"
        )
    return parsed


def year(text: str) -> int:
    """Validate a four-digit year."""
    if not (text.isdigit() and len(text) == 4):
        raise argparse.ArgumentTypeError(f"not a four-digit year: '{text}'")
    return int(text)


def positive_int(text: str) -> int:
    """Validate a whole number of at least 1."""
    if not (text.isdigit() and int(text) >= 1):
        raise argparse.ArgumentTypeError(f"not a whole number of at least 1: '{text}'")
    return int(text)


def sys_dia(text: str) -> tuple[int, int]:
    """Validate a SYS/DIA reading such as 132/84."""
    match = re.fullmatch(r"(\d{2,3})/(\d{2,3})", text.strip())
    if not match:
        raise argparse.ArgumentTypeError(f"not a SYS/DIA reading: '{text}'")
    return int(match[1]), int(match[2])


def hh_mm(text: str) -> str:
    """Validate a 24-hour time and return it as HH:MM."""
    try:
        return datetime.strptime(text, "%H:%M").strftime("%H:%M")
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"not a 24-hour HH:MM time: '{text}'"
        ) from None


#------------------------------------------------------------------------------
# - List the commands directly under "commands:", without the COMMAND line
#   that argparse prints for the subparsers action itself.
# - Relies on private argparse names, which have been stable for years.
#------------------------------------------------------------------------------
class HelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Format help with hand-wrapped descriptions and a flat command list."""

    def _format_action(self, action: argparse.Action) -> str:
        if isinstance(action, argparse._SubParsersAction):
            return "".join(map(self._format_action, action._get_subactions()))
        return super()._format_action(action)


#------------------------------------------------------------------------------
# - Subparsers are created with the parent's class, so every command gets the
#   same formatter and -h text.
#------------------------------------------------------------------------------
class Parser(argparse.ArgumentParser):
    """Argument parser with the bp help formatter and a short -h text."""

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("formatter_class", HelpFormatter)
        super().__init__(add_help=False, **kwargs)
        self.add_argument("-h", "--help", action="help", help="Show this help")


#------------------------------------------------------------------------------
# - Help texts here are what `bp -h` and `bp COMMAND -h` show; the module
#   docstring only gives an overview.
# - Descriptions and epilogs are printed as written, so wrap them by hand.
# - Text in backticks is colored on Python 3.14+.
#------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Return the parser for the bp command line."""
    parser = Parser(
        prog="bp",
        description=dedent(
            """\
            Blood pressure report generator: merge readings from CSV or XLSX files,
            print statistics and create PDF reports for a period or the long term."""
        ),
        epilog=dedent(
            """\
            Run `bp COMMAND -h` for detailed help on a command.
            Paths are relative to the data folder set by `BP_HOME` (see `.env.example`).
            Try `bp --demo stats` to see bp on synthetic data."""
        ),
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {version('bp-report')}",
        help="Show the version"
    )
    parser.add_argument(
        "--demo", action="store_true",
        help="Use the demo data folder instead of BP_HOME"
    )
    commands = parser.add_subparsers(
        title="commands", dest="command", metavar="COMMAND", required=True
    )

    # bp import [FILE ...] [--source NAME]
    p = commands.add_parser(
        "import",
        help="Merge import files into the master table `bp.csv`",
        description=dedent(
            """\
            Merge Omron CSV/XLSX exports into `bp.csv`. Without FILE, import every
            file in `data/inbox/`. Imported files are moved to `data/imported/`
            under a date-sortable name; files already there stay as they are."""
        ),
        epilog=dedent(
            """\
            examples:
              bp import
              bp import --source wrist wrist-monitor.csv"""
        ),
    )
    p.add_argument(
        "files", nargs="*", type=Path, metavar="FILE",
        help="Export file to import (default: all files in the inbox)"
    )
    p.add_argument(
        "--source",
        metavar="NAME",
        help=(
            "Set the source of the readings "
            "(default: `omron` for OMRON devices, else `legacy`)"
        ),
    )

    # bp add SYS/DIA [PULSE] [--date DATE] [--time HH:MM]
    p = commands.add_parser(
        "add",
        help="Add one reading to the master table `bp.csv`",
        description=dedent(
            """\
            Add one reading to `bp.csv` with the source `manual`. Without options,
            it is dated now. With `--date` but no `--time`, its time is unknown.
            It is checked like an import, so implausible readings are refused."""
        ),
        epilog=dedent(
            """\
            examples:
              bp add 132/84
              bp add 132/84 72
              bp add 128/82 -t 07:30
              bp add 128/82 -d 2026-12-15 -t 21:10"""
        ),
    )
    p.add_argument(
        "reading", type=sys_dia, metavar="SYS/DIA",
        help="Systolic and diastolic pressure in mmHg, e.g. 132/84"
    )
    p.add_argument(
        "pulse", nargs="?", type=positive_int, metavar="PULSE",
        help="Pulse in bpm (default: none)"
    )
    p.add_argument(
        "-d", "--date", dest="day", type=loose_date, metavar="DATE",
        help="Day of the reading, e.g. 2026-12-13 or 13/12 (default: today)"
    )
    p.add_argument(
        "-t", "--time", dest="clock", type=hh_mm, metavar="HH:MM",
        help="Time of the reading, 24-hour (default: now, or unknown with `--date`)"
    )

    # bp stats [--from DATE | -n N] [--to DATE] [-D | -M | -Q | -Y]
    p = commands.add_parser(
        "stats",
        help="Print statistics in the terminal",
        description=dedent(
            """\
            Print statistics in the terminal.

            Without options, print the dashboard:
              - overview: date range, readings, sources and flags
              - averages per year and for the last four quarters
              - averages for the last 90, 30 and 7 days

            With a period or a view option, print one row per day, month, quarter
            or year, and a summary of the whole period.

            With `--csv` or `--xlsx`, write that table without the summary to
            `reports/BP_stats_<view>_<first day>_to_<last day>.csv` or `.xlsx`
            and print its path."""
        ),
        epilog=dedent(
            """\
            examples:
              bp stats
              bp stats --from 2026-06-01 --to 2026-12-06
              bp stats -M --from 2026-01-01
              bp stats -D --last 14
              bp stats -M -n 12
              bp stats -M -n 12 --xlsx"""
        ),
    )

    period = p.add_argument_group("period")
    start = period.add_mutually_exclusive_group()
    start.add_argument(
        "--from", dest="start", type=loose_date, metavar="DATE",
        help="First day, YYYY-MM-DD (default: first reading)"
    )
    start.add_argument(
        "-n", "--last", dest="last_n", type=positive_int, metavar="N",
        help="Last N days, months etc. of the view, up to `--to`"
    )
    period.add_argument(
        "--to", dest="end", type=loose_date, metavar="DATE",
        help="Last day, YYYY-MM-DD (default: last reading)"
    )

    # One view at a time, stored as its pandas period alias ("D" for days)
    view = p.add_argument_group("view").add_mutually_exclusive_group()
    view.add_argument(
        "-D", "--daily", dest="freq", action="store_const", const="D",
        help="One row per day (default with a period)"
    )
    view.add_argument(
        "-M", "--monthly", dest="freq", action="store_const", const="M",
        help="One row per calendar month"
    )
    view.add_argument(
        "-Q", "--quarterly", dest="freq", action="store_const", const="Q",
        help="One row per calendar quarter"
    )
    view.add_argument(
        "-Y", "--yearly", dest="freq", action="store_const", const="Y",
        help="One row per calendar year"
    )

    # One export format at a time, stored as the file suffix
    export = p.add_argument_group("export").add_mutually_exclusive_group()
    export.add_argument(
        "--csv", dest="fmt", action="store_const", const="csv",
        help="Write the table to a CSV file in `reports/` instead"
    )
    export.add_argument(
        "--xlsx", dest="fmt", action="store_const", const="xlsx",
        help="Write the table to an XLSX file in `reports/` instead"
    )

    # bp report [--from DATE] [--to DATE]
    p = commands.add_parser(
        "report",
        help="Generate the PDF report for a period",
        description=dedent(
            """\
            Generate the PDF report with charts and a daily table in
            `reports/BP_report_<first day>_to_<last day>.pdf`."""
        ),
        epilog=dedent(
            """\
            examples:
              bp report
              bp report --from 2026-06-01"""
        ),
    )

    period = p.add_argument_group("period")
    period.add_argument(
        "--from", dest="start", type=loose_date, metavar="DATE",
        help="First day, YYYY-MM-DD (default: 90 days before `--to`)"
    )
    period.add_argument(
        "--to", dest="end", type=loose_date, metavar="DATE",
        help="Last day, YYYY-MM-DD (default: last reading)"
    )

    # bp trend [--from YEAR] [--to YEAR]
    p = commands.add_parser(
        "trend",
        help="Generate the long-term PDF trend report",
        description=dedent(
            """\
            Generate the one-page long-term trend report in
            `reports/BP_trend_<first year>_to_<last year>.pdf`."""
        ),
        epilog=dedent(
            """\
            examples:
              bp trend
              bp trend --from 2023"""
        ),
    )

    period = p.add_argument_group("period")
    period.add_argument(
        "--from", dest="first", type=year, metavar="YEAR",
        help="First year (default: first reading)"
    )
    period.add_argument(
        "--to", dest="last", type=year, metavar="YEAR",
        help="Last year (default: last reading)"
    )

    # bp demo
    commands.add_parser(
        "demo",
        help="Rebuild the demo data folder with synthetic readings",
        description=dedent(
            """\
            Rebuild the demo data folder in the user cache with eight years of
            synthetic readings up to yesterday: older ones in `data/bp.csv`, the
            latest months as CSV and XLSX exports in `data/inbox/`, and a demo
            `profile.toml`. It never reads `BP_HOME`, so real data is never
            touched.

            Run any command with `bp --demo` to use this folder; it is built on
            first use. Run `bp demo` again to start over or to move the
            readings up to yesterday."""
        ),
        epilog=dedent(
            """\
            examples:
              bp demo
              bp --demo import
              bp --demo stats"""
        ),
    )

    return parser
