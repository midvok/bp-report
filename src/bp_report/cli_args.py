"""
Command-line options and help texts of bp.

Builds the argparse parser that `bp -h` and `bp COMMAND -h` show.
Running the commands is up to cli.py.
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

REPORT_DAYS = 90  # Default period of `bp report`, like the dashboard's longest
DEMO_HELP = "Use the demo data folder instead of BP_HOME"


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


def existing_file(text: str) -> Path:
    """Validate the path of an existing file."""
    path = Path(text).expanduser()
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file not found: '{text}'")
    return path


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
# - Shared by stats and report, so both take the same period options.
# - `--from` and `--last` both set the first day, so only one is allowed.
# - No argparse default for `--last`: argparse can't tell a default from the
#   same value typed, so it would miss a clash with `--from`.
#------------------------------------------------------------------------------
def add_period(
    parser: argparse.ArgumentParser, from_default: str | None, last_help: str
) -> None:
    """Add the period options --from, -n/--last and --to to a command."""
    from_help = "First day, e.g. 2026-06-15 or 15/6"
    if from_default:
        from_help += f" (default: {from_default})"

    period = parser.add_argument_group("period")
    start = period.add_mutually_exclusive_group()
    start.add_argument(
        "--from", dest="start", type=loose_date, metavar="DATE", help=from_help
    )
    start.add_argument(
        "-n", "--last", dest="last_n", type=positive_int, metavar="N", help=last_help
    )
    period.add_argument(
        "--to", dest="end", type=loose_date, metavar="DATE",
        help="Last day (default: last reading)"
    )


#------------------------------------------------------------------------------
# - Help texts here are what `bp -h` and `bp COMMAND -h` show; the module
#   docstring only gives an overview.
# - Descriptions and epilogs are printed as written, so wrap them by hand.
# - Text in backticks is colored on Python 3.14+.
#------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Return the parser for the bp command line."""
    #--------------------------------------------------------------------------
    # bp --help
    #--------------------------------------------------------------------------
    parser = Parser(
        prog="bp",
        description=dedent(
            """\
            Blood pressure report generator: merge readings from CSV or XLSX
            files, show statistics in the terminal and create PDF reports."""
        ),
        epilog=dedent(
            """\
            Run `bp COMMAND -h` for help on a command.
            Data is read from and saved to the folder set by `BP_HOME` (see `.env.example`).
            Hint: try `bp --demo stats` to see bp with synthetic data."""
        ),
    )
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {version('bp-report')}",
        help="Show the version"
    )
    parser.add_argument("--demo", action="store_true", help=DEMO_HELP)

    # No required=True: argparse would print a bare error, main() prints the help
    commands = parser.add_subparsers(
        title="commands", dest="command", metavar="COMMAND"
    )

    #--------------------------------------------------------------------------
    # bp import [FILE ...] [--source NAME]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "import",
        help="Merge CSV or XLSX files, e.g. Omron exports, into `bp.csv`",
        description=dedent(
            """\
            Merge readings from CSV or XLSX files, such as Omron exports, into the
            master table `bp.csv`.

            Imported files are moved to `data/imported/` and renamed by date range
            and source. Readings already in `bp.csv` are not added again.

            Without FILE, import every CSV and XLSX file in `data/inbox/`."""
        ),
        epilog=dedent(
            """\
            examples:
              bp import
              bp import ~/Downloads/*OMRON*.xlsx
              bp import --source wrist wrist-monitor.csv"""
        ),
    )
    p.add_argument(
        "files", nargs="*", type=existing_file, metavar="FILE",
        help="CSV or XLSX file to import (default: all files in `data/inbox/`)"
    )
    p.add_argument(
        "--source",
        metavar="NAME",
        help=(
            "Set the source of the readings "
            "(default: `omron` for OMRON devices, else `legacy`)"
        ),
    )

    #--------------------------------------------------------------------------
    # bp add SYS/DIA [PULSE] [--date DATE] [--time HH:MM]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "add",
        help="Add one reading by hand",
        description=dedent(
            """\
            Add one reading, e.g. from a device without an export. It goes into
            `bp.csv` and into `data/imported/manual.csv`, so a rebuild of `bp.csv`
            from `data/imported/` keeps it. Its source is `manual`.

            Without `--date` or `--time`, the reading is dated now; with `--date`
            alone, its time is unknown. Implausible or future readings are
            refused, and a reading already in `bp.csv` is not added again."""
        ),
        epilog=dedent(
            """\
            examples:
              bp add 132/84
              bp add 132/84 72
              bp add 128/82 -t 07:30
              bp add 128/82 -d 15/12 -t 21:10"""
        ),
    )
    p.add_argument(
        "reading", type=sys_dia, metavar="SYS/DIA",
        help="Systolic/diastolic pressure in mmHg, e.g. 132/84"
    )
    p.add_argument(
        "pulse", nargs="?", type=positive_int, metavar="PULSE",
        help="Pulse in bpm (optional)"
    )
    p.add_argument(
        "-d", "--date", dest="day", type=loose_date, metavar="DATE",
        help="Day of the reading, e.g. 2026-12-13 or 13/12 (default: today)"
    )
    p.add_argument(
        "-t", "--time", dest="clock", type=hh_mm, metavar="HH:MM",
        help="Time of the reading, 24-hour (default: now, or unknown with `--date`)"
    )

    #--------------------------------------------------------------------------
    # bp stats [--from DATE | -n N] [--to DATE] [-D | -M | -Q | -Y] [--csv | --xlsx]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "stats",
        help="Show statistics in terminal, or export them to CSV or XLSX",
        description=dedent(
            """\
            Show statistics in the terminal.

            Without options, show the dashboard:
              - overview: date range, readings, sources and flags
              - averages per year and for the last four quarters
              - averages for the last 90, 30 and 7 days

            With a period or a view, show one row per day, month, quarter or
            year, followed by a summary of the whole period.

            `--csv` and `--xlsx` write that table, without the summary, to
            `reports/BP_stats_<view>_<first day>_to_<last day>.csv` or `.xlsx`.
            They need a period or a view: the dashboard is not a single table."""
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
    add_period(
        p, from_default="first reading",
        last_help="Last N days, months, quarters or years, matching the view"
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
        help="Write the table to a CSV file in `reports/`"
    )
    export.add_argument(
        "--xlsx", dest="fmt", action="store_const", const="xlsx",
        help="Write the table to an XLSX file in `reports/`"
    )

    #--------------------------------------------------------------------------
    # bp report [--from DATE | -n N] [--to DATE]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "report",
        help=f"Create a PDF report for a period (default: last {REPORT_DAYS} days)",
        description=dedent(
            f"""\
            Create a PDF report with charts and a table of daily averages, saved as
            `reports/BP_report_<first day>_to_<last day>.pdf`. Without options, it
            covers the last {REPORT_DAYS} days up to the last reading."""
        ),
        epilog=dedent(
            """\
            examples:
              bp report
              bp report -n 30
              bp report --from 2026-06-01"""
        ),
    )
    add_period(p, from_default=None, last_help=f"Last N days (default: {REPORT_DAYS})")

    #--------------------------------------------------------------------------
    # bp trend [--from YEAR] [--to YEAR]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "trend",
        help="Create a PDF report of the long-term trend",
        description=dedent(
            """\
            Create a one-page PDF of the long-term trend with quarterly averages and
            a yearly table, saved as `reports/BP_trend_<first year>_to_<last year>.pdf`.
            Without options, it covers all years with readings."""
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
        help="First year (default: year of the first reading)"
    )
    period.add_argument(
        "--to", dest="last", type=year, metavar="YEAR",
        help="Last year (default: year of the last reading)"
    )

    #--------------------------------------------------------------------------
    # bp demo
    #--------------------------------------------------------------------------
    commands.add_parser(
        "demo",
        help="Reset the demo data folder with fresh synthetic readings",
        description=dedent(
            """\
            Reset the demo data folder: eight years of synthetic readings up to
            yesterday, partly in `data/bp.csv` and partly as CSV and XLSX exports
            in `data/inbox/`, plus a demo `profile.toml`. The folder is in the
            user cache, so real data in `BP_HOME` is never touched.

            Add `--demo` to any command to use this folder; it is created on
            first use. Run `bp demo` again to start over or to bring the
            readings up to yesterday."""
        ),
        epilog=dedent(
            """\
            examples:
              bp demo
              bp --demo import
              bp stats --demo"""
        ),
    )

    # Accept --demo after the command too; SUPPRESS keeps one given before it
    for name, sub in commands.choices.items():
        if name != "demo":
            sub.add_argument(
                "--demo", action="store_true", default=argparse.SUPPRESS, help=DEMO_HELP
            )

    return parser
