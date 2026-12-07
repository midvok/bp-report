"""Daily and period blood pressure averages from the master table."""

import pandas as pd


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
    start = start or df["date"].min()
    end = end or df["date"].max()
    period = df[df["date"].between(start, end)]
    return period.groupby("date").agg(
        count=("sys", "size"), sys=("sys", "mean"), dia=("dia", "mean")
    )


def period_mean(daily: pd.DataFrame) -> dict[str, float]:
    """Return the number of days and the average of the daily averages."""
    return {
        "days": len(daily),
        "sys": float(daily["sys"].mean()),
        "dia": float(daily["dia"].mean()),
    }


def monthly_means(daily: pd.DataFrame) -> pd.DataFrame:
    """Average the daily averages per calendar month (index: monthly Period)."""
    months = pd.to_datetime(daily.index).to_period("M")
    return daily.groupby(months)[["sys", "dia"]].mean()
