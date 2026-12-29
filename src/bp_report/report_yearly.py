"""
Render the long-term blood pressure report on one A4 portrait page.

The page has a rolling trend chart with a 25–75 percentile band, an aligned
quarterly range-bar chart (with measured days inside each bar and dimmed sparse
quarters), and a yearly summary table matching the style of `report.py`. All
values are based on daily averages.
"""

from datetime import date
from pathlib import Path
from typing import cast

import matplotlib.dates as mdates
import numpy as np
import pandas as pd
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

from bp_report import report_common as rc
from bp_report import stats
from bp_report.datadir import DataDir
from bp_report.report_style import COLOR, FONT, PAGE, SERIES
from bp_report.stats import round_half_up

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
SHORT_SPAN_DAYS = 550  # Use a 30-day window up to ~18 months, 90-day above
TWO_PASS_SMOOTH = False  # Set True to taper boxcar edges with a second pass
MAX_QUARTER_LABELS = 36  # Hide bar value labels above this to avoid overlap


#------------------------------------------------------------------------------
# ROLLING SERIES
#------------------------------------------------------------------------------
def weekly_keep_mask(series: pd.Series) -> np.ndarray:
    """Keep every 7th day, exact endpoints, and points/separators on gaps."""
    n = len(series)
    valid = series.notna().to_numpy()
    keep = (np.arange(n) % 7) == 0
    keep[0] = True
    keep[-1] = True

    # Preserve valid boundary points and one NaN separator per gap
    is_nan = ~valid
    adj_nan = np.zeros(n, dtype=bool)
    adj_nan[1:] |= is_nan[:-1]
    adj_nan[:-1] |= is_nan[1:]
    keep |= valid & adj_nan
    keep |= is_nan & ~np.concatenate(([False], is_nan[:-1]))
    return keep


#------------------------------------------------------------------------------
# - Window: 30D for spans <= SHORT_SPAN_DAYS (~18 months), 90D for longer.
# - Gaps: mask interior days of unmeasured stretches > 21d (30D) or > 45d (90D).
# - Two-pass: optional second pass tapers boxcar edges into a smooth kernel.
# - Sampling: downsample to weekly vertices to keep vector PDFs compact.
#------------------------------------------------------------------------------
def prepare_trend_series(
    daily: pd.DataFrame, two_pass: bool = TWO_PASS_SMOOTH
) -> tuple[pd.DatetimeIndex, pd.DataFrame, pd.DataFrame, pd.DataFrame, int]:
    """
    Compute gap-aware centered rolling mean and 25–75 percentiles, sampled weekly.

    Args:
        daily:    Daily averages (index: YYYY-MM-DD; columns: sys, dia).
        two_pass: Apply a second shorter rolling pass to smooth boxcar steps.
    Returns:
        A tuple of (dates, mean, q1, q3, window_days) for plotting.
    """
    span_days = (pd.Timestamp(daily.index[-1]) - pd.Timestamp(daily.index[0])).days + 1
    window = 30 if span_days <= SHORT_SPAN_DAYS else 90
    smooth = 14 if window == 30 else 30
    max_gap = 21 if window == 30 else 45

    measured = daily[["sys", "dia"]].copy()
    measured.index = pd.to_datetime(measured.index)
    full_index = pd.date_range(measured.index[0], measured.index[-1], freq="D")
    calendar = measured.reindex(full_index)

    # 1. Compute centered rolling mean and 25th/75th percentiles
    roll = calendar.rolling(f"{window}D", min_periods=1, center=True)
    mean = roll.mean()
    q1 = roll.quantile(0.25)
    q3 = roll.quantile(0.75)

    missing = calendar["sys"].isna()
    gap_lengths = missing.groupby((~missing).cumsum()).transform("sum")
    gap_mask = missing & (gap_lengths > max_gap)
    mean[gap_mask] = float("nan")
    q1[gap_mask] = float("nan")
    q3[gap_mask] = float("nan")

    # 2. Optional second pass to taper boxcar edges and smooth quantile steps
    if two_pass:
        mean = mean.rolling(f"{smooth}D", min_periods=1, center=True).mean()
        q1 = q1.rolling(f"{smooth}D", min_periods=1, center=True).mean()
        q3 = q3.rolling(f"{smooth}D", min_periods=1, center=True).mean()
        mean[gap_mask] = float("nan")
        q1[gap_mask] = float("nan")
        q3[gap_mask] = float("nan")

        q1 = pd.DataFrame(
            np.minimum(q1.to_numpy(), mean.to_numpy()),
            index=full_index,
            columns=mean.columns,
        )
        q3 = pd.DataFrame(
            np.maximum(q3.to_numpy(), mean.to_numpy()),
            index=full_index,
            columns=mean.columns,
        )

    # 3. Downsample to weekly points while keeping exact edges and gap breaks
    keep = weekly_keep_mask(mean["sys"])
    return full_index[keep], mean.iloc[keep], q1.iloc[keep], q3.iloc[keep], window


