"""
Render the blood pressure PDF report for a date range.

Page 1 shows the patient header, period overview dashboard, daily and monthly
charts (sharing the same y scale and month ticks), and a monthly summary table.
Further pages list daily averages in three columns, newest day first.

Colors are chosen to stay readable on black-and-white printers too: the table
shading gets steadily darker with higher pressure, and SYS/DIA differ in
lightness and marker shape.
"""

from datetime import date
from pathlib import Path
from typing import Any, cast

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle
from matplotlib.transforms import Bbox

from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.report_common import (
    A4,
    AXIS_LEFT,
    BAR_EDGE,
    BAR_FILL,
    CONTENT_W,
    DIA_STYLE,
    FONT_HUGE,
    FONT_LARGE,
    FONT_NORMAL,
    FONT_SMALL,
    FONT_TINY,
    HEADER_FILL,
    MARGIN_X,
    MONTHS,
    RIGHT_EDGE,
    SPARSE_BAR_EDGE,
    SPARSE_BAR_FILL,
    SYS_STYLE,
    WEEKDAYS,
    MonthYearFormatter,
    draw_footer,
    draw_footnote,
    draw_header,
    draw_limits,
    draw_period_table,
    draw_rich_text,
    draw_rule,
    format_date,
    format_long_date,
    load_profile,
    shade,
    y_limits,
)
from bp_report.stats import HOME_LIMIT, round_half_up

#------------------------------------------------------------------------------
# CONSTANTS & STYLES
#------------------------------------------------------------------------------
NEXT_PAGE_ROWS = 74
NEXT_PAGE_COLUMNS = 3
MIN_ROLLING_DENSITY = 0.35  # Min measured-day share to draw a segment's rolling avg

MARKER_STYLES: dict[str, dict[str, Any]] = {
    "sys": {
        "color": SYS_STYLE["color"],
        "marker": "o"
    },
    "dia": {
        "color": DIA_STYLE["color"],
        "marker": "o",
        "markerfacecolor": "white"
    },
}

CARD_FILL = "#f6f8fb"
CARD_BORDER = "#c5d1e0"
ACCENT_LINE = "#5b7494"
META_FILL = "#f7f8fa"


#------------------------------------------------------------------------------
# HELPERS
#------------------------------------------------------------------------------
def format_ihb(flags: dict[str, tuple[int, int]]) -> str:
    """Format irregular heartbeat count as "3 / 461 readings" or "unknown"."""
    if "ihb" not in flags:
        return "unknown"

    flagged, known = flags["ihb"]
    return f"{flagged} / {known} readings"


#------------------------------------------------------------------------------
# - Gaps: split measured days wherever consecutive readings are > max_gap apart.
#------------------------------------------------------------------------------
def split_segments(daily: pd.DataFrame, max_gap: int) -> list[pd.DataFrame]:
    """Split daily averages into contiguous segments separated by > max_gap."""
    measured = daily[["sys", "dia"]].copy()
    measured.index = pd.to_datetime(measured.index)
    seg_ids = measured.index.to_series().diff().dt.days.gt(max_gap).cumsum()
    return [seg for _, seg in measured.groupby(seg_ids)]


#------------------------------------------------------------------------------
# HEADERS & FOOTER
#------------------------------------------------------------------------------
def draw_continuation_header(
    fig: Figure, profile: dict[str, str], first: str, last: str
) -> None:
    """Write a compact one-line header on daily table continuation pages."""
    if name := profile.get("name", ""):
        draw_rich_text(
            fig, MARGIN_X, 0.960, [("Name: ", "bold"), name], fontsize=FONT_LARGE
        )

    period = f"{format_long_date(first)} – {format_long_date(last)}"
    draw_rich_text(
        fig, RIGHT_EDGE, 0.960, [("Daily averages: ", "bold"), period], ha="right",
        va="center", fontsize=FONT_LARGE
    )

    draw_rule(fig, 0.948, MARGIN_X, RIGHT_EDGE)


