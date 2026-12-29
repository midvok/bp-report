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
YEAR = re.compile(r"\d{4}")
YEAR_MONTH = re.compile(r"(\d{4})-(\d{2})")

REPORT_MONTHS = 12  # Default period of monthly `bp report`
DEMO_HELP = "Use the demo data folder instead of `BP_HOME`"


#------------------------------------------------------------------------------
# ARGUMENT TYPES
#------------------------------------------------------------------------------
# - Formats: accepts data.parse_date() (day-first) plus DD/MM (current year).
# - Guard: rejects < 1900; pandas parses yearless text ("13 Dec") as year 1.
#------------------------------------------------------------------------------
def loose_date(text: str) -> str:
    """
    Validate a CLI date (e.g. 2026-12-13 or 13/12) as ISO YYYY-MM-DD.

    Args:
        text: Raw CLI date string.
    Returns:
        Normalized date in YYYY-MM-DD format.
    Raises:
        argparse.ArgumentTypeError: If text is not a valid date.
    """
    value = text.strip()
    if match := DAY_MONTH.fullmatch(value):
        value = f"{match[1]}.{match[2]}.{date.today().year}"

    parsed = data.parse_date(pd.Series([value])).iloc[0]
    if pd.isna(parsed) or parsed < "1900":
        raise argparse.ArgumentTypeError(
            f"not a date: '{text}' (e.g. 2026-12-13, 13.12.2026 or 13/12)"
        )
    return parsed


def _parse_year_month(value: str, is_end: bool) -> str | None:
    """
    Parse YYYY or YYYY-MM into an ISO boundary date, or None if unmatched.

    Args:
        value:  Stripped CLI date string.
        is_end: True to return the last day of the period; False for the first.
    Returns:
        ISO YYYY-MM-DD date if value matches YYYY or YYYY-MM, else None.
    Raises:
        argparse.ArgumentTypeError: If year < 1900 or month is outside 1–12.
    """
    if YEAR.fullmatch(value):
        if int(value) < 1900:
            raise argparse.ArgumentTypeError(f"year must be 1900 or later: '{value}'")
        return f"{value}-12-31" if is_end else f"{value}-01-01"

    if match := YEAR_MONTH.fullmatch(value):
        yr, month = int(match[1]), int(match[2])
        if yr < 1900 or not 1 <= month <= 12:
            raise argparse.ArgumentTypeError(
                f"not a month: '{value}' (use YYYY-MM or YYYY)"
            )
        if is_end:
            return pd.Period(value, "M").end_time.date().isoformat()
        return f"{value}-01"

    return None


def stats_start(text: str) -> str:
    """Validate a stats --from bound (YYYY, YYYY-MM or loose date) as ISO start."""
    value = text.strip()
    if (boundary := _parse_year_month(value, is_end=False)) is not None:
        return boundary
    return loose_date(value)


def stats_end(text: str) -> str:
    """Validate a stats --to bound (YYYY, YYYY-MM or loose date) as ISO end."""
    value = text.strip()
    if (boundary := _parse_year_month(value, is_end=True)) is not None:
        return boundary
    return loose_date(value)


def report_period(text: str) -> str:
    """
    Validate a report period bound as YYYY or YYYY-MM.

    Args:
        text: Raw CLI period string.
    Returns:
        Stripped YYYY or YYYY-MM string.
    Raises:
        argparse.ArgumentTypeError: If text is not a valid YYYY or YYYY-MM.
    """
    value = text.strip()
    if _parse_year_month(value, is_end=False) is None:
        raise argparse.ArgumentTypeError(
            f"not a month or year: '{text}' (use YYYY-MM or YYYY)"
        )
    return value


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
# PARSER HELPERS
#------------------------------------------------------------------------------
# - Subparsers: skip the extra COMMAND line argparse normally prints.
# - Internals: relies on private argparse hooks (stable across Python versions).
#------------------------------------------------------------------------------
class HelpFormatter(argparse.RawDescriptionHelpFormatter):
    """Format help with hand-wrapped descriptions and a flat command list."""

    def _format_action(self, action: argparse.Action) -> str:
        if isinstance(action, argparse._SubParsersAction):
            return "".join(map(self._format_action, action._get_subactions()))
        return super()._format_action(action)


class Parser(argparse.ArgumentParser):
    """
    Argument parser with the bp help formatter and a short -h text.

    Subparsers inherit this class automatically, so every command shares the
    same formatter and -h wording.
    """

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("formatter_class", HelpFormatter)
        super().__init__(add_help=False, **kwargs)
        self.add_argument("-h", "--help", action="help", help="Show this help")


#------------------------------------------------------------------------------
# - No mutual exclusion between --from and -n: cli.py rejects all three of
#   --from, --to, and --count together instead.
#------------------------------------------------------------------------------
def add_period(
    parser: argparse.ArgumentParser,
    from_type,
    to_type,
    metavar: str,
    from_help: str,
    to_help: str,
    count_help: str,
) -> None:
    """
    Add period options (--from, --to, -n/--count) to a subparser.

    Args:
        parser:     Subparser to configure (used by stats and report).
        from_type:  Validator for --from.
        to_type:    Validator for --to.
        metavar:    Metavar shown for --from and --to.
        from_help:  Help text for --from.
        to_help:    Help text for --to.
        count_help: Help text for -n/--count.
    """
    period = parser.add_argument_group("period")
    period.add_argument(
        "--from", dest="start", type=from_type, metavar=metavar, help=from_help
    )
    period.add_argument("--to", dest="end", type=to_type, metavar=metavar, help=to_help)
    period.add_argument(
        "-n", "--count", dest="count", type=positive_int, metavar="N", help=count_help
    )


