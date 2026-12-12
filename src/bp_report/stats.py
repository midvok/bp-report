"""Daily and period blood pressure averages from the master table."""

import math
from typing import cast

import pandas as pd

# Hypertension limit for home measurement (ESH guidelines; 140/90 in office)
HOME_LIMIT = {"sys": 135, "dia": 85}


def round_half_up(value: float) -> int:
    """Round like Excel (134.5 -> 135), unlike Python's round-half-to-even."""
    return math.floor(value + 0.5)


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
    start = start or str(df["date"].min())
    end = end or str(df["date"].max())

    period = df[df["date"].between(start, end)]
    return period.groupby("date").agg(
        count=("sys", "size"), sys=("sys", "mean"), dia=("dia", "mean")
    )


def monthly_means(daily: pd.DataFrame) -> pd.DataFrame:
    """Average the daily averages per calendar month (index: monthly Period)."""
    months = pd.to_datetime(daily.index).to_period("M")
    return daily.groupby(months)[["sys", "dia"]].mean()


#------------------------------------------------------------------------------
# - Every day counts once, whatever the number of readings that day.
# - A day counts as high for SYS or DIA when its average reaches the limit.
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


#------------------------------------------------------------------------------
# - Periods without readings are kept as empty rows, so charts show the gap.
#------------------------------------------------------------------------------
def summarize(daily: pd.DataFrame, freq: str) -> pd.DataFrame:
    """
    Summarize daily averages per calendar period.

    Args:
        daily: Daily averages (index: date; columns: sys, dia).
        freq:  Pandas period alias, e.g. "Y" for years or "Q" for quarters.
    Returns:
        A table indexed by period with the columns of describe().
    """
    periods = pd.to_datetime(daily.index).to_period(freq)
    summary = cast(pd.DataFrame, daily.groupby(periods).apply(describe))

    full = pd.period_range(summary.index.min(), summary.index.max(), freq=freq)
    return summary.reindex(full)