#------------------------------------------------------------------------------
# OVERVIEW DASHBOARD
#------------------------------------------------------------------------------
def draw_overview(
    ax: Axes,
    summary: pd.Series,
    ov: stats.PeriodOverview,
    start: str,
    end: str,
) -> None:
    """Draw three uniform KPI cards above a two-row metadata strip."""
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # 1. Three equal-width KPI cards across the top 62%
    card_y, card_h, gap = 0.36, 0.62, 0.018
    card_w = (1 - 2 * gap) / 3
    cards = [
        (
            "AVERAGE BP  (mmHg)",
            f"{summary['sys']:.1f}  /  {summary['dia']:.1f}",
            f"mean of {ov.days} daily averages",
        ),
        (
            "PERCENTILE 25–75  (mmHg)",
            f"{round_half_up(summary['sys_q1'])}–{round_half_up(summary['sys_q3'])}  /  "
            f"{round_half_up(summary['dia_q1'])}–{round_half_up(summary['dia_q3'])}",
            "middle half of measured days",
        ),
        (
            f"DAYS  ≥{HOME_LIMIT['sys']} / ≥{HOME_LIMIT['dia']}",
            f"{summary['sys_high'] * 100:.0f} %  /  {summary['dia_high'] * 100:.0f} %",
            "ESH home hypertension limit",
        ),
    ]

    for i, (title, value, caption) in enumerate(cards):
        x = i * (card_w + gap)
        cx = x + card_w / 2
        ax.add_patch(
            Rectangle((x, card_y), card_w, card_h, facecolor=CARD_FILL,
                      edgecolor=CARD_BORDER, linewidth=0.7)
        )
        ax.add_patch(
            Rectangle((x, card_y + card_h - 0.032), card_w, 0.032,
                      facecolor=ACCENT_LINE, edgecolor="none")
        )
        ax.text(
            cx, card_y + card_h * 0.78, title, ha="center", va="center",
            fontsize=FONT_NORMAL, weight="bold", color="#405064"
        )
        ax.text(
            cx, card_y + card_h * 0.45, value, ha="center", va="center_baseline",
            fontsize=FONT_HUGE, weight="bold", color="#1c2430"
        )
        ax.text(
            cx, card_y + card_h * 0.14, caption, ha="center", va="center",
            fontsize=FONT_SMALL, color="#555555"
        )

    # 2. Metadata strip underneath: period and readings on the left, IHB on the right
    strip_h = 0.29
    ax.add_patch(
        Rectangle((0, 0), 1, strip_h, facecolor=META_FILL, edgecolor=CARD_BORDER,
                  linewidth=0.6)
    )
    meta_rows = [
        (0.018, 0.20, 0.095, "Period:", f"{start} to {end} ({ov.span_days} days)"),
        (
            0.018,
            0.085,
            0.095,
            "Readings:",
            f"{ov.readings} on {ov.days} / {ov.span_days} days "
            f"({ov.coverage * 100:.0f} %)",
        ),
    ]
    for mx, my, offset, label, value in meta_rows:
        ax.text(
            mx, my, label, ha="left", va="center_baseline", fontsize=FONT_NORMAL,
            weight="bold", color="#303c4d"
        )
        ax.text(
            mx + offset, my, value, ha="left", va="center_baseline",
            fontsize=FONT_NORMAL, color="#333333"
        )

    draw_rich_text(
        ax, 0.555, 0.20, [("Irregular heartbeat: ", "bold #303c4d"),
                          format_ihb(ov.flags)], fontsize=FONT_NORMAL, color="#333333"
    )


#------------------------------------------------------------------------------
# CHARTS
#------------------------------------------------------------------------------
def style_axes(
    ax: Axes,
    daily: pd.DataFrame,
    title: str,
    show_ylabel: bool = True,
    legend_size: float = FONT_TINY,
) -> None:
    """Apply the shared y scale, mmHg label, grid, legend and title."""
    ax.set_ylim(*y_limits(daily))
    if show_ylabel:
        ax.set_ylabel("mmHg", fontsize=FONT_SMALL)
    ax.tick_params(labelsize=FONT_SMALL)

    ax.grid(axis="y", linewidth=0.4, linestyle="--", color="#999999")
    ax.set_axisbelow(True)

    ax.legend(loc="upper right", ncols=3, fontsize=legend_size, framealpha=0.92)
    ax.set_title(title, fontsize=FONT_NORMAL + 0.5, weight="bold", pad=6)