#------------------------------------------------------------------------------
# CHARTS
#------------------------------------------------------------------------------
def shared_y_limits(q1: pd.DataFrame, q3: pd.DataFrame,
                    quarters: pd.DataFrame) -> tuple[float, float]:
    """Return shared mmHg bounds covering both rolling bands and quarterly bars."""
    bounds = pd.DataFrame({
        "dia_q1": [q1["dia"].min(), quarters["dia"].min()],
        "sys_q3": [q3["sys"].max(), quarters["sys"].max()],
    })
    return rc.y_limits(bounds)


def style_xaxis(ax: Axes, n_quarters: int) -> None:
    """Apply consistent tick sizes and visible bottom labels on both charts."""
    ax.tick_params(axis="y", labelsize=FONT.small)
    if n_quarters <= 6:
        ax.tick_params(
            axis="x", which="major", labelsize=FONT.small, length=4.5, width=0.8,
            labelbottom=True
        )
    else:
        ax.tick_params(
            axis="x", which="major", labelsize=FONT.normal, length=6, width=0.9,
            labelbottom=True
        )
        ax.tick_params(axis="x", which="minor", length=2.5, width=0.6)


#------------------------------------------------------------------------------
# - Line-only: keeps connected curves clean; dots appear only on isolated days.
#------------------------------------------------------------------------------
def draw_trend_chart(
    ax: Axes,
    x: pd.DatetimeIndex,
    mean: pd.DataFrame,
    q1: pd.DataFrame,
    q3: pd.DataFrame,
    window: int,
    ylim: tuple[float, float],
    n_quarters: int,
) -> None:
    """Plot rolling SYS and DIA averages with their percentile 25–75 band."""
    # 1. Plot limits, percentile bands, rolling lines and isolated markers
    limit_handle, limit_label = rc.draw_limits(ax, zorder=1.5)

    series_handles: list[Artist] = []
    series_labels: list[str] = []
    for col, s in SERIES.items():
        ax.fill_between(
            x, q1[col], q3[col], color=s.color, alpha=0.18, linewidth=0, zorder=2.0
        )
        line, = ax.plot(x, mean[col], color=s.color, linewidth=1.4, zorder=3.0)
        series_handles.append(line)
        series_labels.append(s.label)

        iso = rc.isolated_mask(mean[col])
        if iso.any():
            ax.plot(
                x[iso], mean[col].to_numpy()[iso], zorder=3.5, **s.marker_kwargs(2.5)
            )

    # 2. Configure axes, grid and title
    ax.set_ylim(*ylim)
    ax.set_ylabel("mmHg", fontsize=FONT.small)
    rc.apply_grid(ax)
    style_xaxis(ax, n_quarters)
    ax.set_title(
        f"Blood pressure trend ({window}-day rolling avg)", fontsize=FONT.large,
        weight="bold", pad=5
    )

    # 3. Build legend
    band_handle = ax.fill_between([], [], color=COLOR.limit_legend, alpha=0.3)
    handles: list[Artist] = [*series_handles, band_handle, limit_handle]
    labels = [*series_labels, "percentile 25–75", limit_label]
    rc.apply_legend(ax, handles, labels, ncols=4)


