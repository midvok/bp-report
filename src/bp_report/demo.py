"""
Create a demo data folder with eight years of synthetic readings.

The readings end yesterday, so the dashboard always looks current. Course of
a made-up patient (quarterly averages; home limit 135 / 85):

    Months ago   SYS / DIA          Phase
    -----------  -----------------  ------------------------------
    96 - 63      130/82 -> 152/98   Slowly rising
    62 - 57      about 160 / 105    Severe hypertension (1st peak)
    56 - 42      130-138 / 84-89    First medication
    41 - 33      142/91 -> 150/97   Second, lower peak
    32 - 3       125-137 / 80-87    Second medication
    Last 3       about 128 / 81     End: below the home limit

Realism:
- Readings scatter about twice as much at the peaks (wider 25-75 % band).
- Winter and morning values run higher (+/- 4 / 2.5 mmHg by calendar
  season, so the values shift a little with the day the demo is made).
- Holidays leave gaps of 1-3 weeks; early years are sparse, like paper notes.

Files written:
- data/bp.csv:  Legacy rows (date and values only) for the first four years,
                then OMRON readings with time, pulse and flags, up to six
                months ago.
- data/inbox/:  OMRON connect-style CSV and XLSX exports of the last seven
                months; they overlap bp.csv by one month and hold one broken
                reading.
- profile.toml: Demo patient for the report header.

The same seed and end date always give the same files, so tests repeat.
"""

from datetime import date, timedelta
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from bp_report import data

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
SEED = 42
YEARS = 8  # Length of the demo range, ending yesterday
OMRON_MONTHS = 48  # Older readings are legacy rows: date and values only
MASTER_MONTHS = 6  # The latest months are only in the inbox exports

# Inbox exports as (months ago from, months ago to, file type); the CSV
# starts one month before MASTER_MONTHS, so it overlaps bp.csv
EXPORTS = [(7, 3, ".csv"), (3, 0, ".xlsx")]

# Share of days measured per year back, latest year first; early years are
# sparse, like paper notes
COVERAGE = [0.85, 0.8, 0.8, 0.7, 0.6, 0.5, 0.2, 0.06]

# Made-up course as (months ago, SYS, DIA), straight lines in between: two
# peaks of hypertension, each followed by a treatment step
COURSE = [
    (96, 127, 81),
    (79, 134, 86),
    (67, 146, 95),
    (62, 158, 105),  # Severe for three months
    (59, 158, 105),
    (57, 141, 91),  # First medication
    (51, 133, 85),
    (44, 137, 88),  # Effect wears off
    (38, 148, 96),  # Second peak for three months
    (35, 148, 96),
    (32, 137, 87),  # Second medication
    (22, 132, 84),
    (0, 128, 81),  # Season adds or takes up to 4 / 2.5 mmHg
]
SPREAD_FROM = 135  # SYS above which the readings scatter more
HOLIDAYS = 16  # Gaps of one to three weeks without readings
FLAG_CHANCE = {"ihb": 0.02, "movement": 0.03, "cuff_error": 0.04}

# Master columns -> OMRON connect export headers, and how the export spells flags
OMRON_HEADERS = {
    "date": "Date",
    "time": "Time",
    "sys": "Systolic (mmHg)",
    "dia": "Diastolic (mmHg)",
    "pulse": "Pulse (bpm)",
    "device": "Device",
    "ihb": "Irregular heartbeat detected",
    "movement": "Body Movement",
    "cuff_error": "Cuff wrap guide",
}
DETECTED = {1: "Detected", 0: ""}
CUFF_OK = {1: "Not OK", 0: "OK"}

PROFILE = """\
# Demo patient: every reading in this folder is synthetic
name = "John von Demo"
born = "Jan 1, 1970"
device = "OMRON Complete"
"""


#------------------------------------------------------------------------------
# SYNTHETIC DATA
#------------------------------------------------------------------------------
def months_ago(end: pd.Timestamp, months: int) -> pd.Timestamp:
    """Return the day the given number of months before end."""
    return end - pd.DateOffset(months=months)


