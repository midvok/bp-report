"""
Render the blood pressure PDF report for a date range.

Page 1 has the header, the period summary, a chart of daily averages, a chart
of monthly averages and the start of the daily table (newest day first).
Further pages continue the daily table in three columns.

Colors are chosen to stay readable on black-and-white printers too: the table
shading gets steadily darker with higher pressure, and SYS/DIA differ in
lightness and marker shape.
"""

import tomllib
from datetime import date
from pathlib import Path
from typing import Any

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.ticker import Formatter
from matplotlib.transforms import Bbox

from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.stats import round_half_up

#------------------------------------------------------------------------------
# CONSTANTS & STYLES
#------------------------------------------------------------------------------
A4 = (8.27, 11.69)  # Inches, portrait
FIRST_PAGE_ROWS = 72
NEXT_PAGE_ROWS = 80
NEXT_PAGE_COLUMNS = 3
FONT_SIZE = 6.5
Y_RANGE = (60, 180)  # Fixed mmHg scale, so reports are comparable

# Fixed mmHg range of the table shading; the home limit sits in the middle
SHADE_RANGE = {"sys": (110, 160), "dia": (70, 100)}

# Pale green -> yellow -> deep red, getting darker at every step, so the order
# survives greyscale printing (a stock green-yellow-red map is brightest in
# the middle, so low and high values would print as the same grey).
SHADE_CMAP = LinearSegmentedColormap.from_list(
    "bp_shade", ["#e5f5e0", "#fee391", "#fdae61", "#e34a33", "#99000d"]
)
HEADER_FILL = "#dbe5f1"
BAR_FILL = "#eeeeee"

# Dark red vs. medium blue print as dark vs. medium grey; markers differ too
SYS_STYLE: dict[str, Any] = {"color": "#b2182b", "marker": "o"}
DIA_STYLE: dict[str, Any] = {
    "color": "#4393c3",
    "marker": "s",
    "markerfacecolor": "white",
}
LIMIT_DASHES = (0, (8, 4))  # Long dashes: 8 pt line, 4 pt gap

# English day and month abbreviations for the table and the monthly chart
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


#------------------------------------------------------------------------------
# HELPERS
#------------------------------------------------------------------------------
def load_profile(path: Path) -> dict[str, str]:
    """Read profile.toml, or return an empty profile if it doesn't exist."""
    if not path.exists():
        return {}

    with path.open("rb") as f:
        return tomllib.load(f)


def format_date(iso: str) -> str:
    """Return YYYY-MM-DD dates unchanged; pass other text through as is."""
    try:
        return date.fromisoformat(iso).isoformat()
    except ValueError:
        return iso


#------------------------------------------------------------------------------
# - Fixed scale: map mmHg via SHADE_RANGE so colors compare across reports.
# - Clamping: values outside the range clamp to the end colors.
# - Contrast: switch to white text when cell luminance drops below 0.45.
#------------------------------------------------------------------------------
def shade(value: float, col: str,
          scale: dict[str, tuple[int, int]] = SHADE_RANGE) -> tuple[tuple, str]:
    """
    Return the cell fill and text color for a SYS or DIA value.

    Args:
        value: Average in mmHg.
        col:   "sys" or "dia".
        scale: Per column, the (low, high) mmHg mapped to the ends of the scale.
    Returns:
        A tuple of (RGBA fill color, text color name).
    """
    low, high = scale[col]
    level = min(max((value - low) / (high - low), 0.0), 1.0)
    fill = SHADE_CMAP(level)

    # Pick the text color by perceived brightness (standard RGB weights)
    luminance = 0.299 * fill[0] + 0.587 * fill[1] + 0.114 * fill[2]
    return fill, "white" if luminance < 0.45 else "black"