#------------------------------------------------------------------------------
# - Alignment: bars sit at calendar quarter midpoints with shared xlim bounds.
# - Caps: hlines match exact bar widths regardless of how many years are shown.
# - Sparse quarters: dashed pale bars and muted labels mark < 25 % coverage.
#------------------------------------------------------------------------------
def draw_quarterly_chart(
    ax: Axes,
    daily: pd.DataFrame,
    quarters: pd.DataFrame,
    ylim: tuple[float, float],
) -> None:
    """Draw quarterly DIA–SYS range bars with measured days inside each bar."""
    # 1. Compute data bounds and label size for the quarter count
    periods = cast(pd.PeriodIndex, quarters.index)
    n = len(periods)
    first = date.fromisoformat(str(daily.index[0]))
    last = date.fromisoformat(str(daily.index[-1]))

    if n <= 6:
        label_size = FONT.large
    elif n <= 10:
        label_size = FONT.normal
    elif n <= 16:
        label_size = FONT.small
    elif n <= 28:
        label_size = FONT.tiny - 0.5
    else:
        label_size = 5.0

    # 2. Plot limits, range bars, end labels and measured-day counts
    limit_handle, limit_label = rc.draw_limits(ax, zorder=1.5)

    has_sparse = False
    for period_obj, row in quarters.iterrows():
        if pd.isna(row["days"]):
            continue

        period = cast(pd.Period, period_obj)
        q_start = float(mdates.date2num(period.start_time))
        q_end = float(mdates.date2num(period.end_time))
        width = 0.62 * (q_end - q_start)
        center = (q_start + q_end) / 2
        left = center - width / 2
        right = center + width / 2

        sparse = stats.is_sparse(
            float(row["days"]),
            max(period.start_time.date(), first),
            min(period.end_time.date(), last),
        )
        has_sparse |= sparse

        rect = Rectangle(
            (left, float(row["dia"])),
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
            ("sys", SERIES.sys, "bottom", 2.5),
            ("dia", SERIES.dia, "top", -2.5),
        ):
            val = float(row[col])
            ax.hlines(
                val, left, right, color=s.color, linewidth=2.0,
                alpha=0.45 if sparse else 1.0, zorder=3.0
            )
            if n <= MAX_QUARTER_LABELS:
                ax.annotate(
                    f"{round_half_up(val)}",
                    (center, val),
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
                        "pad": 0.35,
                        "alpha": 0.88,
                    },
                )

        ax.text(
            center, (float(row["sys"]) + float(row["dia"])) / 2, f"{row['days']:.0f}",
            ha="center", va="center", fontsize=min(label_size, FONT.tiny),
            color=COLOR.text_faint if sparse else COLOR.text_muted, zorder=3.5
        )

    # 3. Configure shared axes, calendar ticks, grid and titles
    ax.set_ylim(*ylim)
    ax.set_ylabel("mmHg", fontsize=FONT.small)
    rc.apply_grid(ax)

    ax.set_xlim(
        float(mdates.date2num(periods[0].start_time)),
        float(mdates.date2num(periods[-1].end_time)),
    )
    if n <= 6:
        ax.xaxis.set_major_locator(mdates.MonthLocator(interval=1))
        ax.xaxis.set_major_formatter(rc.MonthYearFormatter())
    else:
        ax.xaxis.set_major_locator(mdates.YearLocator())
        ax.xaxis.set_minor_locator(mdates.MonthLocator(bymonth=(4, 7, 10)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    style_xaxis(ax, n)

    ax.set_title(
        "Quarterly average blood pressure", fontsize=FONT.large, weight="bold", pad=5
    )
    ax.set_title(
        "number in bar = measured days", loc="right", fontsize=FONT.tiny,
        color=COLOR.text_subtle, pad=5
    )

    # 4. Build legend with optional sparse-quarter swatch
    handles: list[Artist] = []
    labels: list[str] = []
    for _, s in SERIES.items():
        h, = ax.plot([], [], color=s.color, linewidth=2.0)
        handles.append(h)
        labels.append(s.label)

    handles.append(limit_handle)
    labels.append(limit_label)
    if has_sparse:
        handles.append(rc.sparse_patch())
        labels.append("sparse (<25 % days)")

    rc.apply_legend(ax, handles, labels)


#------------------------------------------------------------------------------
# BUILD TREND
#------------------------------------------------------------------------------
def build(
    master: pd.DataFrame, first: int | None, last: int | None, folder: DataDir
) -> Path:
    """
    Write the long-term blood pressure report for a range of years.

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
    # 1. Summarize daily averages per quarter, per year and as a rolling series
    start = f"{first}-01-01" if first else None
    end = f"{last}-12-31" if last else None
    daily = stats.daily_means(master, start, end)
    if daily.empty:
        raise ValueError("No readings in the selected years.")

    quarters = stats.summarize(daily, "Q")
    years = stats.summarize(daily, "Y")
    x, mean, q1, q3, window = prepare_trend_series(daily)
    ylim = shared_y_limits(q1, q3, quarters)

    profile = rc.load_profile(folder.profile)
    ov = stats.overview(master, daily, start, end)
    device = profile.get("device") or ", ".join(
        name for name in ov.devices if name != "unknown"
    )

    # 2. Lay out the A4 portrait page: header, two aligned charts, yearly table
    fig = Figure(figsize=PAGE.size)
    rc.draw_header(
        fig,
        profile,
        title="Long-term blood pressure report",
        subtitle=(
            f"{rc.format_long_date(str(daily.index[0]))} – "
            f"{rc.format_long_date(str(daily.index[-1]))}"
        ),
        left=PAGE.margin_x,
        right=PAGE.right_edge,
        device=device,
    )

    chart1 = fig.add_axes(
        (PAGE.axis_left, 0.642, PAGE.right_edge - PAGE.axis_left, 0.233)
    )
    chart2 = fig.add_axes(
        (PAGE.axis_left, 0.385, PAGE.right_edge - PAGE.axis_left, 0.200), sharex=chart1
    )
    draw_trend_chart(chart1, x, mean, q1, q3, window, ylim, len(quarters))
    draw_quarterly_chart(chart2, daily, quarters, ylim)

    rc.draw_period_table(
        fig.add_axes((PAGE.margin_x, 0.090, PAGE.content_w, 0.240)),
        daily,
        years,
        title="Yearly summary",
        period_label="Year",
        period_format="%Y",
    )

    rc.draw_footnote(fig, PAGE.margin_x)
    rc.draw_footer(fig, PAGE.margin_x, PAGE.right_edge)

    # 3. Save the page
    folder.reports.mkdir(parents=True, exist_ok=True)
    path = (
        folder.reports /
        f"BP_report_yearly_{daily.index[0][:4]}_to_{daily.index[-1][:4]}.pdf"
    )
    with PdfPages(path, metadata={"Title": "Long-term blood pressure report"}) as pdf:
        pdf.savefig(fig)

    return path
