"""Unit tests for the command-line validators."""

import argparse
from datetime import date

import pytest

from bp_report.cli_args import loose_date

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
