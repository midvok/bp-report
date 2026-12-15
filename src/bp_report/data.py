"""
Load import files into one normalized master table.

The master table (bp.csv) has one row per reading. Its columns, the import
format and the merge rules are specified in docs/data-format.md.
"""

import os
import re
import shutil
import sys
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
    "device": "string",
    "ihb": "Int64",
    "movement": "Int64",
    "cuff_error": "Int64",
}

# Columns that identify one reading when merging
KEY = ["date", "time", "sys", "dia"]

# Columns every import file must have
REQUIRED = {"date", "sys", "dia"}

# Quality flags: 1 = problem detected, 0 = none, empty = unknown
FLAGS = ["ihb", "movement", "cuff_error"]

# Import headers, as normalized by header_key() -> master names
HEADERS = {
    "date": "date",
    "time": "time",
    "sys": "sys",
    "systolic": "sys",
    "dia": "dia",
    "diastolic": "dia",
    "pulse": "pulse",
    "source": "source",
    "device": "device",
    "ihb": "ihb",
    "irregular_heartbeat": "ihb",
    "irregular_heartbeat_detected": "ihb",
    "movement": "movement",
    "body_movement": "movement",
    "cuff_error": "cuff_error",
    "cuff_wrap_guide": "cuff_error",
}

# Flag cell values (lowercase) -> stored flag; empty cells mean 0
FLAG_VALUES = {
    "1": 1,
    "true": 1,
    "yes": 1,
    "detected": 1,
    "not ok": 1,
    "0": 0,
    "false": 0,
    "no": 0,
    "ok": 0,
}

# Device names the app changed over time -> one stored name
DEVICE_ALIASES = {"Complete": "OMRON Complete"}

# Plausible ranges; values outside are almost always typos
LIMITS = {"sys": (60, 300), "dia": (30, 200), "pulse": (30, 250)}


def header_key(col: object) -> str:
    """Normalize a header for matching: no unit, lowercase, "_" for spaces."""
    base = str(col).split(" (")[0].strip().lower()
    return re.sub(r"[\s_]+", "_", base)


def clean_text(col: pd.Series) -> pd.Series:
    """Strip text cells and turn blanks and "-" into missing values."""
    text = col.astype("string").str.strip()
    return text.mask(text.isin(["", "-"]))


#------------------------------------------------------------------------------
# - ISO dates are parsed first, because day-first parsing would read
#   "2026-12-05" as 12 May.
# - Other numeric dates are read day first ("5.12.2026" is 5 December).
#------------------------------------------------------------------------------
def parse_date(col: pd.Series) -> pd.Series:
    """
    Convert date cells to YYYY-MM-DD.

    Args:
        col: Raw date cells, e.g. "2026-12-05", "05 Dec 2026", "5.12.2026",
             a date or a timestamp.
    Returns:
        A string column with YYYY-MM-DD dates; unreadable cells are empty.
    """
    text = col.astype("string").str.strip()
    iso = pd.to_datetime(text, format="ISO8601", errors="coerce")
    other = pd.to_datetime(text, format="mixed", dayfirst=True, errors="coerce")
    return iso.fillna(other).dt.strftime("%Y-%m-%d")


def parse_time(col: pd.Series) -> pd.Series:
    """
    Convert time cells to HH:MM, keeping empty cells empty.

    Args:
        col: Raw time cells, e.g. "7:05", "07:05:59" or a time object.
    Returns:
        A string column with HH:MM times.
    Raises:
        ValueError: If a time uses the 12-hour format (AM/PM).
    """
    text = col.astype("string")
    if text.str.contains(r"[ap]\.?m\b", case=False, na=False).any():
        raise ValueError("12-hour times (AM/PM) are not supported")

    # Keep HH:MM only and pad single-digit hours
    return text.str.extract(r"^\s*(\d{1,2}:\d{2})", expand=False).str.zfill(5)


def parse_flag(col: pd.Series) -> pd.Series:
    """
    Convert a flag column to 1 (problem detected) or 0 (none).

    Args:
        col: Raw flag cells, e.g. "Detected", "Not OK", "yes" or empty.
    Returns:
        An Int64 column with 1 or 0; empty cells become 0.
    Raises:
        ValueError: If a cell holds a value not listed in FLAG_VALUES.
    """
    text = clean_text(col).str.lower()
    flags = text.map(FLAG_VALUES)

    if unknown := sorted(set(text[text.notna() & flags.isna()])):
        raise ValueError(f"unknown {col.name} values {unknown}")

    return flags.fillna(0).astype("Int64")


def implausible(df: pd.DataFrame) -> pd.Series:
    """Return a mask of rows with values outside the plausible ranges."""
    bad = df["sys"] <= df["dia"]
    for col, (low, high) in LIMITS.items():
        bad |= df[col].notna() & ~df[col].between(low, high)

    return bad.fillna(False).astype(bool)


def default_source(df: pd.DataFrame) -> pd.Series:
    """Return "omron" for rows from an OMRON device, "legacy" for all others."""
    device = df.get("device", pd.Series(pd.NA, index=df.index, dtype="string"))
    omron = device.str.contains("omron", case=False).fillna(False).astype(bool)
    return pd.Series("legacy", index=df.index, dtype="string").mask(omron, "omron")


