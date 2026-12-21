"""
Build the terminal tables of `bp stats`: dashboard, daily, and period views.

Styles use only the 16 standard ANSI colors, so the terminal theme decides how
they look. SYS and DIA values can be colored by level; all other styles only
set labels, headers and less important text apart.
"""

import sys
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import pandas as pd
from rich import box
from rich.console import Console, Group
from rich.style import Style
from rich.table import Table
from rich.text import Text

from bp_report import stats
from bp_report.stats import HOME_LIMIT, round_half_up

#------------------------------------------------------------------------------
# CONSTANTS & STYLES
#------------------------------------------------------------------------------
# Only the 16 theme colors, and none when piped; numbers aren't auto-highlighted
OUT = Console(color_system="standard" if sys.stdout.isatty() else None, highlight=False)

STYLES = {
    "default": "",
    "title": "bold red",
    "key": "bold cyan",
    "link": "bright_blue",
    "header": "bold cyan",
    "label": "cyan",
    "main": "bold",
    "normal": "bold cyan",
    "elevated": "bold yellow",
    "high": "bold red",
    "meta": "bright_black",
    "border": "bright_black",
}

RECENT_DAYS = [90, 30, 7]  # In display order, so the latest ends next to the prompt
RECENT_QUARTERS = 4
LABEL_WIDTH = len("Last 90 days")  # Same first column, so stacked tables line up
LEVEL_COLORS = True  # Color SYS and DIA by level; False keeps them plain bold
SPARSE_SHARE = 0.25  # Rows with fewer measured days than this share are dimmed
FLAG_NAMES = {
    "ihb": "IHB",
    "movement": "movement",
    "cuff_error": "cuff error",
}

# Level bounds in mmHg: elevated from the home limit, high above the office limit
LEVELS = {"sys": (HOME_LIMIT["sys"], 140), "dia": (HOME_LIMIT["dia"], 90)}

# Period views: pandas period alias -> table title and row label format
PERIOD_TITLES = {"M": "Months", "Q": "Quarters", "Y": "Years"}
PERIOD_FORMATS = {"M": "%Y-%b", "Q": "%Y-Q%q", "Y": "%Y"}


#------------------------------------------------------------------------------
# FORMATTING HELPERS
#------------------------------------------------------------------------------
def to_date(day: object) -> date:
    """Convert a YYYY-MM-DD index label to a date."""
    return date.fromisoformat(str(day))


def window(daily: pd.DataFrame, first: date, last: date) -> pd.DataFrame:
    """Return the daily rows from first to last, inclusive."""
    return daily[(daily.index >= first.isoformat()) & (daily.index <= last.isoformat())]


def is_sparse(days: float, first: date, last: date) -> bool:
    """Return True if less than SPARSE_SHARE of the days were measured."""
    return days < SPARSE_SHARE * ((last - first).days + 1)


def level_value(value: float, col: str, colored: bool) -> tuple[str, str]:
    """Return a rounded SYS or DIA value and its style, for Text.assemble()."""
    # Classify the rounded value so color always matches the displayed number
    rounded = round_half_up(value)
    if not (colored and LEVEL_COLORS):
        return str(rounded), STYLES["main"]

    elevated, high = LEVELS[col]
    level = "normal" if rounded < elevated else "elevated" if rounded <= high else "high"
    return str(rounded), STYLES[level]


def sys_dia(systolic: float, diastolic: float, colored: bool = True) -> Text:
    """Format SYS and DIA as "134 / 87": bold numbers, plain slash, aligned."""
    sys_text, sys_style = level_value(systolic, "sys", colored)
    dia_text, dia_style = level_value(diastolic, "dia", colored)
    return Text.assemble((sys_text.rjust(3), sys_style), " / ", (dia_text, dia_style))