#------------------------------------------------------------------------------
# TABLES & CHARTS
#------------------------------------------------------------------------------
# - Height: fix row height by page capacity so short tables don't stretch.
#------------------------------------------------------------------------------
def draw_table(ax: Axes, rows: pd.DataFrame, capacity: int) -> None:
    """
    Draw one block of the daily table.

    Args:
        ax:       Axes to draw into (its frame is hidden).
        rows:     Daily averages (index: date; columns: count, sys, dia).
        capacity: Number of rows that fill the full height of the axes.
    """
    ax.axis("off")

    cells, fills, texts = [], [], []
    for day, row in rows.iterrows():
        day = str(day)
        weekday = WEEKDAYS[date.fromisoformat(day).weekday()]
        cells.append([
            format_date(day), weekday, row["count"],
            round_half_up(row["sys"]),
            round_half_up(row["dia"])
        ])

        # Shade only the SYS and DIA cells
        shades = [shade(row[col], col) for col in ("sys", "dia")]
        fills.append(["white"] * 3 + [fill for fill, _ in shades])
        texts.append(["black"] * 3 + [text for _, text in shades])

    # Size the table for its rows plus the header, anchored at the top
    height = (len(rows) + 1) / (capacity + 1)
    table = ax.table(
        cellText=cells,
        cellColours=fills,
        colLabels=["Date", "Day", "Count", "SYS", "DIA"],
        colWidths=[0.32, 0.14, 0.16, 0.19, 0.19],
        cellLoc="right",
        bbox=Bbox.from_bounds(0, 1 - height, 1, height),
    )

    table.auto_set_font_size(False)
    table.set_fontsize(FONT_SIZE)

    # Style the header, color the shaded values and left-align the weekday
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.3)
        if r == 0:
            cell.set_facecolor(HEADER_FILL)
            cell.set_text_props(ha="center")
        else:
            cell.set_text_props(color=texts[r - 1][c])
            if c == 1:
                cell.set_text_props(ha="left")


def draw_summary(ax: Axes, daily: pd.DataFrame, summary: pd.Series) -> None:
    """Draw the period table: start, end, number of days and average BP."""
    ax.axis("off")

    table = ax.table(
        cellText=[[
            format_date(daily.index[0]),
            format_date(daily.index[-1]), f"{summary['days']:.0f}",
            f"{summary['sys']:.1f}", f"{summary['dia']:.1f}"
        ]],
        colLabels=["Start Date", "End Date", "Count Days", "SYS", "DIA"],
        cellLoc="center",
        bbox=Bbox.from_bounds(0, 0, 1, 1),
    )

    table.auto_set_font_size(False)
    table.set_fontsize(FONT_SIZE + 1)

    # Style the header and bold the SYS and DIA averages
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.3)
        if r == 0:
            cell.set_facecolor(HEADER_FILL)
        elif c >= 3:
            cell.set_text_props(weight="bold")

    ax.set_title(
        "Average BP for filter range", loc="left", fontsize=FONT_SIZE + 1,
        style="italic"
    )


def draw_limits(ax: Axes) -> None:
    """Draw dashed SYS and DIA hypertension limits with one legend entry."""
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.axhline(
            stats.HOME_LIMIT[col], color=style["color"], linestyle=LIMIT_DASHES,
            linewidth=0.8
        )

    # Plot no data, only a grey legend entry shared by both lines
    ax.plot([], [], color="grey", linestyle=LIMIT_DASHES, linewidth=0.8,
            label="hypertension limit 135/85 (home)")


def y_limits(daily: pd.DataFrame) -> tuple[float, float]:
    """Return the fixed mmHg range, widened only if a value falls outside it."""
    low = min(Y_RANGE[0], daily["dia"].min() - 5)
    high = max(Y_RANGE[1], daily["sys"].max() + 5)
    return low, high


