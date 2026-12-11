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
    start = start or str(df["date"].min())
    end = end or str(df["date"].max())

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


# Hypertension limit for home measurement (ESH guidelines; 140/90 in office)
HOME_LIMIT = {"sys": 135, "dia": 85}


#------------------------------------------------------------------------------
# - Every day counts once, whatever the number of readings that day.
# - A day counts as high for SYS or DIA when its average reaches the limit.
# - Periods without readings are kept as empty rows, so charts show the gap.
#------------------------------------------------------------------------------
def summarize(daily: pd.DataFrame, freq: str) -> pd.DataFrame:
    """
    Summarize daily averages per calendar year or quarter.

    Args:
        daily: Daily averages (index: date; columns: sys, dia).
        freq:  "Y" for years or "Q" for quarters.
    Returns:
        A table indexed by period with the columns days, sys, dia, sys_q1,
        sys_q3, dia_q1, dia_q3 (25th/75th percentiles), sys_high and dia_high
        (share of days at or above the home limit, 0-1).
    """
    periods = pd.to_datetime(daily.index).to_period(freq)

    groups = daily.assign(
        sys_high=daily["sys"] >= HOME_LIMIT["sys"],
        dia_high=daily["dia"] >= HOME_LIMIT["dia"],
    ).groupby(periods)

    summary = pd.DataFrame({
        "days": groups.size(),
        "sys": groups["sys"].mean(),
        "dia": groups["dia"].mean(),
        "sys_q1": groups["sys"].quantile(0.25),
        "sys_q3": groups["sys"].quantile(0.75),
        "dia_q1": groups["dia"].quantile(0.25),
        "dia_q3": groups["dia"].quantile(0.75),
        "sys_high": groups["sys_high"].mean(),
        "dia_high": groups["dia_high"].mean(),
    })

    full = pd.period_range(summary.index.min(), summary.index.max(), freq=freq)
    return summary.reindex(full)
