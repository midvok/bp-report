"""
Export the table of a `bp stats` view as a CSV or XLSX file.

The file holds the main table only (one row per day, month, quarter or year)
with plain numbers, for further work in a spreadsheet. The range summary,
changes and colors stay in the terminal.
"""

from pathlib import Path
from typing import cast

import pandas as pd

from bp_report import stats
from bp_report.datadir import DataDir

# File and sheet names per pandas period alias
VIEWS = {"D": "daily", "M": "monthly", "Q": "quarterly", "Y": "yearly"}

# Period labels that sort as text, e.g. 2026-12, 2026-Q4, 2026
PERIOD_FORMATS = {"M": "%Y-%m", "Q": "%Y-Q%q", "Y": "%Y"}

DECIMALS = 1  # Averages and percentiles
SHARE_DECIMALS = 3  # Shares of high days, 0-1, in steps of 0.1 %
SHARES = ["sys_high", "dia_high"]
PERCENT_FORMAT = "0%"  # Excel shows 0.5 as 50%


def daily_table(daily: pd.DataFrame) -> pd.DataFrame:
    """Return the daily averages as a table with a date column."""
    return daily.reset_index().round({"sys": DECIMALS, "dia": DECIMALS})


#------------------------------------------------------------------------------
# - Periods without readings are left out, like in the terminal.
# - start and end are the calendar bounds of the period, so a spreadsheet can
#   sort, filter and chart by real dates.
# - Shares of high days stay fractions (0-1), as spreadsheets expect for
#   percent cells.
#------------------------------------------------------------------------------
def period_table(daily: pd.DataFrame, freq: str) -> pd.DataFrame:
    """
    Summarize daily averages per calendar period, rounded for export.

    Args:
        daily: Daily averages (index: date; columns: count, sys, dia).
        freq:  "M", "Q" or "Y".
    Returns:
        A table with period, start, end and the columns of stats.describe().
    """
    summary = stats.summarize(daily, freq).dropna(subset=["days"])
    periods = cast(pd.PeriodIndex, summary.index)

    table = summary.round(DECIMALS)
    table["days"] = summary["days"].astype(int)
    table[SHARES] = summary[SHARES].round(SHARE_DECIMALS)

    table.insert(0, "period", periods.strftime(PERIOD_FORMATS[freq]))
    table.insert(1, "start", periods.start_time.strftime("%Y-%m-%d"))
    table.insert(2, "end", periods.end_time.strftime("%Y-%m-%d"))
    return table.reset_index(drop=True)


#------------------------------------------------------------------------------
# - Dates become real date cells, so Excel can sort, filter and chart them.
# - Columns are widened to fit the dates, which Excel would show as ####.
# - Shares get a percent format, so Excel shows 0.5 as 50%.
#------------------------------------------------------------------------------
def write_xlsx(table: pd.DataFrame, path: Path, sheet: str) -> None:
    """Write a table to an XLSX file with date cells and a frozen header row."""
    dates = [col for col in ("date", "start", "end") if col in table]
    table = table.assign(**{col: pd.to_datetime(table[col]).dt.date for col in dates})

    with pd.ExcelWriter(path, date_format="YYYY-MM-DD") as writer:
        table.to_excel(writer, sheet_name=sheet, index=False, freeze_panes=(1, 0))

        worksheet = writer.sheets[sheet]
        for header in worksheet[1]:
            width = max(len(str(header.value)), 10) + 2
            worksheet.column_dimensions[header.column_letter].width = width

            if header.value in SHARES:
                for cell in worksheet[header.column_letter][1:]:
                    cell.number_format = PERCENT_FORMAT


def build(daily: pd.DataFrame, freq: str, fmt: str, folder: DataDir) -> Path:
    """
    Write the table of a stats view to the reports folder.

    Args:
        daily:  Daily averages (index: date; columns: count, sys, dia).
        freq:   "D", "M", "Q" or "Y".
        fmt:    "csv" or "xlsx".
        folder: Data folder with the reports folder.
    Returns:
        The path of the written file.
    """
    view = VIEWS[freq]
    table = daily_table(daily) if freq == "D" else period_table(daily, freq)

    folder.reports.mkdir(parents=True, exist_ok=True)
    name = f"BP_stats_{view}_{daily.index[0]}_to_{daily.index[-1]}.{fmt}"
    path = folder.reports / name

    if fmt == "csv":
        table.to_csv(path, index=False)
    else:
        write_xlsx(table, path, view.capitalize())
    return path