#------------------------------------------------------------------------------
# - Signal: interpolate COURSE, add +/-4/2.5 mmHg seasonality and 14-day noise.
# - Spread: scale scatter up above SPREAD_FROM (+1 per 25 mmHg SYS).
#------------------------------------------------------------------------------
def daily_levels(rng: np.random.Generator, days: pd.DatetimeIndex) -> pd.DataFrame:
    """
    Return the made-up true blood pressure of every day.

    Args:
        rng:  Random generator.
        days: Every calendar day of the demo range.
    Returns:
        A table indexed by day with the columns sys and dia (unrounded) and
        spread, the factor for the day-to-day variation.
    """
    end = days[-1]
    anchors = [(months_ago(end, months) - days[0]).days for months, *_ in COURSE]
    elapsed = (days - days[0]).days
    systolic = np.interp(elapsed, anchors, [sys for _, sys, _ in COURSE])
    diastolic = np.interp(elapsed, anchors, [dia for *_, dia in COURSE])
    spread = 1 + np.clip(systolic - SPREAD_FROM, 0, None) / 25

    season = np.cos(2 * np.pi * (days.day_of_year.to_numpy() - 15) / 365.25)
    noise = pd.Series(rng.normal(0, 8, len(days)))
    weeks = noise.rolling(14, center=True, min_periods=1).mean().to_numpy() * spread

    return pd.DataFrame(
        {
            "sys": systolic + 4 * season + weeks,
            "dia": diastolic + 2.5 * season + 0.6 * weeks,
            "spread": spread,
        },
        index=days,
    )


