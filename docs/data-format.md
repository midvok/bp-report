# Data Format

This document specifies the tables **bp** reads and writes: the **import table** for new readings, the **master table** `bp.csv`, the **manual journal** `manual.csv`, the **stats export tables**, and the planned **events table** `events.csv`.

## Overview

| Table        | Location in `BP_HOME`                      | Written by            | Purpose                                      |
| :----------- | :----------------------------------------- | :-------------------- | :------------------------------------------- |
| Import       | `data/inbox/*.csv`, `*.xlsx` (or any path) | Device app or user    | New readings to merge into the master table  |
| Master       | `data/bp.csv`                              | `bp import`, `bp add` | All readings, one row each                   |
| Manual       | `data/imported/manual.csv`                 | `bp add`              | Readings added by hand, kept for rebuilds    |
| Stats export | `reports/BP_stats_*.csv`, `*.xlsx`         | `bp stats`            | Daily or period averages for spreadsheets    |
| Events       | `data/events.csv` _(planned)_              | User, by hand         | Medication changes, doctor visits, and notes |

All locations are relative to the **data folder**, not to the repository. Its path is set by `BP_HOME` from the environment variable, `.env` in the repository root, or `.env` in the user config folder, in that order (see [Data folder](../README.md#data-folder) for the full folder layout and `profile.toml`).

> [!important]
> The tables hold health data, so they live **_outside the repository on purpose_**. The data folder can be synced to cloud storage, and the code can be shared without exposing any readings.

## Import table

An import table is a **CSV** or **XLSX** file with one reading per row. Exports from the **OMRON connect** app match it as they are; exports from other devices must match it or be converted first (see [Converting other devices](#converting-other-devices)).

> [!tip]
> A master table is also a valid import table, so the simplest way to convert another device's export is to use the master column names. Because empty flag cells in an existing flag column are read as "no problem" (`0`), drop any flag column that is empty in every row if you want its flags to stay unknown.

### File format

- **CSV**: UTF-8 (a byte order mark is allowed), comma-separated, with a header row.
- **XLSX**: read from the sheet `BP Readings`, or from the first sheet if no such sheet exists.
- **Inbox**: without file arguments, `bp import` picks up every `.csv` and `.xlsx` file in `data/inbox/` regardless of filename and ignores other extensions.

### Column headers

Headers are matched loosely so the same columns work however a device app spells them:

- **Case-insensitive**: `SYS`, `Sys`, and `sys` are the same column.
- **Units ignored**: everything from the first ` (` onward is dropped, so `Systolic (mmHg)` matches `systolic`.
- **Spaces and underscores**: treated as equivalent and collapsed, with leading and trailing spaces ignored, so `Body Movement` matches `body_movement`.
- **Order**: columns may come in any order.
- **Unknown columns**: ignored.
- **Duplicates**: if two headers map to the same column, the file is **_skipped with a warning_**.

### Columns

| Column       | Accepted headers                                             | Required | Values                     |
| :----------- | :----------------------------------------------------------- | :------- | :------------------------- |
| `date`       | `date`                                                       | Yes      | Date (see below)           |
| `time`       | `time`                                                       | No       | 24-hour time               |
| `sys`        | `sys`, `systolic`                                            | Yes      | Whole number, mmHg         |
| `dia`        | `dia`, `diastolic`                                           | Yes      | Whole number, mmHg         |
| `pulse`      | `pulse`                                                      | No       | Whole number, bpm          |
| `source`     | `source`                                                     | No       | Text, wins over `--source` |
| `device`     | `device`                                                     | No       | Device name                |
| `ihb`        | `ihb`, `irregular heartbeat`, `irregular heartbeat detected` | No       | Flag                       |
| `movement`   | `movement`, `body movement`                                  | No       | Flag                       |
| `cuff_error` | `cuff_error`, `cuff wrap guide`                              | No       | Flag                       |

Extra columns from OMRON exports (`Symptoms`, `Consumed`, `TruRead`, `Positioning Indicator`, `Measurement Mode`, `Possible AFib`, `Notes`) are ignored. They are always empty in exports from the **OMRON Complete**.

### Values

- **Empty**: an empty cell, spaces only, or `-` counts as empty.
- **Dates**: `YYYY-MM-DD` (e.g. `2026-12-05`) is recommended. Also accepted: text dates (`05 Dec 2026`, `Dec 5, 2026`), numeric dates (`5.12.2026`, `03/04/2026`), Excel date cells, and timestamps (only the date part is kept; time always comes from the `time` column). ISO dates are parsed first (broken ISO dates such as `2026-13-01` are treated as empty); non-ISO numeric dates are read **_day first_**, so `03/04/2026` is 3 April.
- **Times**: 24-hour `HH:MM`, `H:MM`, `HH:MM:SS`, or Excel time cells; single-digit hours are zero-padded (`7:05` becomes `07:05`) and seconds are cut without rounding. Without a `time` column, readings have no time; unreadable non-AM/PM values become empty. **_12-hour times such as `7:05 PM` are not supported_** and must be converted first.
- **Numbers**: whole numbers (decimals, such as Excel floats, are rounded to the nearest integer); non-numeric values count as empty.
- **Flags**: `1`, `true`, `yes`, `detected`, and `not ok` mean a problem was detected (`1`). `0`, `false`, `no`, `ok`, and empty mean none (`0`). Case doesn't matter.
- **Missing flag column**: the flag is **unknown** and stays empty in the master table, which is different from "no problem" (`0`).

### Skipped rows and files

- **Incomplete rows**: rows with an empty or unreadable `date`, `sys`, or `dia` are dropped silently.
- **Implausible rows**: SYS outside 60–300, DIA outside 30–200, pulse outside 30–250, or SYS not above DIA. These are almost always typos, so the row is **_skipped with a warning_** listing it with the reason.
- **Invalid files**: a file missing required columns, with duplicate headers mapping to the same column, with 12-hour times, or with an unknown flag value is **_skipped with a warning_** and stays where it is (not archived).

### Archiving

After `bp import` saves `bp.csv`, each newly imported file is moved to `data/imported/` and renamed to `<first>_to_<last>_<source>.<ext>`:

- `<first>` and `<last>` are the earliest and latest reading dates in the file (`YYYY-MM-DD`).
- `<source>` is the file's single source label (lowercased, non-alphanumeric runs replaced with `-`), or `mixed` if the file holds rows from more than one source.
- If a file with the same name already exists, `_2`, `_3`, and so on is added before the extension.
- Files already inside `data/imported/` are **_not moved or renamed_** when re-imported, so rebuilding `bp.csv` preserves the archive.

## Converting other devices

To import readings from another device:

1. Rename the columns to the master table names or other accepted headers.
2. Convert dates to `YYYY-MM-DD` and times to 24-hour `HH:MM`.
3. Drop any flag columns the device does not provide so their flags stay unknown.
4. Save the file as UTF-8 CSV in `data/inbox/` (or pass its path directly).
5. Import it with its own source label, e.g. `bp import --source wrist`.

```csv
date,time,sys,dia,pulse,device
2026-12-05,07:30,132,84,72,Wrist Monitor X
```

## Master table

`data/bp.csv` holds every reading once, **newest first**; within a day, readings without a time come last. **bp** writes it atomically via a temporary file rename so a crash never leaves a half-written file. Edit it by hand only to fix mistakes, and keep the column order and formats.

### File format

- **CSV**: UTF-8 without a byte order mark, comma-separated, header row, columns in the order below.
- **Empty cell**: missing or unknown value.
- **Flags**: stored as `1`, `0`, or empty (unknown), so they can be summed in **pandas** or **SQL**.

### Columns

| Column       | Type    | Description                                                           |
| :----------- | :------ | :-------------------------------------------------------------------- |
| `date`       | Text    | Date of the reading (`YYYY-MM-DD`).                                   |
| `time`       | Text    | Time of the reading (`HH:MM`, empty if unknown).                      |
| `sys`        | Integer | Systolic pressure (mmHg).                                             |
| `dia`        | Integer | Diastolic pressure (mmHg).                                            |
| `pulse`      | Integer | Pulse (bpm, empty if unknown).                                        |
| `source`     | Text    | How the reading entered **bp** (see [Source labels](#source-labels)). |
| `device`     | Text    | Device name (empty if unknown).                                       |
| `ihb`        | Flag    | Irregular heartbeat detected.                                         |
| `movement`   | Flag    | Body movement during the measurement.                                 |
| `cuff_error` | Flag    | Cuff not wrapped correctly.                                           |

```csv
date,time,sys,dia,pulse,source,device,ihb,movement,cuff_error
2026-09-08,10:41,135,83,80,omron,OMRON Complete,0,0,1
2021-02-28,,130,86,,legacy,,,,
```

### Source labels

`source` records how a reading got into **bp**, not which device measured it (that goes in `device`). For `bp add`, it is always `manual`. For `bp import`, the first non-empty rule wins:

1. The row's own `source` cell in the import file.
2. The `--source NAME` option passed to `bp import`.
3. The `<source>` label in the filename when re-importing a file already inside `data/imported/` (unless the label is `mixed`).
4. `omron` if `device` contains `"omron"` (case-insensitive, after alias expansion), otherwise `legacy`.

### Device names

Device names are stored as the import gives them, except for known aliases. The **OMRON connect** app renamed the same device in March 2024; aliasing runs before the default `source` is chosen, so `Complete` is also tagged `omron`:

| Import value | Stored as        |
| :----------- | :--------------- |
| `Complete`   | `OMRON Complete` |

### Merging

- **Key**: a reading is identified by **date, time, SYS, and DIA**, so overlapping imports are counted once. A reading without a time never matches a copy that has one, and identical readings on the same day without a time count as one.
- **Pulse wins**: when a reading appears twice and only one copy has a pulse value, that copy is kept (so device exports beat legacy rows without pulse).
- **Newest wins**: when pulse does not break the tie (both copies have a pulse, or neither does), the newly imported copy is kept, so re-importing an export updates the device and flags of existing rows.
- **Imported wins over manual**: a `manual` reading on the same day with the same SYS and DIA, within 60 minutes (inclusive) or with either time unknown, is replaced by the imported copy. If both have a pulse, it must match too. This catches a reading typed from the device screen before its export arrived, whatever the import order.

### Daily backups

Before `bp import` or `bp add` modifies an existing `data/bp.csv`, **bp** copies the file as-is to `data/backups/bp.bak-<YYYY-MM-DD>.csv` once per day (the state before that day's first change). The 30 newest daily copies are kept and older ones are removed.

## Manual journal

`bp add` writes each reading to `data/bp.csv` and to `data/imported/manual.csv`, a CSV file in the master format with `source` set to `manual`. Because `manual.csv` is a valid import table, rebuilding `bp.csv` from `data/imported/` restores manual readings.

- **Never pruned**: readings later replaced by an imported copy stay in `manual.csv`; the merge drops them again on every rebuild.
- **Hand fixes**: fix a mistyped reading in `manual.csv` as well as in `bp.csv`, or a rebuild brings the old value back.
- **Flags on rebuild**: `bp add` leaves flag columns empty (unknown), while importing `manual.csv` during a rebuild reads those empty flag cells as `0` because the flag headers are present.

## Stats export tables

`bp stats` with `--csv` or `--xlsx` writes the selected view table (without the range summary, changes, or colors) to `reports/BP_stats_<view>_<first>_to_<last>.<ext>`, where `<view>` is `daily`, `monthly`, `quarterly`, or `yearly`, and `<first>`/`<last>` are the first and last measured days in the range (`YYYY-MM-DD`).

### File format

- **CSV**: UTF-8 without a byte order mark, comma-separated, plain numbers (`sys_high` and `dia_high` stay 0–1 fractions).
- **XLSX**: one sheet named after the view (`Daily`, `Monthly`, `Quarterly`, or `Yearly`) with a frozen header row, widened columns, real Excel date cells (`YYYY-MM-DD`), and `0%` percent formatting on `sys_high` and `dia_high`.

### Daily view columns

Rows run oldest day first (`bp stats -D` or any period without a view option):

| Column  | Type    | Description                          |
| :------ | :------ | :----------------------------------- |
| `date`  | Date    | Day (`YYYY-MM-DD`).                  |
| `count` | Integer | Number of readings that day.         |
| `sys`   | Number  | Daily average SYS (mmHg, 1 decimal). |
| `dia`   | Number  | Daily average DIA (mmHg, 1 decimal). |

### Period view columns

Used for `-M`, `-Q`, and `-Y`. Calendar periods without readings are omitted. See [Blood pressure statistics](statistics.md) for the exact formulas:

| Column     | Type    | Description                                                                    |
| :--------- | :------ | :----------------------------------------------------------------------------- |
| `period`   | Text    | Calendar period (`YYYY-MM`, `YYYY-Q1`–`YYYY-Q4`, or `YYYY`).                   |
| `start`    | Date    | First calendar day of the period (`YYYY-MM-DD`).                               |
| `end`      | Date    | Last calendar day of the period (`YYYY-MM-DD`).                                |
| `days`     | Integer | Number of measured days in the period.                                         |
| `sys`      | Number  | Average of daily SYS averages (mmHg, 1 decimal).                               |
| `dia`      | Number  | Average of daily DIA averages (mmHg, 1 decimal).                               |
| `sys_q1`   | Number  | 25th percentile of daily SYS averages (mmHg, 1 decimal).                       |
| `sys_q3`   | Number  | 75th percentile of daily SYS averages (mmHg, 1 decimal).                       |
| `dia_q1`   | Number  | 25th percentile of daily DIA averages (mmHg, 1 decimal).                       |
| `dia_q3`   | Number  | 75th percentile of daily DIA averages (mmHg, 1 decimal).                       |
| `sys_high` | Number  | Share of measured days with average SYS ≥ 135 mmHg (0–1 fraction, 3 decimals). |
| `dia_high` | Number  | Share of measured days with average DIA ≥ 85 mmHg (0–1 fraction, 3 decimals).  |

## Events table

> [!note]
> The events table and the measurement quality rules below are **_not implemented yet_**.

`data/events.csv` is an optional table you edit by hand. It records events that may explain changes in blood pressure, such as a new medication or dose. Reports mark each event on the charts.

| Column | Type | Description                                             |
| :----- | :--- | :------------------------------------------------------ |
| `date` | Text | Date of the event (`YYYY-MM-DD`).                       |
| `type` | Text | Kind of event, e.g. `medication`, `doctor`, or `other`. |
| `note` | Text | Free text; wrap it in double quotes if it has a comma.  |

```csv
date,type,note
2026-03-15,medication,"Started medication A, 5 mg in the morning"
2026-06-02,doctor,Annual check-up
```

## Measurement quality in reports

The master table keeps every reading. Reports decide which ones count:

- **Measurement errors**: readings with `movement` or `cuff_error` set are **_excluded from averages_**. Reports show how many were excluded.
- **Irregular heartbeat**: readings with `ihb` set are **_kept_**. The flag is about heart rhythm, not a measurement error. Reports show how many readings have it.
- **Unknown flags**: empty flags, e.g. in legacy readings, count as no problem.
- **No outlier removal**: high or low readings are never dropped statistically; only the plausibility check at import removes typos.
