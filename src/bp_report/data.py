"""
Load Omron exports and the legacy workbook into one normalized master table.

The master table (bp.csv) has one row per reading with the columns
date (YYYY-MM-DD), time (HH:MM, empty if unknown), sys, dia, pulse and source.
"""

import os
import shutil
import sys
import warnings
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

# Repo root: src/bp_report/data.py -> parents[2]
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


#------------------------------------------------------------------------------
# - Variables already set in the environment win over .env (dotenv default),
#   so `BP_HOME=... uv run bp ...` still works for tests.
# - Exits with a hint instead of a traceback when BP_HOME is missing.
#------------------------------------------------------------------------------
def find_home() -> Path:
    """Return the data folder from BP_HOME, loading it from .env if present."""
    load_dotenv(ENV_FILE)
    if home := os.environ.get("BP_HOME"):
        return Path(home).expanduser()

    sys.exit(f"bp: set BP_HOME in {ENV_FILE} (see .env.example)")


HOME = find_home()
MASTER = HOME / "data" / "bp.csv"
INBOX = HOME / "data" / "inbox"
IMPORTED = HOME / "data" / "imported"
REPORTS = HOME / "reports"
PROFILE = HOME / "profile.toml"

# Master columns and their dtypes; Int64 allows missing values
DTYPES = {
    "date": "string",
    "time": "string",
    "sys": "Int64",
    "dia": "Int64",
    "pulse": "Int64",
    "source": "string",
}

# Columns that identify one reading when merging
KEY = ["date", "time", "sys", "dia"]

# Headers (without the unit) in Omron exports and the legacy sheet -> master names
HEADERS = {
    "Date": "date",
    "Time": "time",
    "Systolic": "sys",
    "SYS": "sys",
    "Diastolic": "dia",
    "DIA": "dia",
    "Pulse": "pulse",
}

# The legacy workbook uses slicers, which openpyxl can't read (harmless)
warnings.filterwarnings("ignore", "Slicer List", UserWarning)


#------------------------------------------------------------------------------
# - Columns are matched by header without the unit, e.g. "Systolic (mmHg)",
#   so extra columns (like a hand-added "Date+Time") are ignored.
# - Date may be text ("05 Dec 2026"), a date, or a full timestamp with seconds,
#   so only its date part is kept and the time always comes from "Time".
# - Times are cut to HH:MM, so CSV and XLSX copies of a reading match exactly.
# - Rows without date, SYS or DIA are dropped; a missing time or pulse is kept.
#------------------------------------------------------------------------------
def normalize(raw: pd.DataFrame, source: str) -> pd.DataFrame:
    """
    Convert a raw export table to the master schema.

    Args:
        raw:    Table with Omron or legacy column headers.
        source: Label stored in the "source" column ("omron" or "legacy").
    Returns:
        A table with the master columns and dtypes.
    Raises:
        ValueError: If the date, time, SYS or DIA column is missing.
    """
    # Map known headers to master names, ignoring the unit
    names = {
        col: HEADERS[base]
        for col in raw.columns
        if (base := str(col).split(" (")[0].strip()) in HEADERS
    }

    df = raw[list(names)].rename(columns=names)
    missing = {"date", "time", "sys", "dia"} - set(df.columns)
    if missing:
        raise ValueError(f"missing columns {sorted(missing)}")

    dates = pd.to_datetime(df["date"], format="mixed", dayfirst=True, errors="coerce")
    df["date"] = dates.dt.strftime("%Y-%m-%d")

    # Keep HH:MM only and pad single-digit hours
    df["time"] = (
        df["time"]
        .astype("string")
        .str.extract(r"^(\d{1,2}:\d{2})", expand=False)
        .str.zfill(5)
    )

    for col in ("sys", "dia", "pulse"):
        df[col] = pd.to_numeric(df.get(col), errors="coerce")

    df["source"] = source
    df = df.reindex(columns=list(DTYPES)).dropna(subset=["date", "sys", "dia"])
    return df.astype(DTYPES).reset_index(drop=True)


def load_export(path: Path) -> pd.DataFrame:
    """Load one Omron CSV or XLSX export into the master schema."""
    if path.suffix.lower() == ".csv":
        raw = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    else:
        raw = pd.read_excel(path, sheet_name="BP Readings")

    return normalize(raw, source="omron")


def load_legacy(path: Path) -> pd.DataFrame:
    """Load the "BP Data" sheet of the old Excel workbook into the master schema."""
    raw = pd.read_excel(path, sheet_name="BP Data", header=4, usecols="B:E")
    return normalize(raw, source="legacy")


def read_master() -> pd.DataFrame:
    """Read bp.csv, or return an empty master table if it doesn't exist yet."""
    if not MASTER.exists():
        return pd.DataFrame({col: pd.Series(dtype=t) for col, t in DTYPES.items()})

    return pd.read_csv(MASTER, dtype=DTYPES)


def write_master(df: pd.DataFrame) -> None:
    """Write bp.csv atomically, so a crash never leaves a half-written file."""
    MASTER.parent.mkdir(parents=True, exist_ok=True)

    # Write a temp file, then swap it in with one rename
    tmp = MASTER.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(MASTER)


#------------------------------------------------------------------------------
# - A reading is identified by date, time, SYS and DIA, so overlapping exports
#   and readings already copied into the legacy sheet are counted once.
# - On duplicates, the row with a pulse value wins (exports beat legacy rows).
#------------------------------------------------------------------------------
def merge(master: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """
    Merge new readings into the master table.

    Args:
        master: Current master table.
        new:    Normalized readings to add.
    Returns:
        A tuple of (merged table sorted by date and time, number of new rows).
    """
    # Sort rows with a pulse last, so dropping duplicates keeps them
    combined = pd.concat([master, new], ignore_index=True)
    combined = combined.sort_values("pulse", na_position="first", kind="stable")

    merged = combined.drop_duplicates(KEY, keep="last").sort_values(
        ["date", "time"], na_position="first", ignore_index=True
    )
    return merged, len(merged) - len(master)


def archive(path: Path, readings: pd.DataFrame) -> Path:
    """Move an imported export to imported/, renamed to its first and last date."""
    IMPORTED.mkdir(parents=True, exist_ok=True)
    stem = f"{readings['date'].min()}_{readings['date'].max()}"
    target = IMPORTED / f"{stem}{path.suffix.lower()}"

    # Add a counter if this date range was archived before
    n = 2
    while target.exists():
        target = IMPORTED / f"{stem}_{n}{path.suffix.lower()}"
        n += 1

    return Path(shutil.move(path, target))