#------------------------------------------------------------------------------
# - Gaps: max_gap scales with the rolling window (5d for 7d, 8d for 14d).
# - Gating: draw rolling avg only on segments >= 2 * window days long, with
#   >= window measured days and >= MIN_ROLLING_DENSITY coverage.
# - Sparse segments: faint cluster lines + crisp markers (Style A).
# - Ticks: snap xlim to full calendar months to match the monthly bar chart.
#------------------------------------------------------------------------------
def draw_daily_chart(
    ax: Axes, daily: pd.DataFrame, monthly: pd.DataFrame, start: str, end: str
) -> None:
    """Plot gap-aware daily values with gated rolling-average segments."""
    span_days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1

    # Split data into segments
    window = 7 if span_days <= 120 else 14
    max_gap = 5 if window == 7 else 8
    segments = split_segments(daily, max_gap)
    ms = 2.6 if span_days <= 120 else 2.3

    draw_limits(ax, zorder=1.5)

    has_rolling = False
    for seg in segments:
        seg_span = (seg.index[-1] - seg.index[0]).days + 1
        qualifies = (
            seg_span >= 2 * window and len(seg) >= window
            and len(seg) / seg_span >= MIN_ROLLING_DENSITY
        )

        # Plot segment with rolling-avg (no markers)
        if qualifies:
            has_rolling = True
            cal = seg.reindex(pd.date_range(seg.index[0], seg.index[-1], freq="D"))
            roll = cal.rolling(f"{window}D", min_periods=1, center=True).mean()

            for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
                ax.plot(
                    seg.index, seg[col], linewidth=0.75, alpha=0.38,
                    color=style["color"], zorder=2.2, solid_capstyle="round"
                )
                ax.plot(
                    roll.index, roll[col], linewidth=1.75, alpha=1,
                    color=style["color"], zorder=3.2, solid_capstyle="round"
                )

        # Plot sparse data with markers (no rolling-avg)
        else:
            for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
                ax.plot(
                    seg.index, seg[col], linewidth=0.75, alpha=0.35,
                    color=style["color"], zorder=2.2, solid_capstyle="round"
                )
                ax.plot(
                    seg.index, seg[col], linestyle="none", markersize=ms, alpha=1,
                    zorder=3.4, **MARKER_STYLES[col]
                )

    # Snap xlim to full calendar months so every month tick matches the monthly chart
    periods = cast(pd.PeriodIndex, monthly.index)
    ax.set_xlim(
        float(mdates.date2num(periods[0].start_time)),
        float(mdates.date2num(pd.Timestamp(periods[-1].end_time.date()))),
    )

    title = (
        f"Daily blood pressure ({window}-day rolling avg)"
        if has_rolling else "Daily blood pressure"
    )
    style_axes(ax, daily, title, legend_size=FONT_TINY)

    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
    ax.xaxis.set_major_formatter(MonthYearFormatter())

    # Major grid
    ax.grid(axis="x", which="major", linestyle="--", linewidth=0.4, color="#cccccc")
    ax.grid(axis="y", which="major", linestyle="--", linewidth=0.4, color="#cccccc")

    label_size = FONT_TINY - 0.5 if span_days > 250 else FONT_SMALL
    ax.tick_params(
        axis="x",
        which="major",
        length=4.5 if span_days <= 120 else 3.5,
        width=0.8,
        pad=3.5,
        labelsize=label_size,
    )
    if span_days <= 120:
        ax.xaxis.set_minor_locator(mdates.DayLocator(bymonthday=(8, 16, 23)))
        ax.tick_params(axis="x", which="minor", length=2.2, width=0.6)

    # Build a compact legend matching rolling vs. marker-only mode
    handles, labels = [], []
    if has_rolling:
        for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
            h, = ax.plot([], [], color=style["color"], linewidth=1.75)
            handles.append(h)
            labels.append(col.upper())
        h_daily, = ax.plot([], [], color="grey", alpha=0.55, linewidth=0.85)
        handles.append(h_daily)
        labels.append("daily")
    else:
        for col in ("sys", "dia"):
            h, = ax.plot([], [], linestyle="none", markersize=3.2, **MARKER_STYLES[col])
            handles.append(h)
            labels.append(col.upper())

    raw_handles, raw_labels = ax.get_legend_handles_labels()
    for h, lbl in zip(raw_handles, raw_labels, strict=True):
        if lbl.startswith("hypertension limit"):
            handles.append(h)
            labels.append(f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}")
            break

    ax.legend(
        handles, labels, loc="upper right", ncols=len(handles), fontsize=FONT_TINY,
        framealpha=0.92, columnspacing=0.9, handletextpad=0.4
    )