def style_axes(ax: Axes, daily: pd.DataFrame, title: str) -> None:
    """Apply the shared y scale, mmHg label, grid, legend and title."""
    ax.set_ylim(*y_limits(daily))
    ax.set_ylabel("mmHg", fontsize=FONT_SIZE + 1)
    ax.tick_params(labelsize=FONT_SIZE + 0.5)

    ax.grid(axis="y", linewidth=0.4, linestyle="--", color="#999999")
    ax.set_axisbelow(True)

    ax.legend(loc="upper right", ncols=3, fontsize=FONT_SIZE + 1)
    ax.set_title(title, fontsize=FONT_SIZE + 2, weight="bold")


#------------------------------------------------------------------------------
# - Locale: use MONTHS instead of strftime (avoids locale and %-d quirks).
#------------------------------------------------------------------------------
class MonthDayFormatter(Formatter):
    """Label date ticks as "Jun 5", with the year where it starts or changes."""

    def __call__(self, x: float, pos: int | None = None) -> str:
        d = mdates.num2date(x)
        return f"{MONTHS[d.month - 1]} {d.day}"

    def format_ticks(self, values: list[float]) -> list[str]:
        """Label all ticks at once, so each one can see the previous year."""
        years = [mdates.num2date(x).year for x in values]
        return [
            f"{self(x)}\n{year}" if i == 0 or year != years[i - 1] else self(x)
            for i, (x, year) in enumerate(zip(values, years, strict=True))
        ]


def draw_daily_chart(ax: Axes, daily: pd.DataFrame) -> None:
    """Plot daily average SYS and DIA over time."""
    days = pd.to_datetime(daily.index)
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.plot(
            days, daily[col], markersize=2.5, linewidth=1, label=col.upper(), **style
        )

    ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=8))
    ax.xaxis.set_major_formatter(MonthDayFormatter())

    draw_limits(ax)
    style_axes(ax, daily, "Daily average blood pressure")


#------------------------------------------------------------------------------
# - Range bars: span DIA -> SYS instead of zero-based bars cut off at 60 mmHg.
# - Years: show year under the first month and every January only.
# - Density: shrink caps and labels past 12 months to avoid overlap.
#------------------------------------------------------------------------------
def draw_monthly_chart(ax: Axes, daily: pd.DataFrame) -> None:
    """Draw one DIA-SYS range bar per month, with the average values at its ends."""
    monthly = stats.monthly_means(daily)
    x = list(range(len(monthly)))
    many = len(monthly) > 12

    ax.bar(
        x, monthly["sys"] - monthly["dia"], bottom=monthly["dia"], width=0.55,
        color=BAR_FILL, edgecolor="#808080", linewidth=0.5, zorder=2
    )

    # Cap each bar end and print its value above SYS and below DIA
    for col, style, va, dy in (
        ("sys", SYS_STYLE, "bottom", 3),
        ("dia", DIA_STYLE, "top", -3),
    ):
        ax.plot(
            x, monthly[col], linestyle="none", marker="_",
            markersize=12 if many else 22, markeredgewidth=2.5, color=style["color"],
            label=col.upper(), zorder=3
        )

        for i, value in zip(x, monthly[col], strict=True):
            ax.annotate(
                f"{round_half_up(value)}",
                (i, value),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va=va,
                fontsize=FONT_SIZE + (1 if many else 2.5),
                weight="bold",
                color=style["color"],
            )

    labels = [(
        f"{MONTHS[p.month - 1]}\n{p.year}"
        if i == 0 or p.month == 1 else MONTHS[p.month - 1]
    ) for i, p in enumerate(monthly.index)]
    ax.set_xticks(x, labels)
    ax.set_xlim(-0.6, len(x) - 0.4)

    # Replace the shared legend: two entries and smaller cap markers
    style_axes(ax, daily, "Monthly average blood pressure")
    ax.legend(loc="upper right", ncols=2, fontsize=FONT_SIZE + 1, markerscale=0.6)


