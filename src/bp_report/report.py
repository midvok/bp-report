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
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle
from matplotlib.ticker import Formatter
from matplotlib.transforms import Bbox

from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.report_common import (
    BAR_FILL,
    DIA_STYLE,
    FONT_HUGE,
    FONT_LARGE,
    FONT_NORMAL,
    FONT_SMALL,
    FONT_TINY,
    HEADER_FILL,
    MONTHS,
    PERIOD_SHADE_RANGE,
    SPARSE_TEXT,
    SYS_STYLE,
    WEEKDAYS,
    Y_RANGE,
    draw_footer,
    draw_footnote,
    draw_header,
    draw_limits,
    draw_rich_text,
    draw_rule,
    format_date,
    format_long_date,
    load_profile,
    shade,
)
from bp_report.stats import HOME_LIMIT, round_half_up

#------------------------------------------------------------------------------
# CONSTANTS & STYLES
#------------------------------------------------------------------------------
A4 = (8.27, 11.69)  # Inches, portrait
MARGIN_X = 0.055
CONTENT_W = 1 - 2 * MARGIN_X  # 0.89
AXIS_LEFT = 0.095  # Leaves room for y-axis mmHg label aligned with MARGIN_X
RIGHT_EDGE = 1 - MARGIN_X  # 0.945

NEXT_PAGE_ROWS = 74
NEXT_PAGE_COLUMNS = 3
MAX_LINE_GAP = 5  # Break daily lines across unmeasured gaps longer than this

CARD_FILL = "#f6f8fb"
CARD_BORDER = "#c5d1e0"
ACCENT_LINE = "#5b7494"
META_FILL = "#f7f8fa"


#------------------------------------------------------------------------------
# HELPERS
#------------------------------------------------------------------------------
def format_change(row: pd.Series, prev: pd.Series | None) -> str:
    """
    Format the rounded SYS / DIA change vs the previous non-empty period.

    Args:
        row:  Current period row from stats.summarize().
        prev: Previous non-empty period row, or None for the first row.
    Returns:
        Signed pair such as "+3 / −1", or "" if no previous row.
    """
    if prev is None or pd.isna(prev["sys"]):
        return ""

    deltas = [round_half_up(row[c]) - round_half_up(prev[c]) for c in ("sys", "dia")]
    parts = [(f"{d:+d}" if d else "0").replace("-", "−") for d in deltas]
    return " / ".join(parts)


def format_ihb(flags: dict[str, tuple[int, int]]) -> str:
    """Format irregular heartbeat count as "3 / 461 readings" or "unknown"."""
    if "ihb" not in flags:
        return "unknown"

    flagged, known = flags["ihb"]
    return f"{flagged} / {known} readings"


