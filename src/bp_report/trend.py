"""
Render the long-term blood pressure trend report on one A4 landscape page.

The page has a chart of quarterly averages with their typical range, a strip
showing how many days were measured per quarter, and a table with one row per
year. All values are based on daily averages.
"""

import textwrap
from datetime import date
from pathlib import Path
from typing import cast

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.transforms import Bbox

from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.report import (
    DIA_STYLE,
    FONT_SIZE,
    HEADER_FILL,
    SYS_STYLE,
    draw_limits,
    format_date,
    load_profile,
    shade,
)
from bp_report.stats import round_half_up

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
A4_LANDSCAPE = (11.69, 8.27)  # Inches
SPARSE_YEAR_DAYS = 30  # Years with fewer measured days are greyed out
ROW_HEIGHT = 0.032  # Table row height as a fraction of the page height

# Yearly averages vary far less than single days, so the table uses a narrower
# scale than the daily report; the hypertension limit stays in the middle.
YEAR_SHADE_RANGE = {"sys": (120, 150), "dia": (75, 95)}


#------------------------------------------------------------------------------
# CHARTS & TABLE
#------------------------------------------------------------------------------
def quarter_centers(quarters: pd.DataFrame) -> pd.DatetimeIndex:
    """Return the middle date of each quarter, used as its x position."""
    index = cast(pd.PeriodIndex, quarters.index)
    return index.to_timestamp(how="start") + pd.Timedelta(days=45)


#------------------------------------------------------------------------------
# - Placement: plot each quarter at its midpoint; NA quarters break the line.
#------------------------------------------------------------------------------
def draw_trend_chart(ax: Axes, quarters: pd.DataFrame) -> None:
    """Plot quarterly SYS and DIA averages with their percentile 25-75 band."""
    x = quarter_centers(quarters)
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.fill_between(
            x, quarters[f"{col}_q1"], quarters[f"{col}_q3"], color=style["color"],
            alpha=0.18, linewidth=0
        )
        ax.plot(
            x, quarters[col], markersize=4, linewidth=1.5,
            label=f"{col.upper()} quarterly average", **style
        )

    # Add one grey legend entry for both bands, then the limit lines
    ax.fill_between([], [], color="grey", alpha=0.3, label="percentile 25–75 band")
    draw_limits(ax)

    ax.set_ylim(60, 180)
    ax.set_ylabel("mmHg", fontsize=FONT_SIZE + 2)
    ax.grid(axis="y", linewidth=0.4, linestyle="--", color="#999999")
    ax.grid(axis="x", which="major", linewidth=0.4, color="#cccccc")
    ax.tick_params(labelsize=FONT_SIZE + 1.5, labelbottom=False)

    ax.legend(loc="upper left", ncols=4, fontsize=FONT_SIZE + 1.5)
    ax.set_title(
        "Quarterly average blood pressure", fontsize=FONT_SIZE + 3, weight="bold"
    )