def change(row: pd.Series, prev: pd.Series | None) -> str:
    """Format the change of the rounded averages, e.g. "−3 / +1"."""
    if prev is None or pd.isna(prev["sys"]):
        return ""

    deltas = [round_half_up(row[c]) - round_half_up(prev[c]) for c in ("sys", "dia")]
    # Pad to two characters, so the slashes line up in the right-aligned column
    parts = [(f"{d:+d}" if d else "0").replace("-", "−").rjust(2) for d in deltas]
    return " / ".join(parts)


def new_title(title: str) -> Text:
    """Return a section title decorated by title marks."""
    left, right = ("── ", " ──")
    return Text.assemble((left, STYLES["border"]), (title, STYLES["title"]),
                         (right, STYLES["border"]), justify="left")


def new_table(title: str, label: str, with_change: bool = True) -> Table:
    """Return an empty summary table with the columns of stats.describe()."""
    table = Table(
        title=new_title(title),
        header_style=STYLES["header"],
        border_style=STYLES["border"],
        box=box.SIMPLE_HEAD,
        show_edge=False,
    )

    table.add_column(label, style=STYLES["label"], min_width=LABEL_WIDTH)
    table.add_column("Days", justify="right")
    table.add_column("SYS / DIA")
    if with_change:
        table.add_column("Change", justify="right")
    table.add_column("Percentile 25–75", justify="right")
    table.add_column(f"≥{HOME_LIMIT['sys']} / ≥{HOME_LIMIT['dia']}", justify="right")
    return table


def add_summary_row(
    table: Table, label: str, row: pd.Series, change_text: str | None, sparse: bool
) -> None:
    """Add one row of stats.describe(); leave out the change if None."""
    cells = [
        label,
        f"{row['days']:.0f}",
        sys_dia(row["sys"], row["dia"], colored=not sparse),
        f"{round_half_up(row['sys_q1'])}–{round_half_up(row['sys_q3'])} / "
        f"{round_half_up(row['dia_q1'])}–{round_half_up(row['dia_q3'])}",
        # Pad to three characters, so the slashes line up
        f"{row['sys_high'] * 100:>3.0f} % / {row['dia_high'] * 100:>3.0f} %",
    ]
    if change_text is not None:
        cells.insert(3, change_text)

    table.add_row(*cells, style=STYLES["meta"] if sparse else None)


#------------------------------------------------------------------------------
# DASHBOARD TABLES
#------------------------------------------------------------------------------
def overview(master: pd.DataFrame, daily: pd.DataFrame, file: Path) -> Table:
    """Return the overview of the whole master table: range, counts, flags."""
    first, last = to_date(daily.index[0]), to_date(daily.index[-1])
    span = (last - first).days + 1
    ago = (date.today() - last).days
    ago_text = {0: "today", 1: "yesterday"}.get(ago, f"{ago} days ago")
    meta = STYLES["meta"]

    grid = Table.grid(padding=(0, 2))
    grid.title = new_title("Overview")
    grid.add_column(style=STYLES["key"])
    grid.add_column()

    path = Text(str(file), style=STYLES["link"])
    path.stylize(Style(link=file.resolve().as_uri()))
    grid.add_row(" File", path)

    grid.add_row(
        " Range",
        Text.assemble(f"{first} → {last}", (f"  (last reading {ago_text})", meta))
    )

    grid.add_row(
        " Readings",
        Text.assemble(
            f"{len(master)} on {len(daily)} days",
            (f"  ({len(daily) / span * 100:.0f} % of days)", meta)
        ),
    )

    sources = master["source"].fillna("unknown").value_counts()
    grid.add_row(
        " Sources", Text(" · ".join(f"{name} {n}" for name, n in sources.items()))
    )

    # Count flags only among readings where the device reported them
    flags = []
    for col, name in FLAG_NAMES.items():
        if known := int(master[col].notna().sum()):
            flagged = int((master[col] == 1).sum())
            flags.append(Text.assemble(f"{name} {flagged}", (f"/{known}", meta)))

    grid.add_row(" Flags", Text(" · ").join(flags) if flags else Text("unknown", meta))
    return grid