#------------------------------------------------------------------------------
# - Gaps: mask unmeasured stretches longer than max_gap days so lines break
#   across holidays instead of drawing false straight bridges.
#------------------------------------------------------------------------------
def prepare_daily_series(
    daily: pd.DataFrame, window: int, max_gap: int = MAX_LINE_GAP
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Prepare gap-aware raw daily and centered rolling-average series.

    Args:
        daily:   Daily averages (index: YYYY-MM-DD; columns: sys, dia).
        window:  Centered rolling average window in calendar days.
        max_gap: Break both lines across unmeasured gaps longer than this.
    Returns:
        A tuple of (raw_series, rolling_series), both indexed by Timestamp.
    """
    measured = daily[["sys", "dia"]].copy()
    measured.index = pd.to_datetime(measured.index)
    full_index = pd.date_range(measured.index[0], measured.index[-1], freq="D")

    raw_rows: list[pd.Series] = []
    raw_index: list[pd.Timestamp] = []
    prev_day: pd.Timestamp | None = None
    for ts, row in measured.iterrows():
        day = cast(pd.Timestamp, ts)
        if prev_day is not None and (day - prev_day).days > max_gap:
            raw_index.append(prev_day + pd.Timedelta(days=1))
            raw_rows.append(pd.Series({"sys": float("nan"), "dia": float("nan")}))
        raw_index.append(day)
        raw_rows.append(row)
        prev_day = day

    raw_series = pd.DataFrame(raw_rows, index=pd.DatetimeIndex(raw_index))

    calendar = measured.reindex(full_index)
    rolling = calendar.rolling(f"{window}D", min_periods=1, center=True).mean()

    # Mask interior calendar days inside any gap longer than max_gap days
    missing = calendar["sys"].isna()
    group_ids = (~missing).cumsum()
    gap_lengths = missing.groupby(group_ids).transform("sum")
    rolling[missing & (gap_lengths > max_gap)] = float("nan")
    return raw_series, rolling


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
def y_limits(daily: pd.DataFrame) -> tuple[float, float]:
    """Return the fixed mmHg range, widened only if a value falls outside it."""
    low = min(Y_RANGE[0], float(daily["dia"].min()) - 5)
    high = max(Y_RANGE[1], float(daily["sys"].max()) + 5)
    return low, high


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
# - Locale: use MONTHS instead of strftime (avoids locale and %-d quirks).
#------------------------------------------------------------------------------
class MonthYearFormatter(Formatter):
    """Label date ticks as "Jul", with the year where it starts or changes."""

    def __call__(self, x: float, pos: int | None = None) -> str:
        d = mdates.num2date(x)
        return MONTHS[d.month - 1]

    def format_ticks(self, values: list[float]) -> list[str]:
        """Label all ticks at once, so each one can see the previous year."""
        years = [mdates.num2date(x).year for x in values]
        return [
            f"{self(x)}\n{year}" if i == 0 or year != years[i - 1] else self(x)
            for i, (x, year) in enumerate(zip(values, years, strict=True))
        ]


#------------------------------------------------------------------------------
# - Overlay: faint raw daily series underneath a bold centered rolling average.
# - Gaps: both series break across unmeasured stretches > MAX_LINE_GAP days.
# - Ticks: align monthly labels with the monthly bar chart; clamp to period.
#------------------------------------------------------------------------------
def draw_daily_chart(ax: Axes, daily: pd.DataFrame, start: str, end: str) -> None:
    """Plot gap-aware daily values with a centered rolling-average overlay."""
    n_days = len(daily)
    span_days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    window = 7 if span_days <= 120 else 14
    raw, rolling = prepare_daily_series(daily, window)

    draw_limits(ax, zorder=1.5)

    # Faint raw daily series underneath the smoothed trend
    ms = 2.0 if n_days <= 100 else (1.2 if n_days <= 200 else 0.0)
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.plot(
            raw.index, raw[col], markersize=ms, linewidth=0.75, alpha=0.38, zorder=2.2,
            **style
        )

    # Bold rolling average overlay
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.plot(
            rolling.index, rolling[col], linewidth=1.75, alpha=0.95,
            color=style["color"], label=col.upper(), zorder=3.2
        )

    ax.plot([], [], color="grey", alpha=0.55, linewidth=0.85, label="daily")

    # Sync month ticks with the monthly chart and prevent stray end-year ticks
    ax.set_xlim(
        float(mdates.date2num(pd.Timestamp(start) - pd.Timedelta(days=1))),
        float(mdates.date2num(pd.Timestamp(end) + pd.Timedelta(days=1))),
    )
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
    ax.xaxis.set_major_formatter(MonthYearFormatter())
    if span_days <= 120:
        ax.xaxis.set_minor_locator(mdates.DayLocator(bymonthday=15))
        ax.tick_params(axis="x", which="minor", length=2.5)

    style_axes(
        ax, daily, f"Daily blood pressure ({window}-day rolling avg)",
        legend_size=FONT_TINY
    )
    if span_days > 250:
        ax.tick_params(axis="x", labelsize=FONT_TINY - 0.5)

    # Fit all four legend entries on one tidy row, matching monthly chart order
    handles, labels = ax.get_legend_handles_labels()
    short = [
        f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}"
        if lbl.startswith("hypertension limit") else lbl for lbl in labels
    ]
    order = ["SYS", "DIA", "daily", f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}"]
    ranked = sorted(zip(handles, short, strict=True), key=lambda p: order.index(p[1]))
    handles, labels = zip(*ranked, strict=True)
    ax.legend(
        handles, labels, loc="upper right", ncols=4, fontsize=FONT_TINY,
        framealpha=0.92, columnspacing=0.9, handletextpad=0.4
    )


#------------------------------------------------------------------------------
# - Range bars: span DIA -> SYS instead of zero-based bars cut off at 60 mmHg.
# - Shared y: hides left tick labels and ticks to pair cleanly with daily chart.
# - Density: shrink caps, labels and tick fonts when many months share a chart.
#------------------------------------------------------------------------------
def draw_monthly_chart(ax: Axes, daily: pd.DataFrame, monthly: pd.DataFrame) -> None:
    """Draw one DIA–SYS range bar per month, with average values at its ends."""
    periods = cast(pd.PeriodIndex, monthly.index)
    x = list(range(len(monthly)))
    n = len(monthly)
    crowded = n > 8
    many = n > 6

    ax.bar(
        x, monthly["sys"] - monthly["dia"], bottom=monthly["dia"],
        width=0.58 if crowded else 0.55, color=BAR_FILL, edgecolor="#808080",
        linewidth=0.45, zorder=2
    )

    cap_size = 7.5 if crowded else (12 if many else 20)
    label_size = FONT_TINY - 0.5 if crowded else (FONT_SMALL if many else FONT_LARGE)

    for col, style, va, dy in (
        ("sys", SYS_STYLE, "bottom", 3),
        ("dia", DIA_STYLE, "top", -3),
    ):
        ax.plot(
            x, monthly[col], linestyle="none", marker="_", markersize=cap_size,
            markeredgewidth=2.0 if crowded else 2.4, color=style["color"],
            label=col.upper(), zorder=3
        )

        for i, value in zip(x, monthly[col], strict=True):
            if pd.isna(value):
                continue

            ax.annotate(
                f"{round_half_up(value)}",
                (i, value),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va=va,
                fontsize=label_size,
                weight="bold",
                color=style["color"],
                zorder=4,
                bbox={
                    "facecolor": "white",
                    "edgecolor": "none",
                    "pad": 0.5,
                    "alpha": 0.88,
                },
            )

    draw_limits(ax, zorder=1.5)

    labels = [(
        f"{MONTHS[p.month - 1]}\n{p.year}"
        if i == 0 or p.month == 1 else MONTHS[p.month - 1]
    ) for i, p in enumerate(periods)]
    ax.set_xticks(x, labels)
    ax.set_xlim(-0.6, n - 0.4)

    style_axes(
        ax, daily, "Monthly average blood pressure", show_ylabel=False,
        legend_size=FONT_TINY
    )
    ax.tick_params(axis="y", length=0, labelleft=False)
    if crowded:
        ax.tick_params(axis="x", labelsize=FONT_TINY - 0.5)

    # Keep the legend compact and prevent wide cap markers inside it
    handles, legend_labels = ax.get_legend_handles_labels()
    short = [
        f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}"
        if lbl.startswith("hypertension limit") else lbl for lbl in legend_labels
    ]
    ax.legend(
        handles, short, loc="upper right", ncols=3, fontsize=FONT_TINY,
        markerscale=0.55, framealpha=0.92, columnspacing=1.0, handletextpad=0.4
    )


#------------------------------------------------------------------------------
# TABLES
#------------------------------------------------------------------------------
# - Change: compare each month against the previous non-empty month.
# - Sparse months: clamp bounds to the report range so partial edge months stay
#   readable unless genuinely sparse.
# - Centering: use center_baseline so digit cells don't sit slightly high.
#------------------------------------------------------------------------------
def draw_monthly_table(
    ax: Axes,
    daily: pd.DataFrame,
    monthly: pd.DataFrame,
    target_row_h: float = 0.0205,
) -> float:
    """
    Draw the monthly summary table anchored at the top of ax.

    Args:
        ax:           Axes to draw into (frame is hidden).
        daily:        Daily averages for the report range.
        monthly:      Monthly summary from stats.summarize(daily, "M").
        target_row_h: Desired row height as a fraction of the page height.
    Returns:
        Fraction of the page height actually occupied by the table.
    """
    ax.axis("off")

    first = date.fromisoformat(str(daily.index[0]))
    last = date.fromisoformat(str(daily.index[-1]))
    rows = list(monthly.dropna(subset=["days"]).iterrows())

    cells, fills, texts = [], [], []
    for i, (period_obj, row) in enumerate(rows):
        period = cast(pd.Period, period_obj)
        prev = rows[i - 1][1] if i else None
        sparse = stats.is_sparse(
            float(row["days"]),
            max(period.start_time.date(), first),
            min(period.end_time.date(), last),
        )

        cells.append([
            period.strftime("%Y-%b"),
            f"{row['days']:.0f}",
            str(round_half_up(row["sys"])),
            str(round_half_up(row["dia"])),
            format_change(row, prev),
            f"{round_half_up(row['sys_q1'])}–{round_half_up(row['sys_q3'])} / "
            f"{round_half_up(row['dia_q1'])}–{round_half_up(row['dia_q3'])}",
            f"{row['sys_high'] * 100:.0f} % / {row['dia_high'] * 100:.0f} %",
        ])

        sys_fill, sys_color = shade(float(row["sys"]), "sys", PERIOD_SHADE_RANGE)
        dia_fill, dia_color = shade(float(row["dia"]), "dia", PERIOD_SHADE_RANGE)
        fills.append(["white", "white", sys_fill, dia_fill, "white", "white", "white"])

        base = SPARSE_TEXT if sparse else "#1c2430"
        texts.append([base, base, sys_color, dia_color, base, base, base])

    ax_h = ax.get_position().height
    n_total = len(cells) + 1
    row_h = min(target_row_h, ax_h / n_total)
    table_h = n_total * row_h / ax_h

    table = ax.table(
        cellText=cells,
        cellColours=fills,
        colLabels=[
            "Period", "Days", "SYS", "DIA", "Change", "Percentile 25–75",
            f"≥{HOME_LIMIT['sys']} / ≥{HOME_LIMIT['dia']}"
        ],
        colWidths=[0.13, 0.08, 0.10, 0.10, 0.17, 0.23, 0.19],
        cellLoc="center",
        bbox=Bbox.from_bounds(0, 1 - table_h, 1, table_h),
    )

    table.auto_set_font_size(False)
    font = FONT_NORMAL - 0.5 if row_h < 0.017 else FONT_NORMAL
    table.set_fontsize(font)

    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.35)
        cell.set_edgecolor("#9aa6b2")
        cell.set_text_props(va="center_baseline")
        if r == 0:
            cell.set_facecolor(HEADER_FILL)
            cell.set_text_props(weight="bold", color="#1c2430")
        else:
            cell.set_text_props(color=texts[r - 1][c])
            if c in (2, 3):
                cell.set_text_props(weight="bold")

    ax.set_title(
        "Monthly summary", loc="left", fontsize=FONT_LARGE, weight="bold", pad=5
    )
    return n_total * row_h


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
        # 1. Page 1: header, overview, shared-y side-by-side charts, monthly table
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

        daily_ax = fig.add_axes((AXIS_LEFT, 0.460, 0.448, 0.262))
        monthly_ax = fig.add_axes((0.559, 0.460, RIGHT_EDGE - 0.559, 0.262),
                                  sharey=daily_ax)
        draw_daily_chart(daily_ax, daily, start, end)
        draw_monthly_chart(monthly_ax, daily, monthly)

        draw_monthly_table(
            fig.add_axes((MARGIN_X, 0.095, CONTENT_W, 0.305)), daily, monthly
        )
        draw_footnote(fig, MARGIN_X)
        draw_footer(fig, MARGIN_X, RIGHT_EDGE, page=1, total=total)
        pdf.savefig(fig)

        # 2. Continuation pages: daily averages in three columns
        for n, page in enumerate(pages, start=2):
            fig = Figure(figsize=A4)
            draw_continuation_header(fig, profile, start, end)
            draw_daily_columns(fig, page, 0.045, 0.880, NEXT_PAGE_ROWS)
            draw_footer(fig, MARGIN_X, RIGHT_EDGE, page=n, total=total)
            pdf.savefig(fig)

    return path