#------------------------------------------------------------------------------
# BUILD PARSER
#------------------------------------------------------------------------------
# - Wrapping: descriptions and epilogs print verbatim, so wrap lines by hand.
# - Styling: text in backticks is colored automatically on Python 3.14+.
#------------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    """Build and return the root argparse parser with all subcommands."""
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
            Data is read from and saved to `BP_HOME` (environment variable or `.env`).
            Hint: run `bp --demo stats` to try bp with synthetic data."""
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
        help="Merge CSV or XLSX files, e.g. OMRON exports, into `bp.csv`",
        description=dedent(
            """\
            Merge readings from CSV or XLSX files, such as OMRON exports, into the
            master table `data/bp.csv`.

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
        help="CSV or XLSX files to import (default: all files in `data/inbox/`)"
    )
    p.add_argument(
        "--source",
        metavar="NAME",
        help=(
            "Source label for rows without one "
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
            `data/bp.csv` and `data/imported/manual.csv`, so a rebuild of `bp.csv`
            from `data/imported/` keeps it. Its source is `manual`.

            With neither `--date` nor `--time`, the reading is dated now; with
            `--date` alone, its time is unknown. Implausible or future readings
            are refused, and a reading already in `bp.csv` is not added again."""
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
    # bp stats [--from DATE] [--to DATE] [-n N] [-D | -M | -Q | -Y] [--csv | --xlsx]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "stats",
        help="Show statistics in the terminal, or export to CSV or XLSX",
        description=dedent(
            """\
            Show statistics in the terminal, or export them to CSV or XLSX.

            Without options, prints the dashboard (data overview, yearly averages,
            the last 4 quarters, and averages for the last 90, 30, and 7 days)."""
        ),
        epilog=dedent(
            """\
            examples:
              bp stats
              bp stats -M --from 2026
              bp stats -D -n 14
              bp stats -M --from 2026 -n 6
              bp stats -M -n 12 --xlsx"""
        ),
    )
    add_period(
        p,
        from_type=stats_start,
        to_type=stats_end,
        metavar="DATE",
        from_help=(
            "First day, month or year, e.g. 2026-06-15, 2026-06 or 2026 "
            "(default: first reading)"
        ),
        to_help="Last day, month or year, inclusive (default: last reading)",
        count_help="Number of days, months, quarters or years, matching the view",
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
        help="Write the view table to a CSV file in `reports/`"
    )
    export.add_argument(
        "--xlsx", dest="fmt", action="store_const", const="xlsx",
        help="Write the view table to an XLSX file in `reports/`"
    )

    #--------------------------------------------------------------------------
    # bp report [-M | -Y] [--from PERIOD] [--to PERIOD] [-n N]
    #--------------------------------------------------------------------------
    p = commands.add_parser(
        "report",
        help="Create a monthly or yearly PDF report",
        description=dedent(
            f"""\
            Create a monthly PDF report with daily and monthly charts, a monthly
            summary table, and daily averages, saved as
            `reports/BP_report_<first>_to_<last>.pdf` (default: {REPORT_MONTHS} months).

            With `-Y`/`--yearly`, create a long-term yearly PDF report with a rolling
            trend chart, quarterly averages, and a yearly summary table, saved as
            `reports/BP_report_yearly_<first>_to_<last>.pdf` (default: all years)."""
        ),
        epilog=dedent(
            """\
            examples:
              bp report
              bp report -n 6
              bp report --from 2025
              bp report --from 2026-03 -n 3
              bp report -Y
              bp report -Y --from 2020
              bp report -Y -n 5"""
        ),
    )

    view = p.add_argument_group("view").add_mutually_exclusive_group()
    view.add_argument(
        "-M", "--monthly", dest="freq", action="store_const", const="M",
        help="Monthly report (default)"
    )
    view.add_argument(
        "-Y", "--yearly", dest="freq", action="store_const", const="Y",
        help="Long-term yearly report"
    )

    add_period(
        p,
        from_type=report_period,
        to_type=report_period,
        metavar="PERIOD",
        from_help="First month or year, e.g. 2026-03 or 2026",
        to_help="Last month or year, inclusive (default: last reading)",
        count_help=(
            f"Number of months (default: {REPORT_MONTHS}) or years with `-Y` "
            "(default: all)"
        ),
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

            Add `--demo` to any other command to use this folder; it is created
            on first use. Run `bp demo` again to start over or to bring the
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

    # Accept --demo after the command too; SUPPRESS keeps one given before it
    for name, sub in commands.choices.items():
        if name != "demo":
            sub.add_argument(
                "--demo", action="store_true", default=argparse.SUPPRESS, help=DEMO_HELP
            )

    return parser
