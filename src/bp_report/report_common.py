"""
Shared styles, formatting helpers and drawing primitives for PDF reports.

Used by both `report.py` (A4 portrait visit report) and `trend.py` (A4
landscape long-term trend report) so colors, scales, date formats and
hypertension limit lines stay consistent across every PDF.
"""

import textwrap
import tomllib
from collections.abc import Sequence
from datetime import date
from importlib.metadata import version
from pathlib import Path
from typing import Any

from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.offsetbox import AnnotationBbox, HPacker, TextArea

from bp_report.stats import HOME_LIMIT

#------------------------------------------------------------------------------
# CONSTANTS & STYLES
#------------------------------------------------------------------------------
# Typographic scale in points (1 pt = 1/72 in), shared across PDF reports
FONT_TINY = 6.0  # Footnote, footer, compact chart legends
FONT_SMALL = 6.5  # Daily table, KPI captions, chart ticks, labels
FONT_NORMAL = 7.5  # Overview metadata, KPI labels, monthly table
FONT_LARGE = 8.5  # Table titles, header patient block
FONT_HUGE = 12.0  # KPI card values
FONT_TITLE = 14.0  # Report title

Y_RANGE = (60, 180)  # Fixed mmHg scale, so reports are comparable

# Fixed mmHg ranges of the table shading; the home limit sits in the middle
SHADE_RANGE = {"sys": (110, 160), "dia": (70, 100)}
PERIOD_SHADE_RANGE = {"sys": (120, 150), "dia": (75, 95)}

# Pale green -> yellow -> deep red, getting darker at every step, so the order
# survives greyscale printing (a stock green-yellow-red map is brightest in
# the middle, so low and high values would print as the same grey).
SHADE_CMAP = LinearSegmentedColormap.from_list(
    "bp_shade", ["#e5f5e0", "#fee391", "#fdae61", "#e34a33", "#99000d"]
)
HEADER_FILL = "#dbe5f1"
BAR_FILL = "#eeeeee"
SPARSE_TEXT = "#8a8a8a"
RULE_COLOR = "#c8cfd6"

# Dark red vs. medium blue print as dark vs. medium grey; markers differ too
SYS_STYLE: dict[str, Any] = {"color": "#b2182b", "marker": "o"}
DIA_STYLE: dict[str, Any] = {
    "color": "#4393c3",
    "marker": "s",
    "markerfacecolor": "white",
}
LIMIT_DASHES = (0, (8, 3))  # Long dashes: 8 pt line, 3 pt gap
LIMIT_LINEWIDTH = 1.0  # Points; tweak here to make limit lines thinner/thicker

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
def draw_limits(
    ax: Axes, zorder: float = 2.0, linewidth: float = LIMIT_LINEWIDTH
) -> None:
    """Draw dashed SYS and DIA hypertension limits with one legend entry."""
    for col, style in (("sys", SYS_STYLE), ("dia", DIA_STYLE)):
        ax.axhline(
            HOME_LIMIT[col], color=style["color"], linestyle=LIMIT_DASHES,
            linewidth=linewidth, zorder=zorder
        )

    # Plot no data, only a grey legend entry shared by both lines
    ax.plot([], [], color="grey", linestyle=LIMIT_DASHES, linewidth=linewidth,
            label=f"hypertension limit {HOME_LIMIT['sys']}/{HOME_LIMIT['dia']} (home)")


def draw_rule(
    fig: Figure,
    y: float,
    left: float,
    right: float,
    color: str = RULE_COLOR,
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
            label_x, y, label, ha="right", va="top", fontsize=FONT_LARGE, weight="bold"
        )
        fig.text(value_x, y, value, ha="left", va="top", fontsize=FONT_LARGE)

    fig.text(
        right, top_y, title, ha="right", va="top", fontsize=FONT_TITLE, weight="bold"
    )
    fig.text(
        right, top_y - 23.0 * pt_y, subtitle, ha="right", va="top",
        fontsize=FONT_LARGE + 1, color="#333333"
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
    fontsize: float = FONT_TINY,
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
        color="#555555", linespacing=1.25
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
                 fontsize=FONT_SMALL, color="gray")
        return

    fig.text(left, y, meta, ha="left", va="bottom", fontsize=FONT_SMALL, color="gray")
    if pager:
        fig.text(
            right, y, pager, ha="right", va="bottom", fontsize=FONT_SMALL, color="gray"
        )