#------------------------------------------------------------------------------
# - Range bars: span DIA -> SYS instead of zero-based bars cut off at 60 mmHg.
# - Caps: hlines match exact bar widths regardless of how many months are shown.
# - Sparse months: dashed pale bars and muted labels mark < 25 % coverage.
# - Shared y: hides left tick labels and ticks to pair cleanly with daily chart.
#------------------------------------------------------------------------------
def draw_monthly_chart(ax: Axes, daily: pd.DataFrame, monthly: pd.DataFrame) -> None:
    """Draw one DIA–SYS range bar per month, with average values at its ends."""
    periods = cast(pd.PeriodIndex, monthly.index)
    n = len(periods)
    crowded = n > 8
    many = n > 6
    width = 0.58 if crowded else 0.55
    label_size = FONT_TINY - 0.5 if crowded else (FONT_SMALL if many else FONT_LARGE)

    first = date.fromisoformat(str(daily.index[0]))
    last = date.fromisoformat(str(daily.index[-1]))

    draw_limits(ax, zorder=1.5)
    has_sparse = False
    for i, (period_obj, row) in enumerate(monthly.iterrows()):
        if pd.isna(row["days"]):
            continue

        period = cast(pd.Period, period_obj)
        sparse = stats.is_sparse(
            float(row["days"]),
            max(period.start_time.date(), first),
            min(period.end_time.date(), last),
        )
        has_sparse |= sparse

        cx = i + 0.5
        rect = Rectangle(
            (cx - width / 2, float(row["dia"])),
            width,
            float(row["sys"] - row["dia"]),
            facecolor=SPARSE_BAR_FILL if sparse else BAR_FILL,
            edgecolor=SPARSE_BAR_EDGE if sparse else BAR_EDGE,
            linestyle="--" if sparse else "-",
            linewidth=0.55 if sparse else 0.45,
            zorder=2.0,
        )
        ax.add_patch(rect)

        for col, style, va, dy in (
            ("sys", SYS_STYLE, "bottom", 3),
            ("dia", DIA_STYLE, "top", -3),
        ):
            val = float(row[col])
            ax.hlines(
                val, cx - width / 2, cx + width / 2, color=style["color"],
                linewidth=2.0 if crowded else 2.2, alpha=0.45 if sparse else 1.0,
                zorder=3.0
            )
            ax.annotate(
                f"{round_half_up(val)}",
                (cx, val),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va=va,
                fontsize=label_size,
                weight="bold",
                color=style["color"],
                alpha=0.55 if sparse else 1.0,
                zorder=4.0,
                bbox={
                    "facecolor": "white",
                    "edgecolor": "none",
                    "pad": 0.45,
                    "alpha": 0.88,
                },
            )

    labels = [(
        f"{MONTHS[p.month - 1]}\n{p.year}"
        if i == 0 or p.month == 1 else MONTHS[p.month - 1]
    ) for i, p in enumerate(periods)]
    ax.set_xticks(list(range(n)), labels)
    ax.set_xlim(0, n)

    style_axes(
        ax, daily, "Monthly average blood pressure", show_ylabel=False,
        legend_size=FONT_TINY
    )

    # Major grid
    ax.grid(axis="x", which="major", linestyle="--", linewidth=0.4, color="#cccccc")
    ax.grid(axis="y", which="major", linestyle="--", linewidth=0.4, color="#cccccc")

    ax.tick_params(axis="y", length=0, labelleft=False)
    ax.tick_params(
        axis="x",
        length=4.5 if n <= 5 else 3.5,
        width=0.8,
        pad=3.5,
        labelsize=FONT_TINY - 0.5 if crowded else FONT_SMALL,
    )

    handles, legend_labels = [], []
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        h, = ax.plot([], [], color=style["color"], linewidth=2.2)
        handles.append(h)
        legend_labels.append(col.upper())

    raw_handles, raw_labels = ax.get_legend_handles_labels()
    for h, lbl in zip(raw_handles, raw_labels, strict=True):
        if lbl.startswith("hypertension limit"):
            handles.append(h)
            legend_labels.append(f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}")
            break

    if has_sparse:
        handles.append(
            Patch(
                facecolor=SPARSE_BAR_FILL, edgecolor=SPARSE_BAR_EDGE, linestyle="--",
                linewidth=0.8
            )
        )
        legend_labels.append("sparse (<25 % days)")

    ax.legend(
        handles, legend_labels, loc="upper right", ncols=len(handles),
        fontsize=FONT_TINY, framealpha=0.92, columnspacing=0.9, handletextpad=0.4
    )


