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
from typing import cast

import matplotlib.dates as mdates
import pandas as pd
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.transforms import Bbox

from bp_report import report_common as rc
from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.report_style import COLOR, FONT, PAGE, SERIES
from bp_report.stats import HOME_LIMIT, round_half_up

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
NEXT_PAGE_ROWS = 74
NEXT_PAGE_COLUMNS = 3
MIN_ROLLING_DENSITY = 0.35  # Min measured-day share to draw a segment's rolling avg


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
        rc.draw_rich_text(
            fig, PAGE.margin_x, 0.960, [("Name: ", "bold"), name], fontsize=FONT.large
        )

    period = f"{rc.format_long_date(first)} – {rc.format_long_date(last)}"
    rc.draw_rich_text(
        fig, PAGE.right_edge, 0.960, [("Daily averages: ", "bold"), period], ha="right",
        va="center", fontsize=FONT.large
    )

    rc.draw_rule(fig, 0.948, PAGE.margin_x, PAGE.right_edge)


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
            Rectangle((x, card_y), card_w, card_h, facecolor=COLOR.card_fill,
                      edgecolor=COLOR.card_border, linewidth=0.7)
        )
        ax.add_patch(
            Rectangle((x, card_y + card_h - 0.032), card_w, 0.032,
                      facecolor=COLOR.card_accent, edgecolor="none")
        )
        ax.text(
            cx, card_y + card_h * 0.78, title, ha="center", va="center",
            fontsize=FONT.normal, weight="bold", color=COLOR.card_title
        )
        ax.text(
            cx, card_y + card_h * 0.45, value, ha="center", va="center_baseline",
            fontsize=FONT.huge, weight="bold", color=COLOR.text
        )
        ax.text(
            cx, card_y + card_h * 0.14, caption, ha="center", va="center",
            fontsize=FONT.small, color=COLOR.text_muted
        )

    # 2. Metadata strip underneath: period and readings on the left, IHB on the right
    strip_h = 0.29
    ax.add_patch(
        Rectangle((0, 0), 1, strip_h, facecolor=COLOR.meta_fill,
                  edgecolor=COLOR.card_border, linewidth=0.6)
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
            mx, my, label, ha="left", va="center_baseline", fontsize=FONT.normal,
            weight="bold", color=COLOR.text_label
        )
        ax.text(
            mx + offset, my, value, ha="left", va="center_baseline",
            fontsize=FONT.normal, color=COLOR.text_secondary
        )

    rc.draw_rich_text(
        ax, 0.555, 0.20, [("Irregular heartbeat: ", f"bold {COLOR.text_label}"),
                          format_ihb(ov.flags)], fontsize=FONT.normal,
        color=COLOR.text_secondary
    )


