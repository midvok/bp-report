"""
Load import files into one normalized master table.

The master table (bp.csv) has one row per reading. Its columns, the import
format and the merge rules are specified in docs/data-format.md.
"""

import re
import shutil
from datetime import date
from pathlib import Path

import pandas as pd

#------------------------------------------------------------------------------
# CONSTANTS
#------------------------------------------------------------------------------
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

# Minutes a manual reading may differ from an imported copy of it
MATCH_MINUTES = 60

# Daily backups of bp.csv to keep
BACKUP_KEEP = 30


#------------------------------------------------------------------------------
# PARSING & VALIDATION
#------------------------------------------------------------------------------
def header_key(col: object) -> str:
    """Normalize a header for matching: no unit, lowercase, "_" for spaces."""
    base = str(col).split(" (")[0].strip().lower()
    return re.sub(r"[\s_]+", "_", base)


def clean_text(col: pd.Series) -> pd.Series:
    """Strip text cells and turn blanks and "-" into missing values."""
    text = col.astype("string").str.strip()
    return text.mask(text.isin(["", "-"]))


#------------------------------------------------------------------------------
# - ISO first: day-first parsing would misread "2026-12-05" as 12 May.
# - ISO guard: mask "YYYY-*" before fallback so "2026-13-01" stays NA.
# - Fallback: parse non-ISO numeric dates day-first ("5.12.2026" -> Dec 5).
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

    not_iso = text.mask(text.str.match(r"\d{4}-", na=False))
    other = pd.to_datetime(not_iso, format="mixed", dayfirst=True, errors="coerce")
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


#------------------------------------------------------------------------------
# - Bounds: reuse LIMITS so skip messages stay in sync with implausible().
# - Order: report SYS <= DIA only when both are in range (avoids 13/84 noise).
#------------------------------------------------------------------------------
def implausible_reason(row: pd.Series) -> str:
    """Return a short explanation of why a row failed implausible()."""
    labels = {"sys": "SYS", "dia": "DIA", "pulse": "pulse"}
    reasons: list[str] = []
    range_bad = set()

    for col, (low, high) in LIMITS.items():
        if pd.isna(row[col]):
            continue

        value = int(row[col])
        if value < low:
            reasons.append(f"{labels[col]} < {low} ({low}–{high})")
            range_bad.add(col)
        elif value > high:
            reasons.append(f"{labels[col]} > {high} ({low}–{high})")
            range_bad.add(col)

    both_in_range = not ({"sys", "dia"} & range_bad)
    if (both_in_range and pd.notna(row["sys"]) and pd.notna(row["dia"])
            and int(row["sys"]) <= int(row["dia"])):
        reasons.append("SYS ≤ DIA")

    return ", ".join(reasons)


def default_source(df: pd.DataFrame) -> pd.Series:
    """Return "omron" for rows from an OMRON device, "legacy" for all others."""
    device = df.get("device", pd.Series(pd.NA, index=df.index, dtype="string"))
    omron = device.str.contains("omron", case=False).fillna(False).astype(bool)
    return pd.Series("legacy", index=df.index, dtype="string").mask(omron, "omron")


#------------------------------------------------------------------------------
# IMPORT & NORMALIZATION
#------------------------------------------------------------------------------
# - Headers: map via header_key() and ignore unknown columns.
# - Flags: missing column stays NA (unknown); empty cell in column becomes 0.
# - Source: file `source` column > `source` arg > default_source().
# - Filtering: drop incomplete rows; split implausible rows for reporting.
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
        # OMRON exports keep readings in "BP Readings"; others use sheet one
        with pd.ExcelFile(path) as book:
            sheet = "BP Readings" if "BP Readings" in book.sheet_names else 0
            raw = pd.read_excel(book, sheet_name=sheet)

    return normalize(raw, source)


#------------------------------------------------------------------------------
# MASTER TABLE & MERGING
#------------------------------------------------------------------------------
def read_master(path: Path) -> pd.DataFrame:
    """Read bp.csv, or return an empty master table if it doesn't exist yet."""
    if not path.exists():
        return pd.DataFrame({col: pd.Series(dtype=t) for col, t in DTYPES.items()})

    # Add columns that older master tables lack, as unknown
    df = pd.read_csv(path, dtype=DTYPES)
    return df.reindex(columns=list(DTYPES)).astype(DTYPES)


