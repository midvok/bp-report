"""Unit tests for the command-line validators and period resolution."""

import argparse
from datetime import date

import pandas as pd
import pytest

from bp_report.cli import resolve_months, resolve_years
from bp_report.cli_args import loose_date, report_period, stats_end, stats_start

YEAR = date.today().year


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-13", "2026-12-13"),
        ("13.12.2026", "2026-12-13"),
        ("13/12/2026", "2026-12-13"),
        ("5.12.26", "2026-12-05"),
        ("13 Dec 2026", "2026-12-13"),
        ("13/12", f"{YEAR}-12-13"),  # No year: the current one
        ("13.12.", f"{YEAR}-12-13"),
        ("3.4", f"{YEAR}-04-03"),  # Day first
    ],
)
def test_loose_date(text: str, expected: str) -> None:
    assert loose_date(text) == expected


@pytest.mark.parametrize("text", ["13 Dec", "Dec", "31/02", "2026-13-01", "13", "x"])
def test_loose_date_rejects(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        loose_date(text)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026", "2026-01-01"),
        ("2026-03", "2026-03-01"),
        ("2024-02", "2024-02-01"),
        ("2026-06-15", "2026-06-15"),
        ("15/6", f"{YEAR}-06-15"),
    ],
)
def test_stats_start(text: str, expected: str) -> None:
    assert stats_start(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026", "2026-12-31"),
        ("2026-03", "2026-03-31"),
        ("2024-02", "2024-02-29"),
        ("2026-02", "2026-02-28"),
        ("2026-06-15", "2026-06-15"),
    ],
)
def test_stats_end(text: str, expected: str) -> None:
    assert stats_end(text) == expected


@pytest.mark.parametrize("text", ["1899", "2026-00", "2026-13", "1899-01"])
def test_stats_bound_rejects(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        stats_start(text)
    with pytest.raises(argparse.ArgumentTypeError):
        stats_end(text)


@pytest.mark.parametrize("text", ["2026", "2026-03", "2024-02", " 2025-12 "])
def test_report_period(text: str) -> None:
    assert report_period(text) == text.strip()


@pytest.mark.parametrize(
    "text",
    ["2026-06-15", "15/6", "2026-00", "2026-13", "1899", "2026-3", "x"],
)
def test_report_period_rejects(text: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        report_period(text)


@pytest.mark.parametrize(
    ("start_raw", "end_raw", "count", "expected"),
    [
        (None, None, None, ("2026-01", "2026-12")),
        (None, None, 6, ("2026-07", "2026-12")),
        (None, None, 12, ("2026-01", "2026-12")),
        ("2020", None, None, ("2020-01", "2020-12")),
        ("2020-03", None, None, ("2020-03", "2021-02")),
        ("2025", None, 6, ("2025-01", "2025-06")),
        (None, "2025", 6, ("2025-07", "2025-12")),
        ("2025-03", None, 3, ("2025-03", "2025-05")),
        (None, "2025-05", 3, ("2025-03", "2025-05")),
        ("2025", "2025", None, ("2025-01", "2025-12")),
        ("2025-03", "2025-06", None, ("2025-03", "2025-06")),
        ("2026-09", None, None, ("2026-09", "2026-12")),
        (None, "2025-08", None, ("2024-09", "2025-08")),
    ],
)
def test_resolve_months(
    start_raw: str | None,
    end_raw: str | None,
    count: int | None,
    expected: tuple[str, str],
) -> None:
    first_m, last_m = resolve_months(start_raw, end_raw, count, "2026-12-15")
    assert (first_m,
            last_m) == (pd.Period(expected[0], "M"), pd.Period(expected[1], "M"))


@pytest.mark.parametrize(
    ("start_raw", "end_raw", "count"),
    [
        ("2025", "2026", 6),
        ("2026-06", "2026-03", None),
        ("2027-01", None, None),
    ],
)
def test_resolve_months_rejects(
    start_raw: str | None, end_raw: str | None, count: int | None
) -> None:
    with pytest.raises(SystemExit):
        resolve_months(start_raw, end_raw, count, "2026-12-15")


@pytest.mark.parametrize(
    ("start_raw", "end_raw", "count", "expected"),
    [
        (None, None, None, (2019, 2026)),
        (None, None, 5, (2022, 2026)),
        ("2021", None, 3, (2021, 2023)),
        (None, "2024", 3, (2022, 2024)),
        ("2022", "2025", None, (2022, 2025)),
        ("2023", None, None, (2023, 2026)),
        (None, "2022", None, (2019, 2022)),
    ],
)
def test_resolve_years(
    start_raw: str | None,
    end_raw: str | None,
    count: int | None,
    expected: tuple[int, int],
) -> None:
    result = resolve_years(start_raw, end_raw, count, "2019-04-01", "2026-12-15")
    assert result == expected


@pytest.mark.parametrize(
    ("start_raw", "end_raw", "count"),
    [
        ("2021", "2025", 3),
        ("2025", "2023", None),
        ("2024-03", None, None),
        (None, "2024-03", None),
    ],
)
def test_resolve_years_rejects(
    start_raw: str | None, end_raw: str | None, count: int | None
) -> None:
    with pytest.raises(SystemExit):
        resolve_years(start_raw, end_raw, count, "2019-04-01", "2026-12-15")