#------------------------------------------------------------------------------
# - Anchor: count back from the last reading, not today (pauses stay visible).
# - Change: compare each window against the equal-length window before it.
#------------------------------------------------------------------------------
def recent_table(daily: pd.DataFrame) -> Table:
    """Return the table of the last 90, 30 and 7 days."""
    last = to_date(daily.index[-1])
    table = new_table("Recent", "Window")

    for n in RECENT_DAYS:
        first = last - timedelta(days=n - 1)
        row = stats.describe(window(daily, first, last))
        prev = stats.describe(
            window(daily, first - timedelta(days=n), first - timedelta(days=1))
        )
        add_summary_row(
            table, f"Last {n:>2} days", row, change(row, prev),
            is_sparse(row["days"], first, last)
        )

    return table


#------------------------------------------------------------------------------
# - Gaps: omit periods without readings.
# - Change: compare each period against the previous non-empty one.
# - Sparseness: clamp bounds to data range so partial edge periods aren't dim.
#------------------------------------------------------------------------------
def add_period_rows(
    table: Table, daily: pd.DataFrame, freq: str, count: int | None = None
) -> None:
    """
    Add one summary row per calendar period to a table.

    Args:
        table: Table from new_table().
        daily: Daily averages (index: date; columns: count, sys, dia).
        freq:  "M", "Q" or "Y" (a key of PERIOD_FORMATS).
        count: Number of most recent periods to add; None adds all.
    """
    first, last = to_date(daily.index[0]), to_date(daily.index[-1])
    rows = list(stats.summarize(daily, freq).dropna(subset=["days"]).iterrows())
    start = max(len(rows) - count, 0) if count else 0

    for i in range(start, len(rows)):
        period, row = cast(pd.Period, rows[i][0]), rows[i][1]
        prev = rows[i - 1][1] if i else None
        sparse = is_sparse(
            row["days"],
            max(period.start_time.date(), first),
            min(period.end_time.date(), last),
        )
        label = period.strftime(PERIOD_FORMATS[freq])
        add_summary_row(table, label, row, change(row, prev), sparse)


def period_table(daily: pd.DataFrame) -> Table:
    """Return the dashboard table of all years and the last quarters."""
    table = new_table("Periods", "Period")

    # The blocks overlap on purpose: the current year is also split in quarters
    add_period_rows(table, daily, "Y")
    add_period_rows(table, daily, "Q", RECENT_QUARTERS)
    return table


def dashboard(master: pd.DataFrame, file: Path) -> Group:
    """Return the overview, period and recent tables for the master table file."""
    daily = stats.daily_means(master)
    return Group(
        overview(master, daily, file), "", period_table(daily), "", recent_table(daily)
    )


#------------------------------------------------------------------------------
# PERIOD VIEWS
#------------------------------------------------------------------------------
def daily_view(daily: pd.DataFrame) -> Group:
    """Return the daily averages of a period and the period summary."""
    table = Table(
        header_style=STYLES["header"], border_style=STYLES["border"],
        box=box.SIMPLE_HEAD, show_edge=False
    )
    table.add_column("Date", style=STYLES["label"])
    table.add_column("Day", style=STYLES["meta"])
    table.add_column("Count", justify="right")
    table.add_column("SYS / DIA")

    for day, row in daily.iterrows():
        table.add_row(
            str(day),
            to_date(day).strftime("%a"),
            f"{row['count']:.0f}",
            sys_dia(row["sys"], row["dia"]),
        )

    return Group(table, "", range_summary(daily))


def period_view(daily: pd.DataFrame, freq: str) -> Group:
    """Return one row per month, quarter or year, and the range summary."""
    table = new_table(PERIOD_TITLES[freq], "Period")
    add_period_rows(table, daily, freq)
    return Group(table, "", range_summary(daily))


def range_summary(daily: pd.DataFrame) -> Table:
    """Return the one-row summary of all days in the range."""
    summary = new_table("Period", "Range", with_change=False)
    label = f"{daily.index[0]} → {daily.index[-1]}"
    add_summary_row(summary, label, stats.describe(daily), None, sparse=False)
    return summary