#------------------------------------------------------------------------------
# TABLES
#------------------------------------------------------------------------------
# - Height: fix row height by page capacity so short tables don't stretch.
# - Centering: use center_baseline so digit cells don't sit slightly high.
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
            format_date(day), weekday, f"{row['count']:.0f}",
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
    table.set_fontsize(FONT_SMALL)

    # Style the header, color the shaded values and left-align the weekday
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.3)
        cell.set_text_props(va="center_baseline")
        if r == 0:
            cell.set_facecolor(HEADER_FILL)
            cell.set_text_props(ha="center")
        else:
            cell.set_text_props(color=texts[r - 1][c])
            if c == 1:
                cell.set_text_props(ha="left")


def draw_daily_columns(
    fig: Figure,
    rows: pd.DataFrame,
    bottom: float,
    height: float,
    capacity: int,
) -> None:
    """Draw up to three side-by-side daily table blocks across the page."""
    col_w = 0.278
    gap = (CONTENT_W - NEXT_PAGE_COLUMNS * col_w) / (NEXT_PAGE_COLUMNS - 1)
    for c in range(NEXT_PAGE_COLUMNS):
        block = rows.iloc[c * capacity:(c + 1) * capacity]
        if not block.empty:
            ax = fig.add_axes((MARGIN_X + c * (col_w + gap), bottom, col_w, height))
            draw_table(ax, block, capacity)


#------------------------------------------------------------------------------
# BUILD REPORT
#------------------------------------------------------------------------------
# - Page 1: header, KPI overview, side-by-side charts, monthly summary table.
# - Continuation pages: daily averages in three columns, newest day first.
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
    ov = stats.overview(master, daily, start, end)
    monthly = stats.summarize(daily, "M")
    profile = load_profile(folder.profile)
    device = profile.get("device") or ", ".join(
        name for name in ov.devices if name != "unknown"
    )
    rows = daily.iloc[::-1]

    per_page = NEXT_PAGE_ROWS * NEXT_PAGE_COLUMNS
    pages = [rows.iloc[i:i + per_page] for i in range(0, len(rows), per_page)]
    total = 1 + len(pages)

    folder.reports.mkdir(parents=True, exist_ok=True)
    path = folder.reports / f"BP_report_{daily.index[0]}_to_{daily.index[-1]}.pdf"

    with PdfPages(path, metadata={"Title": f"Blood pressure {start} to {end}"}) as pdf:
        # Page 1
        fig = Figure(figsize=A4)
        draw_header(
            fig,
            profile,
            title="Blood pressure report",
            subtitle=f"{format_long_date(start)} – {format_long_date(end)}",
            left=MARGIN_X,
            right=RIGHT_EDGE,
            device=device,
        )
        draw_overview(
            fig.add_axes((MARGIN_X, 0.766, CONTENT_W, 0.135)), summary, ov, start, end
        )

        # Charts
        daily_ax = fig.add_axes((AXIS_LEFT, 0.460, 0.448, 0.262))
        monthly_ax = fig.add_axes((0.559, 0.460, RIGHT_EDGE - 0.559, 0.262),
                                  sharey=daily_ax)
        draw_daily_chart(daily_ax, daily, monthly, start, end)
        draw_monthly_chart(monthly_ax, daily, monthly)

        # Monthly summary table
        draw_period_table(
            fig.add_axes((MARGIN_X, 0.095, CONTENT_W, 0.305)),
            daily,
            monthly,
            title="Monthly summary",
            period_label="Period",
            period_format="%Y-%b",
        )

        draw_footnote(fig, MARGIN_X)
        draw_footer(fig, MARGIN_X, RIGHT_EDGE, page=1, total=total)
        pdf.savefig(fig)

        # Continuation pages: daily averages in three columns
        for n, page in enumerate(pages, start=2):
            fig = Figure(figsize=A4)
            draw_continuation_header(fig, profile, start, end)
            draw_daily_columns(fig, page, 0.045, 0.880, NEXT_PAGE_ROWS)
            draw_footer(fig, MARGIN_X, RIGHT_EDGE, page=n, total=total)
            pdf.savefig(fig)

    return path
