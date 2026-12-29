"""
Shared styles, formatting helpers and drawing primitives for PDF reports.

Used by both `report.py` (A4 portrait monthly report) and `report_yearly.py` (A4
portrait long-term yearly report) so page geometry, colors, scales, date formats,
summary tables and hypertension limit lines stay consistent across every PDF.
"""

import textwrap
import tomllib
from collections.abc import Sequence
from datetime import date
from importlib.metadata import version
from pathlib import Path
from typing import Any, Literal, cast

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox, HPacker, TextArea
from matplotlib.patches import Patch
from matplotlib.ticker import Formatter
from matplotlib.transforms import Bbox

from bp_report import stats
from bp_report.report_style import (
    CHART,
    COLOR,
    FONT,
    PERIOD_SHADE_RANGE,
    SERIES,
    SHADE_CMAP,
    SHADE_RANGE,
)
from bp_report.stats import HOME_LIMIT, round_half_up

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
# English day and month abbreviations for tables, headers and charts
WEEKDAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

FOOTNOTE = (
    "All period values are averages of daily averages, so every measured day "
    "counts once. Percentile 25–75: middle half of measured days.\n"
    f"≥{HOME_LIMIT['sys']} / ≥{HOME_LIMIT['dia']}: share of days at or above "
    "the home hypertension limit (ESH guidelines; 140/90 applies in the office)."
)

TextPart = str | tuple[str, str | dict[str, Any]]
ALIGN_X = {"left": 0.0, "center": 0.5, "right": 1.0}
ALIGN_Y = {"bottom": 0.0, "center": 0.5, "top": 1.0}


#------------------------------------------------------------------------------
# PROFILE, DATES & SHADING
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


def format_long_date(iso: str) -> str:
    """Format an ISO date as English "Sep 23, 2026", or pass text through."""
    try:
        d = date.fromisoformat(iso)
        return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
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
# DRAWING PRIMITIVES
#------------------------------------------------------------------------------
def draw_limits(ax: Axes, zorder: float = 2.0,
                linewidth: float = CHART.limit_lw) -> tuple[Line2D, str]:
    """Draw dashed SYS and DIA limits and return their shared legend entry."""
    for col, s in SERIES.items():
        ax.axhline(
            HOME_LIMIT[col], color=s.color, linestyle=CHART.limit_dashes,
            linewidth=linewidth, zorder=zorder
        )

    # Plot no data, only a grey legend entry shared by both lines
    label = f"limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']}"
    handle, = ax.plot([], [], color=COLOR.limit_legend, linestyle=CHART.limit_dashes,
                      linewidth=linewidth)
    return handle, label


def draw_rule(
    fig: Figure,
    y: float,
    left: float,
    right: float,
    color: str = COLOR.rule,
    lw: float = 0.6,
) -> None:
    """Draw a horizontal divider line between left and right figure fractions."""
    line = Line2D([left, right], [y, y], transform=fig.transFigure, color=color,
                  linewidth=lw)
    fig.add_artist(line)


def parse_style(style: str | dict[str, Any]) -> dict[str, Any]:
    """Convert a Rich-like style string ("bold #303c4d") or dict to textprops."""
    if isinstance(style, dict):
        return style

    props: dict[str, Any] = {}
    for token in style.split():
        if token == "bold":
            props["weight"] = "bold"
        elif token == "italic":
            props["style"] = "italic"
        else:
            props["color"] = token
    return props


#------------------------------------------------------------------------------
# - Layout: packs TextArea spans on a shared baseline via HPacker, so labels
#   and values need no hard-coded x-offsets between them.
# - Coordinates: figure fraction on Figure targets, data coords on Axes.
#------------------------------------------------------------------------------
def draw_rich_text(
    target: Figure | Axes,
    x: float,
    y: float,
    parts: Sequence[TextPart],
    ha: str = "left",
    va: str = "center",
    **defaults: Any,
) -> AnnotationBbox:
    """
    Draw one line of mixed-style text anchored at (x, y).

    Args:
        target:   Figure (figure-fraction coords) or Axes (data coords).
        x:        Horizontal anchor position.
        y:        Vertical anchor position.
        parts:    Strings or (text, style) tuples, where style is a shorthand
                  string ("bold", "italic", a color) or a textprops dict.
        ha:       Horizontal alignment ("left", "center", "right").
        va:       Vertical alignment ("bottom", "center", "top").
        defaults: Base Matplotlib textprops shared by all parts (e.g. fontsize).
    Returns:
        The added AnnotationBbox artist.
    """
    areas: list[Artist] = []
    for part in parts:
        text, style = (part, {}) if isinstance(part, str) else part
        if not text:
            continue
        props = {**defaults, **parse_style(style)}
        areas.append(TextArea(text, textprops=props))

    # Guard against all-empty parts so HPacker always has at least one child
    if not areas:
        areas.append(TextArea("", textprops=defaults))

    box = HPacker(children=areas, align="baseline", pad=0, sep=0)
    coords = "figure fraction" if isinstance(target, Figure) else "data"
    artist = AnnotationBbox(
        box, (x, y), xycoords=coords, box_alignment=(ALIGN_X[ha], ALIGN_Y[va]),
        frameon=False, pad=0
    )
    target.add_artist(artist)
    return artist


