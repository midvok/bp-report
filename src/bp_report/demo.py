"""
Create a demo data folder with eight years of synthetic readings.

Course of a made-up patient (quarterly averages; home limit 135 / 85):

    Period              SYS / DIA          Phase
    ------------------  -----------------  ------------------------------
    2019 - 2021-Q3      130/82 -> 152/98   Slowly rising
    2021-Q4 - 2022-Q1   about 160 / 105    Severe hypertension (1st peak)
    2022-Q2 - 2023-Q2   130-138 / 84-89    First medication
    2023-Q3 - 2024-Q1   142/91 -> 150/97   Second, lower peak
    2024-Q2 - 2026-Q3   125-137 / 80-87    Second medication
    2026-Q4             about 130 / 83     End: below the home limit

Realism:
- Readings scatter about twice as much at the peaks (wider 25-75 % band).
- Winter and morning values run higher; holidays leave gaps of 1-3 weeks.
- Early years are sparse, like paper notes.

Files written:
- data/bp.csv:  Legacy rows (date and values only) until 2022, then OMRON
                readings with time, pulse and flags until mid-2026.
- data/inbox/:  OMRON connect-style CSV and XLSX exports up to END; they
                overlap bp.csv by one month and hold one broken reading.
- profile.toml: Demo patient for the report header.

The same seed always gives the same files, so screenshots and tests repeat.
"""

from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from bp_report import data

SEED = 42
START = "2019-01-01"
END = "2026-12-31"
OMRON_START = "2023-01-01"  # Older readings are legacy rows: date and values only
MASTER_END = "2026-06-30"  # Later readings are only in the inbox exports

# Inbox exports as (first day, last day, file type); the CSV overlaps bp.csv
EXPORTS = [("2026-06-01", "2026-09-30", ".csv"), ("2026-10-01", END, ".xlsx")]

# Share of days measured per year; early years are sparse, like paper notes
COVERAGE = {
    2019: 0.06,
    2020: 0.2,
    2021: 0.5,
    2022: 0.6,
    2023: 0.7,
    2024: 0.8,
    2025: 0.8,
    2026: 0.85,
}
# Made-up course as (date, SYS, DIA), straight lines in between: two peaks of
# hypertension, each followed by a treatment step
COURSE = [
    ("2019-01-01", 127, 81),
    ("2020-06-01", 134, 86),
    ("2021-06-01", 146, 95),
    ("2021-10-15", 158, 105),  # Severe until early February
    ("2022-02-01", 158, 105),
    ("2022-04-01", 141, 91),  # First medication
    ("2022-10-01", 133, 85),
    ("2023-05-01", 137, 88),  # Effect wears off
    ("2023-10-15", 148, 96),  # Second peak until February
    ("2024-02-01", 148, 96),
    ("2024-04-15", 137, 87),  # Second medication
    ("2025-03-01", 132, 84),
    ("2026-12-31", 126, 80),  # Winter brings it up to about 130 / 83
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
name = "Demo Patient"
born = "1961-04-12"
device = "OMRON Complete"
"""


#------------------------------------------------------------------------------
# - SYS and DIA follow COURSE; winter adds up to 4 / 2.5 mmHg and summer takes
#   it off, and smoothed noise makes some weeks run higher than others.
# - Spread grows by 1 for every 25 mmHg of SYS above SPREAD_FROM, so high
#   periods scatter about twice as much (wider 25–75 % band).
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
    anchors = (pd.to_datetime([day for day, *_ in COURSE]) - days[0]).days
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
    mask = rng.random(len(days)) < days.year.map(COVERAGE).to_numpy()

    # Keep the last month free of holidays and measure the last day, so recent
    # reports look complete and the demo always ends on END
    for start in rng.integers(0, len(days) - 30, HOLIDAYS):
        mask[start:start + rng.integers(7, 22)] = False

    mask[-1] = True
    return mask


#------------------------------------------------------------------------------
# - Without hours, the readings are legacy rows: no time, pulse, device or
#   flags, as typed from paper notes.
# - With hours, they look like OMRON readings at a random minute within them.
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
# - Each measured day gets its own variation on top of its level, scaled by
#   its spread, so daily averages scatter like real ones.
# - OMRON days have a morning reading (90 %) and an evening one (60 %), at
#   least one of them; mornings run 3 mmHg higher than the day.
#------------------------------------------------------------------------------
def readings(rng: np.random.Generator, levels: pd.DataFrame) -> pd.DataFrame:
    """Return all readings of the measured days as a sorted master table."""
    variation = rng.normal(0, [6, 4], (len(levels), 2)) * levels[["spread"]].to_numpy()
    days = levels[["sys", "dia"]] + variation
    legacy = days[days.index < OMRON_START]
    omron = days[days.index >= OMRON_START]

    morning = rng.random(len(omron)) < 0.9
    evening = ~morning | (rng.random(len(omron)) < 0.6)

    rows = pd.concat([
        sample(rng, legacy, 0, None),
        sample(rng, omron[morning], 3, (6, 9)),
        sample(rng, omron[evening], -2, (19, 22)),
    ])
    rows = rows.reindex(columns=list(data.DTYPES)).astype(data.DTYPES)
    return rows.sort_values(["date", "time"], na_position="first", ignore_index=True)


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
# - Refuses a folder with files in it, so real data is never overwritten.
# - The CSV export gets one broken reading (SYS 13), which bp import skips
#   with a warning.
# - The XLSX export stores dates as Excel date cells, not as text.
#------------------------------------------------------------------------------
def create(home: Path, seed: int = SEED) -> None:
    """
    Write demo readings, inbox exports and a profile into a data folder.

    Args:
        home: Data folder; created if missing.
        seed: Random seed; the same seed gives the same files.
    Raises:
        FileExistsError: If the folder already holds files.
    """
    if home.exists() and any(home.iterdir()):
        raise FileExistsError(f"Demo data needs a new or empty folder: {home}")

    # 1. Generate all readings
    rng = np.random.default_rng(seed)
    days = pd.date_range(START, END)
    levels = daily_levels(rng, days)
    rows = readings(rng, levels[measured(rng, days)])

    # 2. Write the master table with the older readings
    inbox = home / "data" / "inbox"
    inbox.mkdir(parents=True)
    rows[rows["date"] <= MASTER_END].to_csv(home / "data" / "bp.csv", index=False)

    # 3. Write the newer readings as inbox exports
    for first, last, suffix in EXPORTS:
        export = omron_export(rows[rows["date"].between(first, last)])
        path = inbox / f"Your Requested OMRON Report from {first} to {last}{suffix}"

        if suffix == ".csv":
            broken = export.iloc[[0]].assign(**{"Systolic (mmHg)": 13})
            pd.concat([export, broken]).to_csv(path, index=False, encoding="utf-8-sig")
        else:
            export["Date"] = pd.to_datetime(export["Date"], format="%d %b %Y")
            export.to_excel(path, sheet_name="BP Readings", index=False)

    (home / "profile.toml").write_text(PROFILE)
