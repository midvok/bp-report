"""
Unit tests for the daily and period averages in stats.py.

Each test calls one function directly with a few hand-made rows, so the
expected values can be checked on paper (or in a spreadsheet) instead of being
copied from the code's output. Nothing is read from or written to disk.
"""

import pandas as pd
import pytest

from bp_report import data, stats


#------------------------------------------------------------------------------
# Helpers
#------------------------------------------------------------------------------
def master_table(rows: list[tuple[str, int, int]]) -> pd.DataFrame:
    """Build a master table from (date, sys, dia) rows; other columns stay empty."""
    df = pd.DataFrame(rows, columns=["date", "sys", "dia"])
    return df.reindex(columns=list(data.DTYPES)).astype(data.DTYPES)


def daily_table(rows: list[tuple[str, float, float]]) -> pd.DataFrame:
    """Build daily averages from (date, sys, dia) rows, indexed by date."""
    return pd.DataFrame(rows, columns=["date", "sys", "dia"]).set_index("date")


#------------------------------------------------------------------------------
# round_half_up
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (134.4, 134),
        (134.5, 135),  # Python's round() gives 134 (half to even)
        (135.5, 136),
        (85.0, 85),
    ],
)
def test_round_half_up(value: float, expected: int) -> None:
    assert stats.round_half_up(value) == expected


#------------------------------------------------------------------------------
# daily_means
#------------------------------------------------------------------------------
def test_daily_means_average_readings_per_day() -> None:
    master = master_table([
        ("2026-01-01", 140, 90),
        ("2026-01-01", 120, 80),
        ("2026-01-02", 136, 84),
    ])

    daily = stats.daily_means(master)

    assert daily.index.tolist() == ["2026-01-01", "2026-01-02"]
    assert daily["count"].tolist() == [2, 1]
    assert daily["sys"].tolist() == [130, 136]
    assert daily["dia"].tolist() == [85, 84]


def test_daily_means_range_is_inclusive() -> None:
    master = master_table([
        ("2026-01-01", 120, 80),
        ("2026-01-02", 130, 80),
        ("2026-01-03", 140, 80),
        ("2026-01-04", 150, 80),
    ])

    daily = stats.daily_means(master, "2026-01-02", "2026-01-03")

    assert daily.index.tolist() == ["2026-01-02", "2026-01-03"]


def test_daily_means_empty_range() -> None:
    master = master_table([("2026-01-01", 120, 80)])
    assert stats.daily_means(master, "2025-01-01", "2025-12-31").empty


#------------------------------------------------------------------------------
# monthly_means
#------------------------------------------------------------------------------
def test_monthly_means_count_each_day_once() -> None:
    # January readings average 120 / 80; the daily averages average 115 / 77.5
    master = master_table([
        ("2026-01-01", 140, 90),
        ("2026-01-01", 120, 80),
        ("2026-01-02", 100, 70),
        ("2026-02-01", 150, 95),
    ])

    months = stats.monthly_means(stats.daily_means(master))

    assert [str(m) for m in months.index] == ["2026-01", "2026-02"]
    assert months["sys"].tolist() == [115, 150]
    assert months["dia"].tolist() == [77.5, 95]


#------------------------------------------------------------------------------
# describe
#------------------------------------------------------------------------------
def test_describe_counts_each_day_once() -> None:
    master = master_table([
        ("2026-01-01", 140, 90),
        ("2026-01-01", 120, 80),  # Day average 130 / 85
        ("2026-01-02", 136, 84),
    ])

    summary = stats.describe(stats.daily_means(master))

    assert summary["days"] == 2
    assert summary["sys"] == pytest.approx(133)
    assert summary["dia"] == pytest.approx(84.5)
    assert summary["sys_high"] == 0.5  # Only 136 reaches 135
    assert summary["dia_high"] == 0.5  # 85 counts as high (>=)


def test_describe_quartiles_match_spreadsheet() -> None:
    # Linear interpolation, like QUARTILE.INC in Excel or LibreOffice
    daily = daily_table([
        ("2026-01-01", 120, 70),
        ("2026-01-02", 150, 100),
        ("2026-01-03", 130, 80),
        ("2026-01-04", 140, 90),
    ])

    summary = stats.describe(daily)

    quartiles = summary[["sys_q1", "sys_q3", "dia_q1", "dia_q3"]].tolist()
    assert quartiles == pytest.approx([127.5, 142.5, 77.5, 92.5])


@pytest.mark.parametrize(
    ("systolic", "diastolic", "high"),
    [
        (134, 84, 0),
        (135, 85, 1),  # The limit itself counts as high
        (134.5, 84.5, 0),  # Shown rounded as 135 / 85, but still below the limit
    ],
)
def test_describe_limit_boundary(systolic: float, diastolic: float, high: int) -> None:
    summary = stats.describe(daily_table([("2026-01-01", systolic, diastolic)]))

    assert summary["sys_high"] == high
    assert summary["dia_high"] == high


def test_describe_single_day() -> None:
    summary = stats.describe(daily_table([("2026-01-01", 130, 80)]))

    assert summary["days"] == 1
    assert summary["sys_q1"] == summary["sys_q3"] == 130


#------------------------------------------------------------------------------
# summarize
#------------------------------------------------------------------------------
def test_summarize_splits_calendar_quarters() -> None:
    daily = daily_table([
        ("2026-03-31", 120, 80),
        ("2026-04-01", 140, 90),
        ("2026-06-30", 150, 90),
    ])

    quarters = stats.summarize(daily, "Q")

    assert [str(q) for q in quarters.index] == ["2026Q1", "2026Q2"]
    assert quarters["days"].tolist() == [1, 2]
    assert quarters["sys"].tolist() == [120, 145]


def test_summarize_keeps_empty_periods() -> None:
    daily = daily_table([
        ("2024-06-01", 130, 80),
        ("2026-06-01", 140, 90),
    ])

    years = stats.summarize(daily, "Y")

    assert [p.year for p in years.index] == [2024, 2025, 2026]
    assert years["days"].isna().tolist() == [False, True, False]


#------------------------------------------------------------------------------
# Full year
# - 2024 has 366 days: alternating days at 130 / 80 and 140 / 90, each the
#   average of two readings 10 apart. Every expected value follows from that.
#------------------------------------------------------------------------------
def test_full_year_known_by_design() -> None:
    rows = []
    for i, day in enumerate(pd.date_range("2024-01-01", "2024-12-31")):
        systolic, diastolic = (130, 80) if i % 2 == 0 else (140, 90)
        rows += [
            (f"{day:%Y-%m-%d}", systolic - 5, diastolic - 5),
            (f"{day:%Y-%m-%d}", systolic + 5, diastolic + 5),
        ]

    daily = stats.daily_means(master_table(rows))
    year = stats.summarize(daily, "Y").iloc[0]
    quarters = stats.summarize(daily, "Q")

    assert year["days"] == 366
    assert year[["sys", "dia"]].tolist() == pytest.approx([135, 85])
    assert year[["sys_q1", "sys_q3", "dia_q1", "dia_q3"]].tolist() == [130, 140, 80, 90]
    assert year["sys_high"] == 0.5
    assert year["dia_high"] == 0.5  # The 85 average itself is never a single day
    assert quarters["days"].tolist() == [91, 91, 92, 92]