#------------------------------------------------------------------------------
# - Headers are matched without case and unit, so "Systolic (mmHg)",
#   "SYSTOLIC" and "systolic" are the same column; unknown ones are ignored.
# - Date may be text ("05 Dec 2026"), a date, or a full timestamp, so only its
#   date part is kept and the time always comes from the time column.
# - Times are cut to HH:MM, so CSV and XLSX copies of a reading match exactly.
# - A missing flag column leaves the flag unknown; an empty flag cell means 0.
# - Rows without a source cell take --source, else "omron" for OMRON devices
#   and "legacy" for all others.
# - Rows without date, SYS or DIA are dropped; implausible rows are returned
#   apart, so the caller can report them.
#------------------------------------------------------------------------------
def normalize(
    raw: pd.DataFrame, source: str | None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Convert a raw import table to the master schema.

    Args:
        raw:    Table with import headers (see docs/data-format.md).
        source: Source label for rows without their own "source" value; None
                picks one by device.
    Returns:
        A tuple of (readings, implausible rows), both in the master schema.
    Raises:
        ValueError: If a required column is missing or two headers map to the
            same column, a time uses AM/PM, or a flag value is unknown.
    """
    # 1. Map known headers to master names
    names = {
        col: HEADERS[key] for col in raw.columns if (key := header_key(col)) in HEADERS
    }

    targets = list(names.values())
    if dupes := sorted({name for name in targets if targets.count(name) > 1}):
        raise ValueError(f"duplicate columns {dupes}")

    df = raw[list(names)].rename(columns=names)
    if missing := REQUIRED - set(df.columns):
        raise ValueError(f"missing columns {sorted(missing)}")

    # 2. Convert values to the master formats
    df["date"] = parse_date(df["date"])

    if "time" in df:
        df["time"] = parse_time(df["time"])

    for col in ("sys", "dia", "pulse"):
        if col in df:
            df[col] = pd.to_numeric(df[col], errors="coerce").round()

    for col in FLAGS:
        if col in df:
            df[col] = parse_flag(df[col])

    if "device" in df:
        df["device"] = clean_text(df["device"]).replace(DEVICE_ALIASES)

    # The file's own source column wins; then --source, then the device
    fallback = source or default_source(df)
    if "source" in df:
        df["source"] = clean_text(df["source"]).fillna(fallback)
    else:
        df["source"] = fallback

    # 3. Drop incomplete rows and split off implausible ones
    df = df.reindex(columns=list(DTYPES)).dropna(subset=["date", "sys", "dia"])
    df = df.astype(DTYPES).reset_index(drop=True)

    bad = implausible(df)
    return df[~bad].reset_index(drop=True), df[bad].reset_index(drop=True)


def load_export(path: Path, source: str | None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Load one CSV or XLSX import file into the master schema.

    Args:
        path:   Import file.
        source: Source label for rows without their own "source" value; None
                picks one by device.
    Returns:
        A tuple of (readings, implausible rows), as from normalize().
    Raises:
        ValueError: If the file doesn't match the import format.
    """
    if path.suffix.lower() == ".csv":
        raw = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
    else:
        # Omron exports keep readings in "BP Readings"; others use sheet one
        with pd.ExcelFile(path) as book:
            sheet = "BP Readings" if "BP Readings" in book.sheet_names else 0
            raw = pd.read_excel(book, sheet_name=sheet)

    return normalize(raw, source)


def read_master() -> pd.DataFrame:
    """Read bp.csv, or return an empty master table if it doesn't exist yet."""
    if not MASTER.exists():
        return pd.DataFrame({col: pd.Series(dtype=t) for col, t in DTYPES.items()})

    # Add columns that older master tables lack, as unknown
    df = pd.read_csv(MASTER, dtype=DTYPES)
    return df.reindex(columns=list(DTYPES)).astype(DTYPES)


def write_master(df: pd.DataFrame) -> None:
    """Write bp.csv atomically, so a crash never leaves a half-written file."""
    MASTER.parent.mkdir(parents=True, exist_ok=True)

    # Write a temp file, then swap it in with one rename
    tmp = MASTER.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(MASTER)


#------------------------------------------------------------------------------
# - A reading is identified by date, time, SYS and DIA, so overlapping imports
#   are counted once.
# - On duplicates, a copy with a pulse beats one without (exports beat legacy
#   rows); otherwise the newly imported copy wins, so re-imports update the
#   device and flags of existing rows.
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
    # Sort rows with a pulse last, keeping file order otherwise, then keep the last
    combined = pd.concat([master, new], ignore_index=True)
    combined = combined.sort_values("pulse", key=lambda s: s.notna(), kind="stable")

    merged = combined.drop_duplicates(KEY, keep="last").sort_values(
        ["date", "time"], na_position="first", ignore_index=True
    )
    return merged, len(merged) - len(master)


def archive(path: Path, readings: pd.DataFrame) -> Path:
    """Move an imported file to imported/, named after its dates and source."""
    IMPORTED.mkdir(parents=True, exist_ok=True)

    # Use the source as a file name suffix; "mixed" if the file has several
    sources = readings["source"].dropna().unique()
    label = sources[0] if len(sources) == 1 else "mixed"
    label = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")

    stem = f"{readings['date'].min()}_to_{readings['date'].max()}_{label}"
    target = IMPORTED / f"{stem}{path.suffix.lower()}"

    # Add a counter if this date range was archived before
    n = 2
    while target.exists():
        target = IMPORTED / f"{stem}_{n}{path.suffix.lower()}"
        n += 1

    return Path(shutil.move(path, target))