def measured(rng: np.random.Generator, days: pd.DatetimeIndex) -> np.ndarray:
    """Return a mask of the days with readings, by COVERAGE and with holidays."""
    years_ago = ((days[-1] - days).days // 365.25).astype(int)
    coverage = np.array(COVERAGE)[np.minimum(years_ago, len(COVERAGE) - 1)]
    mask = rng.random(len(days)) < coverage

    # Keep the last month free of holidays and measure the last day, so recent
    # reports look complete and the demo always ends on its last day
    for start in rng.integers(0, len(days) - 30, HOLIDAYS):
        mask[start:start + rng.integers(7, 22)] = False

    mask[-1] = True
    return mask


#------------------------------------------------------------------------------
# - Legacy (hours=None): date, SYS, DIA only (no time, pulse, device, flags).
# - OMRON (hours set): add random time in range, pulse, device, and flags.
#------------------------------------------------------------------------------
def sample(
    rng: np.random.Generator,
    days: pd.DataFrame,
    offset: float,
    hours: tuple[int, int] | None,
) -> pd.DataFrame:
    """
    Draw one reading per day around the level of that day.

    Args:
        rng:    Random generator.
        days:   Day levels from daily_levels(), with the day's own variation.
        offset: mmHg added to SYS (half of it to DIA), e.g. for mornings.
        hours:  First and last hour of the readings; None for legacy rows.
    Returns:
        Readings with the columns of the master table they have values for.
    """
    n = len(days)
    dates = cast(pd.DatetimeIndex, days.index)
    systolic = days["sys"].to_numpy() + offset + rng.normal(0, 4, n)
    diastolic = days["dia"].to_numpy() + offset / 2 + rng.normal(0, 3, n)

    rows = pd.DataFrame({
        "date": dates.strftime("%Y-%m-%d"),
        "sys": systolic.round(),
        "dia": diastolic.round(),
    })
    if not hours:
        return rows.assign(source="legacy")

    minutes = rng.integers(hours[0] * 60, hours[1] * 60, n)
    rows["time"] = [f"{m // 60:02d}:{m % 60:02d}" for m in minutes]
    rows["pulse"] = rng.normal(70 + offset, 6, n).round()
    rows["source"] = "omron"
    rows["device"] = "OMRON Complete"
    for flag, chance in FLAG_CHANCE.items():
        rows[flag] = (rng.random(n) < chance).astype(int)

    return rows


#------------------------------------------------------------------------------
# - Variation: add per-day noise scaled by spread so daily averages scatter.
# - Schedule: OMRON days get morning (90%, +3 mmHg) and/or evening (60%, -2).
#------------------------------------------------------------------------------
def readings(
    rng: np.random.Generator, levels: pd.DataFrame, omron_start: pd.Timestamp
) -> pd.DataFrame:
    """Return all readings of the measured days as a master table, newest first."""
    variation = rng.normal(0, [6, 4], (len(levels), 2)) * levels[["spread"]].to_numpy()
    days = levels[["sys", "dia"]] + variation
    legacy = days[days.index < omron_start]
    omron = days[days.index >= omron_start]

    morning = rng.random(len(omron)) < 0.9
    evening = ~morning | (rng.random(len(omron)) < 0.6)

    rows = pd.concat([
        sample(rng, legacy, 0, None),
        sample(rng, omron[morning], 3, (6, 9)),
        sample(rng, omron[evening], -2, (19, 22)),
    ])
    rows = rows.reindex(columns=list(data.DTYPES)).astype(data.DTYPES)
    return rows.sort_values(
        ["date", "time"], ascending=False, na_position="last", ignore_index=True
    )


#------------------------------------------------------------------------------
# EXPORT & BUILD
#------------------------------------------------------------------------------
def omron_export(rows: pd.DataFrame) -> pd.DataFrame:
    """Convert readings to the headers and spelling of an OMRON connect export."""
    export = rows.assign(
        date=pd.to_datetime(rows["date"]).dt.strftime("%d %b %Y"),
        time=rows["time"].str.removeprefix("0"),
        ihb=rows["ihb"].map(DETECTED),
        movement=rows["movement"].map(DETECTED),
        cuff_error=rows["cuff_error"].map(CUFF_OK),
    )
    return export[list(OMRON_HEADERS)].rename(columns=OMRON_HEADERS)


#------------------------------------------------------------------------------
# - Broken row: inject one SYS=13 reading into the CSV so bp import warns.
# - XLSX dates: store Date as real Excel date cells, not text.
#------------------------------------------------------------------------------
def create(home: Path, seed: int = SEED, end: date | None = None) -> None:
    """
    Write demo readings, inbox exports and a profile into a data folder.

    Args:
        home: Data folder; created if missing.
        seed: Random seed; the same seed and end give the same files.
        end:  Last day of the readings; None means yesterday.
    Raises:
        FileExistsError: If the folder already holds files.
    """
    if home.exists() and any(home.iterdir()):
        raise FileExistsError(f"Demo data needs a new or empty folder: {home}")

    # 1. Generate all readings up to the end day
    last_day = pd.Timestamp(end or date.today() - timedelta(days=1))
    days = pd.date_range(months_ago(last_day, 12 * YEARS), last_day)
    omron_start = months_ago(last_day, OMRON_MONTHS)

    rng = np.random.default_rng(seed)
    levels = daily_levels(rng, days)
    rows = readings(rng, levels[measured(rng, days)], omron_start)

    # 2. Write the master table with the older readings
    inbox = home / "data" / "inbox"
    inbox.mkdir(parents=True)
    master_end = f"{months_ago(last_day, MASTER_MONTHS):%Y-%m-%d}"
    rows[rows["date"] <= master_end].to_csv(home / "data" / "bp.csv", index=False)

    # 3. Write the newer readings as inbox exports
    for months_from, months_to, suffix in EXPORTS:
        first = f"{months_ago(last_day, months_from) + timedelta(days=1):%Y-%m-%d}"
        last = f"{months_ago(last_day, months_to):%Y-%m-%d}"
        export = omron_export(rows[rows["date"].between(first, last)])
        path = inbox / f"Your Requested OMRON Report from {first} to {last}{suffix}"

        if suffix == ".csv":
            broken = export.iloc[[0]].assign(**{"Systolic (mmHg)": 13})
            pd.concat([export, broken]).to_csv(path, index=False, encoding="utf-8-sig")
        else:
            export["Date"] = pd.to_datetime(export["Date"], format="%d %b %Y")
            export.to_excel(path, sheet_name="BP Readings", index=False)

    (home / "profile.toml").write_text(PROFILE)