#------------------------------------------------------------------------------
# CHARTS
#------------------------------------------------------------------------------
def style_axes(
    ax: Axes,
    daily: pd.DataFrame,
    title: str,
    show_ylabel: bool = True,
) -> None:
    """Apply the shared y scale, mmHg label, major grid and title."""
    ax.set_ylim(*rc.y_limits(daily))
    if show_ylabel:
        ax.set_ylabel("mmHg", fontsize=FONT.small)
    ax.tick_params(labelsize=FONT.small)

    rc.apply_grid(ax)
    ax.set_title(title, fontsize=FONT.normal + 0.5, weight="bold", pad=6)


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

    # 1. Choose rolling window and split readings into gap-bounded segments
    span_days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    window = 7 if span_days <= 120 else 14
    max_gap = 5 if window == 7 else 8
    ms = 2.6 if span_days <= 120 else 2.3
    segments = split_segments(daily, max_gap)

    # 2. Plot limits, rolling curves and sparse-segment markers
    limit_handle, limit_label = rc.draw_limits(ax, zorder=1.5)

    has_rolling = False
    for seg in segments:
        seg_span = (seg.index[-1] - seg.index[0]).days + 1
        qualifies = (
            seg_span >= 2 * window and len(seg) >= window
            and len(seg) / seg_span >= MIN_ROLLING_DENSITY
        )

        if qualifies:
            # Dense segment: faint daily line under bold rolling average
            has_rolling = True
            cal = seg.reindex(pd.date_range(seg.index[0], seg.index[-1], freq="D"))
            roll = cal.rolling(f"{window}D", min_periods=1, center=True).mean()
            for col, s in SERIES.items():
                ax.plot(
                    seg.index, seg[col], linewidth=0.75, alpha=0.38, color=s.color,
                    zorder=2.2, solid_capstyle="round"
                )
                ax.plot(
                    roll.index, roll[col], linewidth=1.75, alpha=1, color=s.color,
                    zorder=3.2, solid_capstyle="round"
                )
        else:
            # Sparse segment: faint cluster line with crisp markers
            for col, s in SERIES.items():
                ax.plot(
                    seg.index, seg[col], linewidth=0.75, alpha=0.35, color=s.color,
                    zorder=2.2, solid_capstyle="round"
                )
                ax.plot(seg.index, seg[col], alpha=0.8, zorder=3.4, **s.marker_kwargs(ms))

    # 3. Configure axes, calendar-month ticks, grid and title
    title = (
        f"Daily blood pressure ({window}-day rolling avg)"
        if has_rolling else "Daily blood pressure"
    )
    style_axes(ax, daily, title)

    periods = cast(pd.PeriodIndex, monthly.index)
    ax.set_xlim(
        float(mdates.date2num(periods[0].start_time)),
        float(mdates.date2num(pd.Timestamp(periods[-1].end_time.date()))),
    )
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
    ax.xaxis.set_major_formatter(rc.MonthYearFormatter())

    label_size = FONT.tiny - 0.5 if span_days > 250 else FONT.small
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

    # 4. Build legend matching rolling vs. marker-only mode
    handles: list[Artist] = []
    labels: list[str] = []
    if has_rolling:
        for _, s in SERIES.items():
            h, = ax.plot([], [], color=s.color, linewidth=1.75)
            handles.append(h)
            labels.append(s.label)
        h_daily, = ax.plot([], [], color=COLOR.limit_legend, alpha=0.55, linewidth=0.85)
        handles.append(h_daily)
        labels.append("daily")
    else:
        for _, s in SERIES.items():
            h, = ax.plot([], [], **s.marker_kwargs(3.2))
            handles.append(h)
            labels.append(s.label)

    handles.append(limit_handle)
    labels.append(limit_label)
    rc.apply_legend(ax, handles, labels)