def draw_header(fig: Figure, profile: dict[str, str], first: str, last: str) -> None:
    """Write the patient block on the left and the title on the right."""
    lines = [("Name:", profile.get("name", "")),
             ("Born:", format_date(str(profile.get("born", "")))),
             ("Device:", profile.get("device", ""))]
    for i, (label, value) in enumerate(lines):
        y = 0.958 - i * 0.014
        fig.text(0.12, y, label, ha="right", fontsize=FONT_SIZE + 2, weight="bold")
        fig.text(0.125, y, value, ha="left", fontsize=FONT_SIZE + 2)

    fig.text(
        0.95, 0.955, "Daily blood pressure", ha="right", fontsize=FONT_SIZE + 7,
        weight="bold"
    )

    fig.text(
        0.95, 0.932, f"{format_date(first)} – {format_date(last)}", ha="right",
        fontsize=FONT_SIZE + 3
    )


def footer(fig: Figure, page: int, total: int) -> None:
    """Write the creation date and page number at the bottom right."""
    fig.text(
        0.95, 0.022, f"Created {date.today():%Y-%m-%d} · page {page}/{total}",
        ha="right", fontsize=FONT_SIZE - 0.5, color="gray"
    )


#------------------------------------------------------------------------------
# BUILD REPORT
#------------------------------------------------------------------------------
# - Layout: add_axes() takes figure fractions (left, bottom, width, height).
# - Order: daily table lists newest day first (matching bp.csv).
#------------------------------------------------------------------------------
def build(master: pd.DataFrame, start: str, end: str, folder: DataDir) -> Path:
    """
    Write the PDF report for a date range to the reports folder.

    Args:
        master: Master table.
        start:  First date (YYYY-MM-DD), inclusive.
        end:    Last date (YYYY-MM-DD), inclusive.
        folder: Data folder with the profile and the reports folder.
    Returns:
        Path of the written PDF.
    Raises:
        ValueError: If there are no readings in the range.
    """
    daily = stats.daily_means(master, start, end)
    if daily.empty:
        raise ValueError(f"No readings between {start} and {end}.")

    summary = stats.describe(daily)
    rows = daily.iloc[::-1]

    # 1. Split the table into page blocks
    blocks = [rows.iloc[:FIRST_PAGE_ROWS]]
    rest = rows.iloc[FIRST_PAGE_ROWS:]
    per_page = NEXT_PAGE_ROWS * NEXT_PAGE_COLUMNS
    pages = [rest.iloc[i:i + per_page] for i in range(0, len(rest), per_page)]
    total = 1 + len(pages)

    folder.reports.mkdir(parents=True, exist_ok=True)
    path = folder.reports / f"BP_report_{daily.index[0]}_to_{daily.index[-1]}.pdf"
    with PdfPages(path, metadata={"Title": f"Blood pressure {start} to {end}"}) as pdf:
        # 2. First page: header, summary, charts, table start
        fig = Figure(figsize=A4)
        draw_header(fig, load_profile(folder.profile), daily.index[0], daily.index[-1])
        draw_table(fig.add_axes((0.05, 0.03, 0.32, 0.88)), blocks[0], FIRST_PAGE_ROWS)
        draw_summary(fig.add_axes((0.45, 0.875, 0.5, 0.03)), daily, summary)
        draw_daily_chart(fig.add_axes((0.47, 0.5, 0.49, 0.31)), daily)
        draw_monthly_chart(fig.add_axes((0.47, 0.07, 0.49, 0.33)), daily)
        footer(fig, 1, total)
        pdf.savefig(fig)

        # 3. Continuation pages: up to three table columns each
        for n, page in enumerate(pages, start=2):
            fig = Figure(figsize=A4)
            for c in range(NEXT_PAGE_COLUMNS):
                block = page.iloc[c * NEXT_PAGE_ROWS:(c + 1) * NEXT_PAGE_ROWS]
                if not block.empty:
                    ax = fig.add_axes((0.05 + c * 0.31, 0.04, 0.28, 0.92))
                    draw_table(ax, block, NEXT_PAGE_ROWS)

            footer(fig, n, total)
            pdf.savefig(fig)

    return path
