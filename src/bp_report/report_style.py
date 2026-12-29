"""
Theme constants and table shading definitions for PDF reports.

Shared by `report_common.py`, `report.py` and `report_yearly.py` so page geometry,
font sizes, colors, series markers and chart defaults live in one typed place.
"""

from dataclasses import dataclass
from typing import Any

from matplotlib.colors import LinearSegmentedColormap


#------------------------------------------------------------------------------
# THEME DATACLASSES
#------------------------------------------------------------------------------
@dataclass(frozen=True)
class PageLayout:
    """A4 portrait page geometry in inches and figure fractions."""

    size: tuple[float, float] = (8.27, 11.69)
    margin_x: float = 0.055
    axis_left: float = 0.095  # Leaves room for y-axis mmHg label aligned with margin

    @property
    def content_w(self) -> float:
        """Usable content width between left and right margins."""
        return 1.0 - 2.0 * self.margin_x

    @property
    def right_edge(self) -> float:
        """Right margin x position as a figure fraction."""
        return 1.0 - self.margin_x


@dataclass(frozen=True)
class FontScale:
    """Typographic scale in points (1 pt = 1/72 in), shared across PDF reports."""

    tiny: float = 6.0  # Footnote, compact chart legends, bar annotations
    small: float = 6.5  # Daily table, KPI captions, chart ticks, footer
    normal: float = 7.5  # Overview metadata, KPI labels, summary tables
    large: float = 8.5  # Chart/table titles, header patient block
    huge: float = 12.0  # KPI card values
    title: float = 14.0  # Report title


@dataclass(frozen=True)
class Palette:
    """Semantic color palette tuned to stay legible in greyscale print."""

    # Common text
    text: str = "#1c2430"  # Primary ink: table cells, KPI values
    text_secondary: str = "#333333"  # Header subtitle, metadata values
    text_label: str = "#303c4d"  # Metadata field labels
    text_muted: str = "#555555"  # Captions, footnotes, bar day counts
    text_subtle: str = "#666666"  # Secondary chart hints
    text_faint: str = "#8a8a8a"  # Sparse periods, footer, sparse bar counts

    # Page dividers
    rule: str = "#c8cfd6"  # Horizontal rule under page headers

    # Matplotlib charts
    grid: str = "#cccccc"  # Major dashed X/Y grid lines
    limit_legend: str = "grey"  # Neutral legend swatches (limit, daily, band)
    bar_fill: str = "#eeeeee"
    bar_edge: str = "#808080"
    sparse_bar_fill: str = "#f7f7f7"
    sparse_bar_edge: str = "#b0b0b0"

    # Tables
    header_fill: str = "#dbe5f1"  # Header row background
    table_border: str = "#9aa6b2"  # Summary table cell borders

    # Overview dashboard cards
    card_fill: str = "#f6f8fb"
    card_border: str = "#c5d1e0"
    card_title: str = "#405064"
    card_accent: str = "#5b7494"
    meta_fill: str = "#f7f8fa"


@dataclass(frozen=True)
class SeriesStyle:
    """Visual style for one blood pressure series (SYS or DIA)."""

    label: str
    color: str
    marker: str = "o"
    marker_face: str | None = None

    def marker_kwargs(self, size: float) -> dict[str, Any]:
        """Return Matplotlib kwargs for plotting markers of this series."""
        kwargs: dict[str, Any] = {
            "color": self.color,
            "marker": self.marker,
            "linestyle": "none",
            "markersize": size,
        }
        if self.marker_face is not None:
            kwargs["markerfacecolor"] = self.marker_face
        return kwargs


@dataclass(frozen=True)
class BpSeries:
    """Paired SYS and DIA styles; dark red vs. medium blue survive greyscale."""

    sys: SeriesStyle = SeriesStyle("SYS", "#b2182b", marker="o")
    dia: SeriesStyle = SeriesStyle("DIA", "#4393c3", marker="o", marker_face="white")

    def items(self) -> tuple[tuple[str, SeriesStyle], ...]:
        """Return (("sys", sys), ("dia", dia)) for plotting loops."""
        return (("sys", self.sys), ("dia", self.dia))


@dataclass(frozen=True)
class ChartStyle:
    """Shared chart scales, grid, limit lines and legend defaults."""

    y_range: tuple[int, int] = (60, 180)
    limit_dashes: tuple[int, tuple[int, int]] = (0, (8, 3))
    limit_lw: float = 1.0
    grid_linestyle: str = "--"
    grid_lw: float = 0.4
    legend_alpha: float = 0.92
    legend_col_spacing: float = 0.9
    legend_handle_pad: float = 0.4


PAGE = PageLayout()
FONT = FontScale()
COLOR = Palette()
SERIES = BpSeries()
CHART = ChartStyle()

#------------------------------------------------------------------------------
# TABLE SHADING
#------------------------------------------------------------------------------
# Fixed mmHg ranges of the table shading; the home limit sits in the middle
SHADE_RANGE: dict[str, tuple[int, int]] = {"sys": (110, 160), "dia": (70, 100)}
PERIOD_SHADE_RANGE: dict[str, tuple[int, int]] = {"sys": (120, 150), "dia": (75, 95)}

# Pale green -> yellow -> deep red, getting darker at every step, so the order
# survives greyscale printing (a stock green-yellow-red map is brightest in
# the middle, so low and high values would print as the same grey).
SHADE_CMAP = LinearSegmentedColormap.from_list(
    "bp_shade", ["#e5f5e0", "#fee391", "#fdae61", "#e34a33", "#99000d"]
)
