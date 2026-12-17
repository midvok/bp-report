"""
Command-line options and help texts of bp.

Builds the argparse parser that `bp -h` and `bp COMMAND -h` show, with the
validators for dates, years and counts. Running the commands is up to cli.py.
"""

import argparse
from datetime import date
from importlib.metadata import version
from pathlib import Path
from textwrap import dedent


def iso_date(text: str) -> str:
    """Validate a YYYY-MM-DD argument."""
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a YYYY-MM-DD date: '{text}'") from None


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
            file in `data/inbox/` and move it to `data/imported/` under a
            date-sortable name. Given files are imported but left in place."""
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
            or year, and a summary of the whole period."""
        ),
        epilog=dedent(
            """\
            examples:
              bp stats
              bp stats --from 2026-06-01 --to 2026-12-06
              bp stats -M --from 2026-01-01
              bp stats -D --last 14
              bp stats -M -n 12"""
        ),
    )

    period = p.add_argument_group("period")
    start = period.add_mutually_exclusive_group()
    start.add_argument(
        "--from", dest="start", type=iso_date, metavar="DATE",
        help="First day, YYYY-MM-DD (default: first reading)"
    )
    start.add_argument(
        "-n", "--last", dest="last_n", type=positive_int, metavar="N",
        help="Last N days, months etc. of the view, up to `--to`"
    )
    period.add_argument(
        "--to", dest="end", type=iso_date, metavar="DATE",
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
        "--from", dest="start", type=iso_date, metavar="DATE",
        help="First day, YYYY-MM-DD (default: 90 days before `--to`)"
    )
    period.add_argument(
        "--to", dest="end", type=iso_date, metavar="DATE",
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