def write_master(df: pd.DataFrame, path: Path) -> None:
    """Write bp.csv atomically, so a crash never leaves a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)

    # Write a temp file, then swap it in with one rename
    tmp = path.with_suffix(".csv.tmp")
    df.to_csv(tmp, index=False)
    tmp.replace(path)


#------------------------------------------------------------------------------
# - Key: deduplicate on KEY (date, time, sys, dia) for safe overlapping runs.
# - Precedence: copy with pulse wins (exports beat legacy); else newest wins
#   so re-imports refresh device and flags.
#------------------------------------------------------------------------------
def merge(master: pd.DataFrame, new: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """
    Merge new readings into the master table.

    Args:
        master: Current master table.
        new:    Normalized readings to add.
    Returns:
        A tuple of (merged table newest-first, number of new rows).
    """
    # Sort rows with a pulse last, keeping file order otherwise, then keep the last
    combined = pd.concat([master, new], ignore_index=True)
    combined = combined.sort_values("pulse", key=lambda s: s.notna(), kind="stable")

    # Newest first, like OMRON exports; untimed readings end their day
    merged = combined.drop_duplicates(KEY, keep="last").sort_values(
        ["date", "time"], ascending=False, na_position="last", ignore_index=True
    )
    return merged, len(merged) - len(master)


#------------------------------------------------------------------------------
# - Match: same date, SYS, DIA, within MATCH_MINUTES (or either time unknown),
#   and matching pulse when both have one.
# - Precedence: imported always wins, so result is independent of file order.
#------------------------------------------------------------------------------
def drop_manual_duplicates(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Drop manual readings that an imported reading already covers.

    Args:
        df: Merged master table.
    Returns:
        A tuple of (table without the duplicates, dropped manual readings).
    """
    is_manual = df["source"].fillna("").eq("manual")
    manual = df[is_manual].reset_index()
    imported = df[~is_manual]

    # Pair each manual reading with imported ones of the same day and values
    pairs = manual.merge(imported, on=["date", "sys", "dia"], suffixes=("", "_imp"))

    gap = (
        pd.to_datetime(pairs["time"], format="%H:%M") -
        pd.to_datetime(pairs["time_imp"], format="%H:%M")
    ).abs().dt.total_seconds() / 60
    close = gap.isna() | gap.le(MATCH_MINUTES)
    same_pulse = (pairs["pulse"] == pairs["pulse_imp"]).fillna(True)

    dup = pairs.loc[close & same_pulse, "index"].unique()
    return df.drop(index=dup), df.loc[dup]


#------------------------------------------------------------------------------
# BACKUP & ARCHIVE
#------------------------------------------------------------------------------
# - Daily snapshot: keep the state before the day's first edit for easy diffs.
# - Raw copy: copy bytes as is so even a corrupted bp.csv is preserved.
#------------------------------------------------------------------------------
def backup_master(path: Path, folder: Path) -> None:
    """Copy bp.csv to the backups folder, once a day, and prune old copies."""
    if not path.exists():
        return

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"bp.bak-{date.today().isoformat()}.csv"
    if not target.exists():
        shutil.copy2(path, target)

    for old in sorted(folder.glob("bp.bak-*.csv"))[:-BACKUP_KEEP]:
        old.unlink()


def archive(path: Path, readings: pd.DataFrame, folder: Path) -> Path:
    """
    Move an imported file to the archive folder, named by date range and source.

    Args:
        path:     Imported file to move.
        readings: Normalized readings loaded from the file.
        folder:   Archive directory (data/imported/).
    Returns:
        Destination path of the archived file.
    """
    folder.mkdir(parents=True, exist_ok=True)

    # Use the source as a file name suffix; "mixed" if the file has several
    sources = readings["source"].dropna().unique()
    label = sources[0] if len(sources) == 1 else "mixed"
    label = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")

    stem = f"{readings['date'].min()}_to_{readings['date'].max()}_{label}"
    target = folder / f"{stem}{path.suffix.lower()}"

    # Add a counter if this date range was archived before
    n = 2
    while target.exists():
        target = folder / f"{stem}_{n}{path.suffix.lower()}"
        n += 1

    return Path(shutil.move(path, target))


def archive_label(path: Path) -> str | None:
    """Return the source label of an archived file name, or None if it has none."""
    found = re.fullmatch(
        r"\d{4}-\d{2}-\d{2}_to_\d{4}-\d{2}-\d{2}_([a-z0-9-]+?)(?:_\d+)?", path.stem
    )
    label = found and found.group(1)
    return label if label and label != "mixed" else None
