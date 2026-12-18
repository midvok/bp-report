# Data Format

This document specifies the files **bp** reads and writes: the **import table** with new readings, the **master table** `bp.csv` with all readings, and the **events table** `events.csv` with medication changes and similar events.

> [!note]
> The events table and the measurement quality rules in reports are **_not implemented yet_**.

## Overview

| Table  | Location in `BP_HOME`        | Written by         | Purpose                                     |
| :----- | :--------------------------- | :----------------- | :------------------------------------------ |
| Import | `data/inbox/*.csv`, `*.xlsx` | Device app or user | New readings to merge into the master table |
| Master | `data/bp.csv`                | `bp import`        | All readings, one row each                  |
| Manual | `data/imported/manual.csv`   | `bp add`           | Readings added by hand, kept for rebuilds   |
| Events | `data/events.csv`            | User, by hand      | Medication changes, doctor visits and notes |

All locations are relative to the **data folder**, not to the repository. Its path is set as `BP_HOME`, taken from the environment variable, `.env` in the repository root, or `.env` in the user config folder, in that order (see [Code and data folders](../README.md#code-and-data-folders)).

> [!important]
> The tables hold health data, so they live **_outside the repository on purpose_**. The data folder can be synced to cloud storage, and the code can be shared without exposing any readings.

## Import table

An import table is a **CSV** or **XLSX** file with one reading per row. Exports from the **OMRON connect** app match it as they are. Exports from other devices must match it, or be converted first (see [Converting other devices](#converting-other-devices)).

> [!tip]
> A master table is also a valid import table. The simplest way to convert another device's export is to give its columns the master table's names. Empty flag cells are read as "no problem", so drop flag columns that are empty in every row to keep the flags unknown.

### File format

- **CSV**: UTF-8 (a byte order mark is allowed), comma-separated, with a header row.
- **XLSX**: read from the sheet `BP Readings`, or from the first sheet if there is no such sheet.
- **Inbox**: `bp import` picks up only `.csv` and `.xlsx` files; the file name doesn't matter.

### Column headers

Headers are matched loosely, so the same columns work however a device app spells them:

- **Case-insensitive**: `SYS`, `Sys` and `sys` are the same column.
- **Units ignored**: everything from the first ` (` on is dropped, so `Systolic (mmHg)` matches `systolic`.
- **Spaces and underscores**: equivalent, so `Body Movement` matches `body_movement`. Leading and trailing spaces are ignored.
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
| `device`     | `device`                                                     | No       | Device name                |
| `ihb`        | `ihb`, `irregular heartbeat`, `irregular heartbeat detected` | No       | Flag                       |
| `movement`   | `movement`, `body movement`                                  | No       | Flag                       |
| `cuff_error` | `cuff_error`, `cuff wrap guide`                              | No       | Flag                       |
| `source`     | `source`                                                     | No       | Text, wins over `--source` |

The other columns of Omron exports (`Symptoms`, `Consumed`, `TruRead`, `Positioning Indicator`, `Measurement Mode`, `Possible AFib`, `Notes`) are ignored. They are always empty in exports from the **OMRON Complete**.

### Values

- **Empty**: an empty cell, spaces only or `-` count as empty.
- **Dates**: `2026-12-05` is recommended. Also accepted: `05 Dec 2026`, `5.12.2026`, Excel date cells and timestamps (only the date part is used). Numeric dates are read **_day first_**, so `03/04/2026` is 3 April.
- **Times**: `HH:MM` or `H:MM` in 24-hour format; seconds are cut. Without a `time` column, no reading has a time. **_12-hour times such as `7:05 PM` are not supported_** and must be converted first.
- **Numbers**: whole numbers; a value that is not a number counts as empty.
- **Flags**: `1`, `true`, `yes`, `detected` and `not ok` mean a problem was detected. `0`, `false`, `no`, `ok` and empty mean none. Case doesn't matter.
- **Missing flag column**: the flag is **unknown** and stays empty in the master table, which is different from "no problem".

### Skipped rows and files

- **Incomplete rows**: rows without a date, SYS or DIA are dropped.
- **Implausible rows**: SYS outside 60–300, DIA outside 30–200, pulse outside 30–250, or SYS not above DIA. These are almost always typos, so the row is **_skipped with a warning_** that names it.
- **Unknown files**: a file without the required columns, with two headers for the same column, with 12-hour times or with an unknown flag value is **_skipped with a warning_** and stays in the inbox.

## Master table

`data/bp.csv` holds every reading once, newest first. Within a day, readings without a time come last. **bp** writes it atomically, so a crash never leaves a half-written file. Edit it by hand only to fix mistakes, and keep the column order and formats.

### File format

- **CSV**: UTF-8 without a byte order mark, comma-separated, header row, columns in the order below.
- **Empty cell**: missing or unknown value.
- **Flags**: stored as `1` or `0`, so they can be summed in **pandas** or **SQL**.

### Columns

| Column       | Type    | Description                                                                                                                                                                                                                                      |
| :----------- | :------ | :----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `date`       | Text    | Date of the reading (`YYYY-MM-DD`).                                                                                                                                                                                                              |
| `time`       | Text    | Time of the reading (`HH:MM`, empty if unknown).                                                                                                                                                                                                 |
| `sys`        | Integer | Systolic pressure (mmHg).                                                                                                                                                                                                                        |
| `dia`        | Integer | Diastolic pressure (mmHg).                                                                                                                                                                                                                       |
| `pulse`      | Integer | Pulse (bpm, may be empty).                                                                                                                                                                                                                       |
| `source`     | Text    | How the reading got into bp, not what measured it (see `device`): the import's `source` column, the `--source` name, the label in the name of an archived file, `omron` for OMRON devices, `legacy` for other imports, or `manual` for `bp add`. |
| `device`     | Text    | Device name (empty if unknown).                                                                                                                                                                                                                  |
| `ihb`        | Flag    | Irregular heartbeat detected.                                                                                                                                                                                                                    |
| `movement`   | Flag    | Body movement during the measurement.                                                                                                                                                                                                            |
| `cuff_error` | Flag    | Cuff not wrapped correctly.                                                                                                                                                                                                                      |

```csv
date,time,sys,dia,pulse,source,device,ihb,movement,cuff_error
2021-02-28,,130,86,,legacy,,,,
2026-09-08,10:41,135,83,80,omron,OMRON Complete,0,0,1
```

### Device names

Device names are stored as the import gives them, except for known aliases. The **OMRON connect** app renamed the same device in March 2024:

| Import value | Stored as        |
| :----------- | :--------------- |
| `Complete`   | `OMRON Complete` |

### Merging

- **Key**: a reading is identified by **date, time, SYS and DIA**, so overlapping imports are counted once. A reading without a time never matches a copy that has one, and identical readings on the same day without a time count as one.
- **Pulse wins**: when a reading appears twice, the copy with a pulse value is kept (Omron exports beat legacy rows).
- **Newest wins**: if both copies have a pulse, the newly imported copy is kept, so re-importing an export updates the device and flags of existing rows.
- **Imported wins**: a manual reading on the same day with the same SYS and DIA, within 60 minutes or with either time unknown, is replaced by the imported copy. If both have a pulse, it must match too. This catches a reading typed from the device screen before its export arrived, whatever the import order.

## Manual journal

`bp add` writes each reading to `bp.csv` and to `data/imported/manual.csv`, a table in the master format. Its `source` column is `manual`, so it is a valid import table: rebuilding `bp.csv` from `data/imported/` restores the manual readings.

- **Never pruned**: readings replaced by an imported copy stay in the journal; the merge drops them again on every rebuild.
- **Hand fixes**: fix a mistyped reading in `manual.csv` as well as in `bp.csv`, or a rebuild brings it back.

## Events table

`data/events.csv` is an optional table you edit by hand. It records events that may explain changes in blood pressure, such as a new medication or dose. Reports mark each event on the charts.

| Column | Type | Description                                            |
| :----- | :--- | :----------------------------------------------------- |
| `date` | Text | Date of the event (`YYYY-MM-DD`).                      |
| `type` | Text | Kind of event, e.g. `medication`, `doctor` or `other`. |
| `note` | Text | Free text; wrap it in double quotes if it has a comma. |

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

## Converting other devices

To import readings from another device:

1. Rename the columns to the master table names or to other accepted headers.
2. Convert dates to `YYYY-MM-DD` and times to 24-hour `HH:MM`.
3. Save the file as UTF-8 CSV in `data/inbox/`.
4. Import it with its own source label, e.g. `bp import --source wrist`.

```csv
date,time,sys,dia,pulse,device
2026-12-05,07:30,132,84,72,Wrist Monitor X
```
