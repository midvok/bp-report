"""
Unit tests for reading, cleaning and merging readings in data.py.

Most tests feed a parser a few raw cells, as an import file would hold them.
The load_export() and master table tests write small files to a temporary
folder from pytest's tmp_path fixture.
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd
import pytest

from bp_report import data


#------------------------------------------------------------------------------
# Helpers
#------------------------------------------------------------------------------
def master_rows(rows: Sequence[Mapping[str, object]]) -> pd.DataFrame:
    """Build a master table from dicts; missing columns stay empty."""
    return pd.DataFrame(rows).reindex(columns=list(data.DTYPES)).astype(data.DTYPES)


def omron_export() -> pd.DataFrame:
    """Return a raw import table spelled like an OMRON connect export."""
    return pd.DataFrame({
        "Date": ["05 Dec 2026", "05 Dec 2026", "06 Dec 2026"],
        "Time": ["7:05", "19:30", "8:00"],
        "Systolic (mmHg)": ["135", "128", "141"],
        "Diastolic (mmHg)": ["83", "79", "88"],
        "Pulse (bpm)": ["80", "72", "-"],
        "Device": ["Complete", "Complete", "OMRON Complete"],
        "Irregular heartbeat detected": ["", "Detected", ""],
        "Cuff wrap guide": ["OK", "Not OK", "OK"],
        "Notes": ["", "", "after coffee"],
    })


#------------------------------------------------------------------------------
# header_key
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Systolic (mmHg)", "systolic"),
        ("SYS", "sys"),
        (" Body Movement ", "body_movement"),
        ("Cuff  wrap_guide", "cuff_wrap_guide"),
    ],
)
def test_header_key(header: str, expected: str) -> None:
    assert data.header_key(header) == expected


#------------------------------------------------------------------------------
# clean_text
#------------------------------------------------------------------------------
def test_clean_text_blanks_become_missing() -> None:
    result = data.clean_text(pd.Series([" Complete ", "", "  ", "-", None]))

    expected = pd.Series(["Complete", pd.NA, pd.NA, pd.NA, pd.NA], dtype="string")
    pd.testing.assert_series_equal(result, expected)


#------------------------------------------------------------------------------
# parse_date
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    "value",
    [
        "2026-12-05",
        "05 Dec 2026",
        "Dec 5, 2026",  # US text date: month first, but never ambiguous
        "5.12.2026",
        "05/12/2026",  # Day first, also with slashes (not US month first)
        "2026-12-05 10:41:00",
        datetime(2026, 12, 5, 10, 41),  # Excel date cell
        date(2026, 12, 5),
    ],
)
def test_parse_date_formats(value: object) -> None:
    assert data.parse_date(pd.Series([value])).iloc[0] == "2026-12-05"


def test_parse_date_mixed_column() -> None:
    # ISO dates must stay ISO even next to day-first dates in the same column
    result = data.parse_date(pd.Series(["2026-03-04", "03.04.2026", "nonsense"]))

    assert result.iloc[0] == "2026-03-04"
    assert result.iloc[1] == "2026-04-03"
    assert pd.isna(result.iloc[2])


def test_parse_date_broken_iso() -> None:
    # A typo in an ISO date must not be reread day first as another date
    assert pd.isna(data.parse_date(pd.Series(["2026-13-01"])).iloc[0])


#------------------------------------------------------------------------------
# parse_time
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("7:05", "07:05"),
        ("07:05:59", "07:05"),  # Seconds are cut, not rounded
        (" 19:30 ", "19:30"),
        (time(7, 5), "07:05"),  # Excel time cell
    ],
)
def test_parse_time_formats(value: object, expected: str) -> None:
    assert data.parse_time(pd.Series([value])).iloc[0] == expected


def test_parse_time_keeps_empty_cells_empty() -> None:
    assert data.parse_time(pd.Series(["7:05", None])).isna().tolist() == [False, True]


@pytest.mark.parametrize("value", ["7:05 PM", "7:05 am", "7:05 p.m."])
def test_parse_time_rejects_12_hour_format(value: str) -> None:
    with pytest.raises(ValueError, match="12-hour"):
        data.parse_time(pd.Series(["8:00", value]))


#------------------------------------------------------------------------------
# parse_flag
#------------------------------------------------------------------------------
def test_parse_flag_values() -> None:
    problem = ["1", "True", "yes", "Detected", "Not OK"]
    no_problem = ["0", "false", "No", "OK", "", None]

    flags = data.parse_flag(pd.Series(problem + no_problem, name="ihb"))

    assert flags.tolist() == [1] * len(problem) + [0] * len(no_problem)


def test_parse_flag_rejects_unknown_value() -> None:
    with pytest.raises(ValueError, match="unknown ihb values"):
        data.parse_flag(pd.Series(["yes", "maybe"], name="ihb"))


#------------------------------------------------------------------------------
# implausible
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("systolic", "diastolic", "pulse", "expected"),
    [
        (120, 80, 70, False),
        (120, 80, None, False),  # Missing pulse is fine
        (60, 30, 30, False),  # Lower limits are allowed
        (300, 200, 250, False),  # Upper limits are allowed
        (59, 40, 70, True),
        (301, 80, 70, True),
        (120, 29, 70, True),
        (120, 80, 29, True),
        (120, 80, 251, True),
        (80, 80, 70, True),  # SYS must be above DIA
        (80, 90, 70, True),
    ],
)
def test_implausible(
    systolic: int, diastolic: int, pulse: int | None, expected: bool
) -> None:
    rows = master_rows([{"sys": systolic, "dia": diastolic, "pulse": pulse}])
    assert data.implausible(rows).tolist() == [expected]


@pytest.mark.parametrize(
    ("systolic", "diastolic", "pulse", "expected"),
    [
        (13, 84, 83, "SYS < 60 (60–300)"),  # No redundant SYS <= DIA
        (301, 80, 70, "SYS > 300 (60–300)"),
        (120, 29, 70, "DIA < 30 (30–200)"),
        (120, 201, 70, "DIA > 200 (30–200)"),
        (120, 80, 29, "pulse < 30 (30–250)"),
        (120, 80, 251, "pulse > 250 (30–250)"),
        (80, 80, 70, "SYS ≤ DIA"),
        (80, 90, 70, "SYS ≤ DIA"),
        (50, 80, 20, "SYS < 60 (60–300), pulse < 30 (30–250)"),
    ],
)
def test_implausible_reason(
    systolic: int, diastolic: int, pulse: int | None, expected: str
) -> None:
    row = master_rows([{"sys": systolic, "dia": diastolic, "pulse": pulse}]).iloc[0]
    assert data.implausible_reason(row) == expected


#------------------------------------------------------------------------------
# normalize
#------------------------------------------------------------------------------
def test_normalize_omron_export() -> None:
    readings, bad = data.normalize(omron_export(), None)

    assert bad.empty
    assert readings.dtypes.astype(str).to_dict() == data.DTYPES
    assert readings["date"].tolist() == ["2026-12-05", "2026-12-05", "2026-12-06"]
    assert readings["time"].tolist() == ["07:05", "19:30", "08:00"]
    assert readings["pulse"].isna().tolist() == [False, False, True]
    assert readings["device"].tolist() == ["OMRON Complete"] * 3  # Alias applied
    assert readings["source"].tolist() == ["omron"] * 3
    assert readings["ihb"].tolist() == [0, 1, 0]
    assert readings["cuff_error"].tolist() == [0, 1, 0]
    assert readings["movement"].isna().all()  # No column: unknown, not 0


def test_normalize_source_priority() -> None:
    # The file's own source wins, then --source, then the device decides
    raw = pd.DataFrame({
        "date": ["2026-12-05"] * 4,
        "sys": ["120", "121", "122", "123"],
        "dia": ["80"] * 4,
        "device": ["OMRON M7", "OMRON M7", "Withings", ""],
        "source": ["clinic", "", "", ""],
    })

    by_device, _ = data.normalize(raw, None)
    by_option, _ = data.normalize(raw, "manual")

    assert by_device["source"].tolist() == ["clinic", "omron", "legacy", "legacy"]
    assert by_option["source"].tolist() == ["clinic", "manual", "manual", "manual"]


def test_normalize_drops_incomplete_and_splits_implausible() -> None:
    raw = pd.DataFrame({
        "date": ["2026-12-05", "2026-12-05", "nonsense", "2026-12-06"],
        "sys": ["120", "", "125", "13"],
        "dia": ["80", "81", "82", "83"],
    })

    readings, bad = data.normalize(raw, None)

    assert readings["sys"].tolist() == [120]
    assert bad["sys"].tolist() == [13]


def test_normalize_rejects_missing_columns() -> None:
    raw = pd.DataFrame({"date": ["2026-12-05"], "sys": ["120"]})

    with pytest.raises(ValueError, match="missing columns"):
        data.normalize(raw, None)


@pytest.mark.parametrize(
    ("header", "cell", "message"),
    [
        ("Diastolic (mmHg)", "80", "duplicate columns"),  # A second DIA column
        ("Time", "7:05 PM", "12-hour"),
        ("IHB", "maybe", "unknown ihb values"),
    ],
)
def test_normalize_rejects_bad_files(header: str, cell: str, message: str) -> None:
    raw = pd.DataFrame({"date": ["2026-12-05"], "sys": ["120"], "dia": ["80"]})
    raw[header] = cell

    with pytest.raises(ValueError, match=message):
        data.normalize(raw, None)


#------------------------------------------------------------------------------
# load_export
#------------------------------------------------------------------------------
def test_load_export_csv_with_bom(tmp_path: Path) -> None:
    path = tmp_path / "export.csv"
    omron_export().to_csv(path, index=False, encoding="utf-8-sig")

    readings, _ = data.load_export(path, None)

    assert readings["date"].tolist() == ["2026-12-05", "2026-12-05", "2026-12-06"]


def test_load_export_xlsx_reads_bp_readings_sheet(tmp_path: Path) -> None:
    path = tmp_path / "export.xlsx"
    with pd.ExcelWriter(path) as book:
        pd.DataFrame({"Note": ["not readings"]}).to_excel(book, sheet_name="Info")
        pd.DataFrame({
            "Date": [datetime(2026, 12, 5)],  # Real date cell, not text
            "Time": ["7:05"],
            "SYS": [135],
            "DIA": [83],
        }).to_excel(book, sheet_name="BP Readings", index=False)

    readings, _ = data.load_export(path, None)

    assert readings[["date", "time"]].iloc[0].tolist() == ["2026-12-05", "07:05"]
    assert readings["sys"].tolist() == [135]


#------------------------------------------------------------------------------
# merge
#------------------------------------------------------------------------------
A = {"date": "2026-12-05", "time": "07:05", "sys": 135, "dia": 83}
B = {"date": "2026-12-05", "time": "19:30", "sys": 128, "dia": 79}
C = {"date": "2026-12-06", "time": "08:00", "sys": 141, "dia": 88}


def test_merge_counts_overlap_once() -> None:
    merged, added = data.merge(master_rows([A, B]), master_rows([B, C]))

    assert added == 1
    assert merged["time"].tolist() == ["08:00", "19:30", "07:05"]


@pytest.mark.parametrize(
    ("old_pulse", "new_pulse", "expected"),
    [
        (None, 80, 80),  # Export beats a legacy row
        (80, None, 80),  # A legacy re-import doesn't drop the pulse
    ],
)
def test_merge_keeps_copy_with_pulse(
    old_pulse: int | None, new_pulse: int | None, expected: int
) -> None:
    master = master_rows([A | {"pulse": old_pulse}])
    new = master_rows([A | {"pulse": new_pulse}])

    merged, added = data.merge(master, new)

    assert added == 0
    assert merged["pulse"].tolist() == [expected]


def test_merge_newest_copy_wins() -> None:
    master = master_rows([A | {"pulse": 80, "device": "Complete", "cuff_error": 0}])
    new = master_rows([A | {"pulse": 80, "device": "OMRON Complete", "cuff_error": 1}])

    merged, _ = data.merge(master, new)

    assert merged["device"].tolist() == ["OMRON Complete"]
    assert merged["cuff_error"].tolist() == [1]


def test_merge_readings_without_time() -> None:
    # No time never matches a timed copy; untimed copies match each other
    untimed = A | {"time": None}
    merged, added = data.merge(master_rows([A, untimed]), master_rows([untimed]))

    assert added == 0
    assert merged["time"].isna().tolist() == [False, True]  # Untimed ends its day


#------------------------------------------------------------------------------
# drop_manual_duplicates
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("manual", "dropped"),
    [
        ({"time": "07:30"}, True),  # Typed a few minutes later
        ({"time": None}, True),  # Typed with a date only
        ({"time": "07:30", "pulse": 72}, True),  # Same pulse
        ({"time": "09:00"}, False),  # Too far apart
        ({"time": "07:30", "pulse": 90}, False),  # Other pulse
        ({"time": "07:30", "dia": 84}, False),  # Other value
    ],
    ids=["near", "untimed", "pulse", "far", "other-pulse", "other-value"],
)
def test_drop_manual_duplicates(manual: dict[str, object], dropped: bool) -> None:
    omron = A | {"pulse": 72, "source": "omron"}
    master = master_rows([omron, A | {"source": "manual"} | manual])

    kept, removed = data.drop_manual_duplicates(master)

    assert len(removed) == dropped
    assert kept["source"].tolist() == ["omron"] + ["manual"] * (not dropped)


def test_drop_manual_duplicates_keeps_other_sources() -> None:
    # Exact copies from two imports are merge()'s job, not this one's
    master = master_rows([A | {"source": "omron"}, B | {"source": "legacy"}])

    kept, removed = data.drop_manual_duplicates(master)

    assert removed.empty
    assert len(kept) == 2


#------------------------------------------------------------------------------
# backup_master
#------------------------------------------------------------------------------
def test_backup_master_once_a_day(tmp_path: Path) -> None:
    master = tmp_path / "bp.csv"
    backups = tmp_path / "backups"
    today = backups / f"bp.bak-{date.today().isoformat()}.csv"

    data.backup_master(master, backups)  # No bp.csv yet: nothing to copy
    assert not backups.exists()

    master.write_text("first")
    data.backup_master(master, backups)
    master.write_text("second")
    data.backup_master(master, backups)

    assert today.read_text() == "first"  # The state before the day's changes


def test_backup_master_prunes_old_copies(tmp_path: Path) -> None:
    master = tmp_path / "bp.csv"
    master.write_text("readings")
    backups = tmp_path / "backups"
    backups.mkdir()

    for day in range(1, data.BACKUP_KEEP + 3):
        (backups / f"bp.bak-2020-01-{day:02d}.csv").touch()

    data.backup_master(master, backups)

    kept = sorted(p.name for p in backups.iterdir())
    assert len(kept) == data.BACKUP_KEEP
    assert kept[-1] == f"bp.bak-{date.today().isoformat()}.csv"


#------------------------------------------------------------------------------
# archive_label
#------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("2026-06-09_to_2026-12-05_omron.csv", "omron"),
        ("2026-06-09_to_2026-12-05_omron_2.xlsx", "omron"),
        ("2026-06-09_to_2026-12-05_wrist-x.csv", "wrist-x"),
        ("2026-06-09_to_2026-12-05_mixed.csv", None),
        ("manual.csv", None),
        ("export.csv", None),
    ],
)
def test_archive_label(name: str, expected: str | None) -> None:
    assert data.archive_label(Path(name)) == expected


#------------------------------------------------------------------------------
# read_master and write_master
#------------------------------------------------------------------------------
def test_read_master_without_file(tmp_path: Path) -> None:
    master = data.read_master(tmp_path / "bp.csv")

    assert master.empty
    assert master.dtypes.astype(str).to_dict() == data.DTYPES


def test_master_round_trip(tmp_path: Path) -> None:
    # Empty cells must come back as missing, not as 0 or "nan"
    path = tmp_path / "data" / "bp.csv"

    legacy = {"date": "2021-02-28", "sys": 130, "dia": 86, "source": "legacy"}
    omron = A | {"pulse": 80, "source": "omron", "ihb": 0, "cuff_error": 1}
    master = master_rows([legacy, omron])

    data.write_master(master, path)

    pd.testing.assert_frame_equal(data.read_master(path), master)