#------------------------------------------------------------------------------
# - Page-size agnostic: converts physical point offsets via fig.get_size_inches()
#   so A4 portrait and A4 landscape share identical typography and spacing.
#------------------------------------------------------------------------------
def draw_header(
    fig: Figure,
    profile: dict[str, str],
    title: str,
    subtitle: str,
    left: float,
    right: float,
    device: str | None = None,
    rule: bool = True,
) -> float:
    """
    Draw the shared report header: patient block on the left, title on the right.

    Args:
        fig:      Target page figure (any size or orientation).
        profile:  Loaded profile.toml mapping (name, born, device).
        title:    Main heading on the right.
        subtitle: Secondary line under the title (typically the date range).
        left:     Left margin as a figure fraction.
        right:    Right edge as a figure fraction.
        device:   Device label override; None falls back to profile["device"].
        rule:     Draw a horizontal divider line below the header.
    Returns:
        The y position (figure fraction) of the bottom divider rule.
    """
    w_in, h_in = fig.get_size_inches()
    pt_x = 1.0 / (72.0 * w_in)
    pt_y = 1.0 / (72.0 * h_in)

    top_y = 1.0 - 28.0 * pt_y
    label_x = left + 37.0 * pt_x
    value_x = label_x + 6.0 * pt_x
    line_step = 13.0 * pt_y

    lines = [
        ("Name:", profile.get("name", "")),
        ("Born:", format_date(str(profile.get("born", "")))),
        ("Device:", profile.get("device", "") if device is None else device),
    ]
    for i, (label, value) in enumerate(lines):
        y = top_y - i * line_step
        fig.text(
            label_x, y, label, ha="right", va="top", fontsize=FONT.large, weight="bold"
        )
        fig.text(value_x, y, value, ha="left", va="top", fontsize=FONT.large)

    fig.text(
        right, top_y, title, ha="right", va="top", fontsize=FONT.title, weight="bold"
    )
    fig.text(
        right, top_y - 23.0 * pt_y, subtitle, ha="right", va="top",
        fontsize=FONT.large + 1, color=COLOR.text_secondary
    )

    rule_y = top_y - 43.0 * pt_y
    if rule:
        draw_rule(fig, rule_y, left, right)
    return rule_y


#------------------------------------------------------------------------------
# - Line breaks: wrap each line independently so explicit "\n" breaks survive.
# - Position: defaults to a fixed physical offset above draw_footer().
#------------------------------------------------------------------------------
def draw_footnote(
    fig: Figure,
    left: float,
    text: str = FOOTNOTE,
    y: float | None = None,
    width: int | None = None,
    fontsize: float = FONT.tiny,
) -> None:
    """
    Write a multi-line footnote aligned with the left margin.

    Args:
        fig:      Target page figure.
        left:     Left margin as a figure fraction.
        text:     Footnote text; explicit "\\n" line breaks are preserved.
        y:        Bottom y position (figure fraction); None places it above the footer.
        width:    Optional max characters per line; None keeps explicit breaks only.
        fontsize: Font size in points.
    """
    _, h_in = fig.get_size_inches()
    y_pos = 34.0 / (72.0 * float(h_in)) if y is None else y

    lines = text.splitlines()
    if width is not None:
        lines = [textwrap.fill(line, width) for line in lines]

    fig.text(
        left, y_pos, "\n".join(lines), ha="left", va="bottom", fontsize=fontsize,
        color=COLOR.text_muted, linespacing=1.25
    )


def draw_footer(
    fig: Figure,
    left: float,
    right: float,
    page: int | None = None,
    total: int | None = None,
    centered: bool = False,
) -> None:
    """
    Write the creation date, package version and optional page number.

    Args:
        fig:      Target page figure.
        left:     Left margin as a figure fraction.
        right:    Right edge as a figure fraction.
        page:     Current 1-based page number; omit with total for single-page PDFs.
        total:    Total number of pages.
        centered: If True, center everything on one line; otherwise split left/right.
    """
    _, h_in = fig.get_size_inches()
    y = 16.0 / (72.0 * h_in)

    meta = f"Created {date.today():%Y-%m-%d} · bp-report {version('bp-report')}"
    pager = f"Page {page}/{total}" if page is not None and total is not None else ""

    if centered:
        text = f"{meta} · {pager}" if pager else meta
        fig.text((left + right) / 2, y, text, ha="center", va="bottom",
                 fontsize=FONT.small, color=COLOR.text_faint)
        return

    fig.text(
        left, y, meta, ha="left", va="bottom", fontsize=FONT.small,
        color=COLOR.text_faint
    )
    if pager:
        fig.text(
            right, y, pager, ha="right", va="bottom", fontsize=FONT.small,
            color=COLOR.text_faint
        )