def draw_coverage(ax: Axes, quarters: pd.DataFrame) -> None:
    """Draw a bar per quarter with the number of measured days."""
    days = quarters["days"].fillna(0)
    bars = ax.bar(quarter_centers(quarters), days, width=70, color="#bdbdbd")

    # Label only quarters with data; leave headroom above the tallest bar
    ax.bar_label(
        bars,
        labels=[f"{d:.0f}" if d else "" for d in days],
        fontsize=FONT_SIZE,
        padding=1,
    )

    ax.set_ylim(0, days.max() * 1.35)
    ax.set_yticks([])
    ax.set_ylabel("days", fontsize=FONT_SIZE + 1)

    # Label years at their start, with minor ticks at the other quarters
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_minor_locator(mdates.MonthLocator(bymonth=(4, 7, 10)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.tick_params(labelsize=FONT_SIZE + 2)
    for label in ax.get_xticklabels():
        label.set_horizontalalignment("left")

    ax.grid(axis="x", which="major", linewidth=0.4, color="#cccccc")
    ax.set_title("Measured days per quarter", fontsize=FONT_SIZE + 1, loc="left")


def signed(value: float) -> str:
    """Format a change with an explicit sign, e.g. "+2.1" or "−0.6"."""
    return f"{value:+.1f}".replace("-", "−")


#------------------------------------------------------------------------------
# - Change: compare each year against the previous year with data.
# - Sparse years: grey out rows with fewer than SPARSE_YEAR_DAYS days.
#------------------------------------------------------------------------------
def draw_year_table(ax: Axes, years: pd.DataFrame) -> None:
    """Draw the yearly summary table."""
    ax.axis("off")

    years = years.dropna(subset=["days"])
    years = years.assign(sys_change=years["sys"].diff(), dia_change=years["dia"].diff())

    cells, fills, texts = [], [], []
    for period, row in years.iterrows():
        period = cast(pd.Period, period)
        cells.append([
            str(period.year),
            f"{row['days']:.0f}",
            f"{row['sys']:.1f}",
            f"{row['dia']:.1f}",
            (
                "" if pd.isna(row["sys_change"]) else
                f"{signed(row['sys_change'])} / {signed(row['dia_change'])}"
            ),
            f"{round_half_up(row['sys_q1'])}–{round_half_up(row['sys_q3'])} / "
            f"{round_half_up(row['dia_q1'])}–{round_half_up(row['dia_q3'])}",
            f"{row['sys_high'] * 100:.0f} % / {row['dia_high'] * 100:.0f} %",
        ])

        # Shade only the SYS and DIA cells; grey out the rest of sparse years
        sys_fill, sys_text = shade(row["sys"], "sys", YEAR_SHADE_RANGE)
        dia_fill, dia_text = shade(row["dia"], "dia", YEAR_SHADE_RANGE)
        fills.append(["white", "white", sys_fill, dia_fill, "white", "white", "white"])
        grey = "#8a8a8a" if row["days"] < SPARSE_YEAR_DAYS else "black"
        texts.append([grey, grey, sys_text, dia_text, grey, grey, grey])

    # Convert the fixed row height from page to axes units, anchored at the top
    height = (len(cells) + 1) * ROW_HEIGHT / ax.get_position().height
    table = ax.table(
        cellText=cells,
        cellColours=fills,
        colLabels=[
            "Year", "Measured days", "SYS", "DIA", "Change vs previous year",
            "Percentile 25–75 (SYS / DIA)", "SYS ≥ 135 / DIA ≥ 85"
        ],
        colWidths=[0.08, 0.12, 0.09, 0.09, 0.18, 0.23, 0.16],
        cellLoc="center",
        bbox=Bbox.from_bounds(0, 1 - height, 1, height),
    )

    table.auto_set_font_size(False)
    table.set_fontsize(FONT_SIZE + 2)

    # Style the header, apply text colors and bold the SYS and DIA averages
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.4)
        if r == 0:
            cell.set_facecolor(HEADER_FILL)
            cell.set_text_props(weight="bold")
        else:
            cell.set_text_props(color=texts[r - 1][c])
            if c in (2, 3):
                cell.set_text_props(weight="bold")


def draw_header(fig: Figure, profile: dict[str, str], first: str, last: str) -> None:
    """Write the patient block on the left and the title on the right."""
    who = [("Name:", profile.get("name", "")),
           ("Born:", format_date(str(profile.get("born", "")))),
           ("Device:", profile.get("device", ""))]

    for i, (label, value) in enumerate(who):
        y = 0.955 - i * 0.02
        fig.text(0.115, y, label, ha="right", fontsize=FONT_SIZE + 2, weight="bold")
        fig.text(0.12, y, value, ha="left", fontsize=FONT_SIZE + 2)

    fig.text(
        0.96, 0.95, "Long-term blood pressure trend", ha="right",
        fontsize=FONT_SIZE + 7, weight="bold"
    )

    fig.text(
        0.96, 0.92, f"{format_date(first)} – {format_date(last)}", ha="right",
        fontsize=FONT_SIZE + 3
    )


FOOTNOTE = (
    "All values are averages of daily averages, so every measured day counts "
    "once. Percentile 25–75: half of the measured days lie between these "
    "values. SYS ≥ 135 / DIA ≥ 85: share of days at or above the hypertension "
    "limit for home measurement (ESH guidelines; 140/90 applies in the office)."
)


#------------------------------------------------------------------------------
# BUILD TREND
#------------------------------------------------------------------------------
# - Layout: add_axes() takes figure fractions (left, bottom, width, height).
# - Alignment: coverage strip shares x-axis with chart so quarters line up.
#------------------------------------------------------------------------------
def build(
    master: pd.DataFrame, first: int | None, last: int | None, folder: DataDir
) -> Path:
    """
    Write the long-term trend report for a range of years.

    Args:
        master: Master table.
        first:  First year, inclusive; None means the first year with data.
        last:   Last year, inclusive; None means the last year with data.
        folder: Data folder with the profile and the reports folder.
    Returns:
        Path of the written PDF.
    Raises:
        ValueError: If there are no readings in the range.
    """
    # 1. Summarize the daily averages per quarter and per year
    start = f"{first}-01-01" if first else None
    end = f"{last}-12-31" if last else None
    daily = stats.daily_means(master, start, end)
    if daily.empty:
        raise ValueError("No readings in the selected years.")

    quarters = stats.summarize(daily, "Q")
    years = stats.summarize(daily, "Y")

    # 2. Lay out the page: header, chart with coverage strip, table, footnote
    fig = Figure(figsize=A4_LANDSCAPE)
    draw_header(fig, load_profile(folder.profile), daily.index[0], daily.index[-1])

    chart = fig.add_axes((0.06, 0.47, 0.9, 0.39))
    strip = fig.add_axes((0.06, 0.36, 0.9, 0.07), sharex=chart)
    draw_trend_chart(chart, quarters)
    draw_coverage(strip, quarters)
    chart.set_xlim(quarters.index[0].start_time, quarters.index[-1].end_time)

    draw_year_table(fig.add_axes((0.06, 0.07, 0.9, 0.24)), years)

    fig.text(
        0.06, 0.045, textwrap.fill(FOOTNOTE, 190), fontsize=FONT_SIZE, color="#555555"
    )

    fig.text(
        0.96, 0.026, f"Created {date.today():%Y-%m-%d}", ha="right",
        fontsize=FONT_SIZE - 0.5, color="gray"
    )

    # 3. Save the page
    folder.reports.mkdir(parents=True, exist_ok=True)
    path = folder.reports / f"BP_trend_{daily.index[0][:4]}_to_{daily.index[-1][:4]}.pdf"
    with PdfPages(path, metadata={"Title": "Long-term blood pressure trend"}) as pdf:
        pdf.savefig(fig)

    return path
