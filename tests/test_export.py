"""Unit tests for the stats export tables."""

from pathlib import Path

import openpyxl
import pandas as pd

from bp_report import export


def test_period_table() -> None:
    daily = pd.DataFrame(
        {
            "count": [1, 1],
            "sys": [140.0, 120.0],
            "dia": [80.0, 90.0],
        },
        index=pd.Index(["2026-01-15", "2026-03-15"], name="date"),
    )
    table = export.period_table(daily, "M")

    assert list(table["period"]) == ["2026-01", "2026-03"]  # February had no readings
    assert list(table["end"]) == ["2026-01-31", "2026-03-31"]
    assert list(table["sys_high"]) == [1.0, 0.0]
    assert list(table["dia_high"]) == [0.0, 1.0]


def test_xlsx_shows_percent(tmp_path: Path) -> None:
    table = pd.DataFrame({"period": ["2026-01"], "sys_high": [0.25]})
    path = tmp_path / "stats.xlsx"
    export.write_xlsx(table, path, "Monthly")

    cell = openpyxl.load_workbook(path)["Monthly"]["B2"]
    assert (cell.value, cell.number_format) == (0.25, export.PERCENT_FORMAT)