#------------------------------------------------------------------------------
# CHARTS & PERIOD TABLES
#------------------------------------------------------------------------------
def y_limits(frame: pd.DataFrame) -> tuple[float, float]:
    """Return the fixed mmHg range, widened only if a value falls outside it."""
    low_col = "dia_q1" if "dia_q1" in frame else "dia"
    high_col = "sys_q3" if "sys_q3" in frame else "sys"
    low = min(CHART.y_range[0], float(frame[low_col].min()) - 5)
    high = max(CHART.y_range[1], float(frame[high_col].max()) + 5)
    return low, high


def apply_grid(ax: Axes, axis: Literal["both", "x", "y"] = "both") -> None:
    """Draw the standard major dashed grid behind plotted data."""
    ax.grid(
        axis=axis,
        which="major",
        linestyle=CHART.grid_linestyle,
        linewidth=CHART.grid_lw,
        color=COLOR.grid,
    )
    ax.set_axisbelow(True)


def apply_legend(
    ax: Axes,
    handles: Sequence[Artist],
    labels: Sequence[str],
    ncols: int | None = None,
) -> None:
    """Draw a compact upper-right chart legend using shared typography."""
    ax.legend(
        handles,
        labels,
        loc="upper right",
        ncols=len(handles) if ncols is None else ncols,
        fontsize=FONT.tiny,
        framealpha=CHART.legend_alpha,
        columnspacing=CHART.legend_col_spacing,
        handletextpad=CHART.legend_handle_pad,
    )


def sparse_patch() -> Patch:
    """Return a legend swatch matching dashed sparse period bars."""
    return Patch(
        facecolor=COLOR.sparse_bar_fill,
        edgecolor=COLOR.sparse_bar_edge,
        linestyle="--",
        linewidth=0.8,
    )


def isolated_mask(series: pd.Series) -> np.ndarray:
    """Return a mask of non-NaN points with NaN on both sides."""
    valid = series.notna().to_numpy()
    prev_ok = np.concatenate(([False], valid[:-1]))
    next_ok = np.concatenate((valid[1:], [False]))
    return valid & ~prev_ok & ~next_ok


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


#------------------------------------------------------------------------------
# - Change: compare each period against the previous non-empty period.
# - Sparse periods: clamp bounds to the report range so partial edge periods
#   stay readable unless genuinely sparse.
# - Centering: use center_baseline so digit cells don't sit slightly high.
#------------------------------------------------------------------------------
def draw_period_table(
    ax: Axes,
    daily: pd.DataFrame,
    summary: pd.DataFrame,
    title: str,
    period_label: str,
    period_format: str,
    target_row_h: float = 0.0205,
) -> float:
    """
    Draw a monthly or yearly summary table anchored at the top of ax.

    Args:
        ax:            Axes to draw into (frame is hidden).
        daily:         Daily averages for the report range.
        summary:       Period summary from stats.summarize(daily, freq).
        title:         Left-aligned heading above the table.
        period_label:  Header label for the first column (e.g. "Period", "Year").
        period_format: strftime format for each period row (e.g. "%Y-%b", "%Y").
        target_row_h:  Desired row height as a fraction of the page height.
    Returns:
        Fraction of the page height actually occupied by the table.
    """
    ax.axis("off")

    first = date.fromisoformat(str(daily.index[0]))
    last = date.fromisoformat(str(daily.index[-1]))
    rows = list(summary.dropna(subset=["days"]).iterrows())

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
            period.strftime(period_format),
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

        base = COLOR.text_faint if sparse else COLOR.text
        texts.append([base, base, sys_color, dia_color, base, base, base])

    ax_h = ax.get_position().height
    n_total = len(cells) + 1
    row_h = min(target_row_h, ax_h / n_total)
    table_h = n_total * row_h / ax_h

    table = ax.table(
        cellText=cells,
        cellColours=fills,
        colLabels=[
            period_label, "Days", "SYS", "DIA", "Change", "Percentile 25–75",
            f"≥{HOME_LIMIT['sys']} / ≥{HOME_LIMIT['dia']}"
        ],
        colWidths=[0.13, 0.08, 0.10, 0.10, 0.17, 0.23, 0.19],
        cellLoc="center",
        bbox=Bbox.from_bounds(0, 1 - table_h, 1, table_h),
    )

    table.auto_set_font_size(False)
    font = FONT.normal - 0.5 if row_h < 0.017 else FONT.normal
    table.set_fontsize(font)

    for (r, c), cell in table.get_celld().items():
        cell.set_linewidth(0.35)
        cell.set_edgecolor(COLOR.table_border)
        cell.set_text_props(va="center_baseline")
        if r == 0:
            cell.set_facecolor(COLOR.header_fill)
            cell.set_text_props(weight="bold", color=COLOR.text)
        else:
            cell.set_text_props(color=texts[r - 1][c])
            if c in (2, 3):
                cell.set_text_props(weight="bold")

    ax.set_title(title, loc="left", fontsize=FONT.large, weight="bold", pad=5)
    return n_total * row_h
