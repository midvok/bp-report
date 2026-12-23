"""Daily and period blood pressure averages from the master table."""

import math
from dataclasses import dataclass
from datetime import date
from typing import cast

import pandas as pd

# Hypertension limit for home measurement (ESH guidelines; 140/90 in office)
HOME_LIMIT = {"sys": 135, "dia": 85}
SPARSE_SHARE = 0.25  # Periods below this share of measured days are sparse
FLAG_NAMES = {
    "ihb": "IHB",
    "movement": "movement",
    "cuff_error": "cuff error",
}


@dataclass(frozen=True)
class PeriodOverview:
    """Metadata summary of all readings and coverage in a date range."""

    readings: int
    days: int
    span_days: int
    coverage: float
    sources: dict[str, int]
    devices: dict[str, int]
    flags: dict[str, tuple[int, int]]


def round_half_up(value: float) -> int:
    """Round like Excel (134.5 -> 135), unlike Python's round-half-to-even."""
    return math.floor(value + 0.5)


def is_sparse(days: float, first: date, last: date) -> bool:
    """Return True if less than SPARSE_SHARE of the days were measured."""
    return days < SPARSE_SHARE * ((last - first).days + 1)


def filter_range(
    df: pd.DataFrame, start: str | None = None, end: str | None = None
) -> pd.DataFrame:
    """
    Return rows of the master table falling within an inclusive date range.

    Args:
        df:    Master table.
        start: First date (YYYY-MM-DD), inclusive; None means the first reading.
        end:   Last date (YYYY-MM-DD), inclusive; None means the last reading.
    Returns:
        Filtered slice of df.
    """
    start = start or str(df["date"].min())
    end = end or str(df["date"].max())
    return df[df["date"].between(start, end)]


def daily_means(
    df: pd.DataFrame, start: str | None = None, end: str | None = None
) -> pd.DataFrame:
    """
    Average all readings of each day within a date range.

    Args:
        df:    Master table.
        start: First date (YYYY-MM-DD), inclusive; None means the first reading.
        end:   Last date (YYYY-MM-DD), inclusive; None means the last reading.
    Returns:
        A table indexed by date with the columns count, sys and dia.
    """
    period = filter_range(df, start, end)
    return period.groupby("date").agg(
        count=("sys", "size"), sys=("sys", "mean"), dia=("dia", "mean")
    )


#------------------------------------------------------------------------------
# - Span: counts calendar days between start/end (falling back to daily bounds).
# - Flags: include only flags reported on at least one reading in the range.
#------------------------------------------------------------------------------
def overview(
    df: pd.DataFrame,
    daily: pd.DataFrame,
    start: str | None = None,
    end: str | None = None,
) -> PeriodOverview:
    """
    Summarize reading counts, coverage, sources, devices and quality flags.

    Args:
        df:    Master table.
        daily: Daily averages for the range (non-empty, indexed by date).
        start: Requested first date (YYYY-MM-DD), or None for first daily row.
        end:   Requested last date (YYYY-MM-DD), or None for last daily row.
    Returns:
        A PeriodOverview with counts and ratios for the selected range.
    """
    readings = filter_range(df, start, end)
    first = date.fromisoformat(start or str(daily.index[0]))
    last = date.fromisoformat(end or str(daily.index[-1]))
    span_days = (last - first).days + 1
    days = len(daily)

    sources = {
        str(name): int(count)
        for name, count in readings["source"].fillna("unknown").value_counts().items()
    }
    devices = {
        str(name): int(count)
        for name, count in readings["device"].fillna("unknown").value_counts().items()
    }

    flags: dict[str, tuple[int, int]] = {}
    for col in FLAG_NAMES:
        if known := int(readings[col].notna().sum()):
            flags[col] = (int((readings[col] == 1).sum()), known)

    return PeriodOverview(
        readings=len(readings),
        days=days,
        span_days=span_days,
        coverage=days / span_days,
        sources=sources,
        devices=devices,
        flags=flags,
    )


def monthly_means(daily: pd.DataFrame) -> pd.DataFrame:
    """Average the daily averages per calendar month (index: monthly Period)."""
    months = pd.to_datetime(daily.index).to_period("M")
    return daily.groupby(months)[["sys", "dia"]].mean()


#------------------------------------------------------------------------------
# - Weighting: every day counts once regardless of readings per day.
# - High days: a day counts as high once its average reaches HOME_LIMIT.
#------------------------------------------------------------------------------
def describe(daily: pd.DataFrame) -> pd.Series:
    """
    Summarize the daily averages of one period.

    Args:
        daily: Daily averages (index: date; columns: sys, dia).
    Returns:
        A row with days, sys, dia, sys_q1, sys_q3, dia_q1, dia_q3 (25th/75th
        percentiles), sys_high and dia_high (share of days at or above the home
        limit, 0-1).
    """
    return pd.Series({
        "days": len(daily),
        "sys": daily["sys"].mean(),
        "dia": daily["dia"].mean(),
        "sys_q1": daily["sys"].quantile(0.25),
        "sys_q3": daily["sys"].quantile(0.75),
        "dia_q1": daily["dia"].quantile(0.25),
        "dia_q3": daily["dia"].quantile(0.75),
        "sys_high": (daily["sys"] >= HOME_LIMIT["sys"]).mean(),
        "dia_high": (daily["dia"] >= HOME_LIMIT["dia"]).mean(),
    })


def summarize(daily: pd.DataFrame, freq: str) -> pd.DataFrame:
    """
    Summarize daily averages per calendar period.

    Args:
        daily: Daily averages (index: date; columns: sys, dia).
        freq:  Pandas period alias, e.g. "Y" for years or "Q" for quarters.
    Returns:
        A table indexed by period with the columns of describe(); empty periods
        are kept as NA rows so charts show gaps.
    """
    periods = pd.to_datetime(daily.index).to_period(freq)
    summary = cast(pd.DataFrame, daily.groupby(periods).apply(describe))

    full = pd.period_range(summary.index.min(), summary.index.max(), freq=freq)
    return summary.reindex(full)