#------------------------------------------------------------------------------
# - Range bars: span DIA -> SYS instead of zero-based bars cut off at 60 mmHg.
# - Caps: hlines match exact bar widths regardless of how many months are shown.
# - Sparse months: dashed pale bars and muted labels mark < 25 % coverage.
# - Shared y: hides left tick labels and ticks to pair cleanly with daily chart.
#------------------------------------------------------------------------------
def draw_monthly_chart(ax: Axes, daily: pd.DataFrame, monthly: pd.DataFrame) -> None:
    """Draw one DIA–SYS range bar per month, with average values at its ends."""
    # 1. Compute bar geometry, label sizing and data bounds
    periods = cast(pd.PeriodIndex, monthly.index)
    n = len(periods)
    crowded = n > 8
    many = n > 6
    width = 0.58 if crowded else 0.55
    label_size = FONT.tiny - 0.5 if crowded else (FONT.small if many else FONT.large)
    first = date.fromisoformat(str(daily.index[0]))
    last = date.fromisoformat(str(daily.index[-1]))

    # 2. Plot limits, range bars, caps and value labels
    limit_handle, limit_label = rc.draw_limits(ax, zorder=1.5)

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

        # Place each bar centered between its month tick and the next
        cx = i + 0.5
        rect = Rectangle(
            (cx - width / 2, float(row["dia"])),
            width,
            float(row["sys"] - row["dia"]),
            facecolor=COLOR.sparse_bar_fill if sparse else COLOR.bar_fill,
            edgecolor=COLOR.sparse_bar_edge if sparse else COLOR.bar_edge,
            linestyle="--" if sparse else "-",
            linewidth=0.55 if sparse else 0.45,
            zorder=2.0,
        )
        ax.add_patch(rect)

        for col, s, va, dy in (
            ("sys", SERIES.sys, "bottom", 3),
            ("dia", SERIES.dia, "top", -3),
        ):
            val = float(row[col])
            ax.hlines(
                val, cx - width / 2, cx + width / 2, color=s.color,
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
                color=s.color,
                alpha=0.55 if sparse else 1.0,
                zorder=4.0,
                bbox={
                    "facecolor": "white",
                    "edgecolor": "none",
                    "pad": 0.45,
                    "alpha": 0.88,
                },
            )

    # 3. Configure axes, month ticks, grid and title
    style_axes(ax, daily, "Monthly average blood pressure", show_ylabel=False)

    labels = [(
        f"{rc.MONTHS[p.month - 1]}\n{p.year}"
        if i == 0 or p.month == 1 else rc.MONTHS[p.month - 1]
    ) for i, p in enumerate(periods)]
    ax.set_xticks(list(range(n)), labels)
    ax.set_xlim(0, n)

    ax.tick_params(axis="y", length=0, labelleft=False)
    ax.tick_params(
        axis="x",
        length=4.5 if n <= 5 else 3.5,
        width=0.8,
        pad=3.5,
        labelsize=FONT.tiny - 0.5 if crowded else FONT.small,
    )

    # 4. Build legend with optional sparse-month swatch
    handles: list[Artist] = []
    legend_labels: list[str] = []
    for _, s in SERIES.items():
        h, = ax.plot([], [], color=s.color, linewidth=2.2)
        handles.append(h)
        legend_labels.append(s.label)

    handles.append(limit_handle)
    legend_labels.append(limit_label)
    if has_sparse:
        handles.append(rc.sparse_patch())
        legend_labels.append("sparse (<25 % days)")

    rc.apply_legend(ax, handles, legend_labels)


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
        weekday = rc.WEEKDAYS[date.fromisoformat(day).weekday()]
        cells.append([
            rc.format_date(day), weekday, f"{row['count']:.0f}",
            round_half_up(row["sys"]),
            round_half_up(row["dia"])
        ])

        # Shade only the SYS and DIA cells
        shades = [rc.shade(row[col], col) for col in ("sys", "dia")]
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
    table.set_fontsize(FONT.small)

    # Style the header, color the shaded values and left-align the weekday
    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.3)
        cell.set_text_props(va="center_baseline")
        if r == 0:
            cell.set_facecolor(COLOR.header_fill)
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
    gap = (PAGE.content_w - NEXT_PAGE_COLUMNS * col_w) / (NEXT_PAGE_COLUMNS - 1)
    for c in range(NEXT_PAGE_COLUMNS):
        block = rows.iloc[c * capacity:(c + 1) * capacity]
        if not block.empty:
            ax = fig.add_axes(
                (PAGE.margin_x + c * (col_w + gap), bottom, col_w, height)
            )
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
    profile = rc.load_profile(folder.profile)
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
        fig = Figure(figsize=PAGE.size)
        rc.draw_header(
            fig,
            profile,
            title="Blood pressure report",
            subtitle=f"{rc.format_long_date(start)} – {rc.format_long_date(end)}",
            left=PAGE.margin_x,
            right=PAGE.right_edge,
            device=device,
        )
        draw_overview(
            fig.add_axes((PAGE.margin_x, 0.766, PAGE.content_w, 0.135)), summary, ov,
            start, end
        )

        # Charts
        daily_ax = fig.add_axes((PAGE.axis_left, 0.460, 0.448, 0.262))
        monthly_ax = fig.add_axes((0.559, 0.460, PAGE.right_edge - 0.559, 0.262),
                                  sharey=daily_ax)
        draw_daily_chart(daily_ax, daily, monthly, start, end)
        draw_monthly_chart(monthly_ax, daily, monthly)

        # Monthly summary table
        rc.draw_period_table(
            fig.add_axes((PAGE.margin_x, 0.095, PAGE.content_w, 0.305)),
            daily,
            monthly,
            title="Monthly summary",
            period_label="Period",
            period_format="%Y-%b",
        )

        rc.draw_footnote(fig, PAGE.margin_x)
        rc.draw_footer(fig, PAGE.margin_x, PAGE.right_edge, page=1, total=total)
        pdf.savefig(fig)

        # Continuation pages: daily averages in three columns
        for n, page in enumerate(pages, start=2):
            fig = Figure(figsize=PAGE.size)
            draw_continuation_header(fig, profile, start, end)
            draw_daily_columns(fig, page, 0.045, 0.880, NEXT_PAGE_ROWS)
            rc.draw_footer(fig, PAGE.margin_x, PAGE.right_edge, page=n, total=total)
            pdf.savefig(fig)

    return path
