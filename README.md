# BP Report - Omron Blood Pressure Reports

**bp** is a small command-line tool that imports blood pressure exports from the **OMRON connect** app into one master table and generates printable PDF reports from it. It replaces the old manual **Excel** workflow.

## Code and data folders

The code and the health data live in **_separate folders_**:

- **Repository** (this folder): the Python code, managed with **uv** and **Git**.
- **Data folder** (`BP_HOME`): readings, exports and reports. It can be synced to cloud storage such as **Nextcloud** or **OneDrive**.

> [!important]
> Health data **_never goes into the repository_**. `.gitignore` blocks all `*.csv`, `*.xlsx` and `*.pdf` files as a safety net.

### Repository

```
bp-report/
├── src/bp_report/
│   ├── cli.py        # Command-line entry point (`bp`)
│   ├── data.py       # Load, normalize and merge exports into bp.csv
│   ├── stats.py      # Daily, monthly and yearly averages
│   ├── report.py     # PDF report for a date range
│   └── trend.py      # One-page long-term trend report
├── .env.example      # Template for the data folder path
├── .env              # Your data folder path (not committed)
└── pyproject.toml
```

### Data folder

Set the data folder path as `BP_HOME` in `.env` in the repository root (copy `.env.example`). A `BP_HOME` environment variable overrides `.env`. All paths below are relative to `BP_HOME`.

```
BP-Reports/
├── data/
│   ├── inbox/        # Drop new Omron exports here
│   ├── imported/     # Imported exports, renamed to <first date>_<last date>
│   └── bp.csv        # Master table with all readings
├── reports/          # Generated PDF reports
├── excel/            # Old Excel workflow (legacy workbook, old exports)
└── profile.toml      # Patient details for the PDF header
```

`profile.toml` is optional. Its values are printed in the report header:

```toml
# Shown in the PDF report header
name = "Jan Novák"
birth_date = "1.1.1980"
device = "Omron Complete"
```

## Importing Omron exports

Request a report in the **OMRON connect** app. It arrives as a file named `Your Requested OMRON Report from <start> to <end>`, in `.xlsx` or `.csv` format; either works. Exports may overlap: readings already in `bp.csv` are not added again.

```bash
# 1. Move the export into the inbox
mv ~/Downloads/"Your Requested OMRON Report"*.xlsx "$BP_HOME/data/inbox/"

# 2. Merge it into bp.csv and archive it
bp import
```

### Pre-processing

Each export is first normalized into the master table format:

- **Sheet**: `.xlsx` exports are read from the `BP Readings` sheet, `.csv` exports as they are.
- **Columns**: matched by header name without the unit (e.g. `Systolic (mmHg)` → `sys`). Extra columns such as `Symptoms`, `Device` or `Notes` are ignored.
- **Dates**: text dates (`05 Dec 2026`), Excel dates and timestamps are all converted to `YYYY-MM-DD`.
- **Times**: cut to `HH:MM`, so the CSV and XLSX copies of the same export match exactly.
- **Incomplete rows**: rows without a date, SYS or DIA are dropped. A missing time or pulse is kept.
- **Unknown files**: a file without the required columns is **_skipped with a warning_** and stays in the inbox.

### Merging

The normalized readings are then merged into `bp.csv`:

- **Duplicates**: a reading is identified by **date, time, SYS and DIA**, so overlapping exports are counted only once.
- **Pulse wins**: when a reading appears twice, the copy with a pulse value is kept (Omron exports beat legacy rows).
- **All or nothing**: all files are loaded and merged in memory before anything is written. `bp.csv` is replaced atomically, so a crash **_never leaves a half-written file_** or a half-empty inbox.
- **Archiving**: after a successful import, inbox files are moved to `data/imported/` and renamed after their first and last reading date (e.g. `2026-06-09_2026-12-05.xlsx`).

> [!tip]
> **bp** does not back up `bp.csv`. Copy it before larger imports (e.g. `bp_backup_2026-12-07.csv`).

### Master table

`data/bp.csv` holds one row per reading, sorted by date and time:

| Column   | Description                                      |
| :------- | :----------------------------------------------- |
| `date`   | Date of the reading (`YYYY-MM-DD`).              |
| `time`   | Time of the reading (`HH:MM`, empty if unknown). |
| `sys`    | Systolic pressure (mmHg).                        |
| `dia`    | Diastolic pressure (mmHg).                       |
| `pulse`  | Pulse (bpm, may be empty).                       |
| `source` | Origin of the reading: `omron` or `legacy`.      |

## Usage

```bash
bp COMMAND [ARGS] [OPTIONS]
```

**Commands**:

- [`bp import [FILE...]`](#bp-import-file): Merge Omron exports into `bp.csv`.
- [`bp legacy WORKBOOK`](#bp-legacy-workbook): Merge readings from the old Excel workbook into `bp.csv`.
- [`bp stats`](#bp-stats): Print daily averages and the period average.
- [`bp report`](#bp-report): Write the PDF report for a date range.
- [`bp trend`](#bp-trend): Write the one-page long-term trend report.

**Examples**:

```bash
bp import
bp stats --from 2026-06-01 --to 2026-12-06
bp report --from 2026-06-01
bp trend --from 2023
```

> [!note]
> All averages are **_averages of daily averages_**: every day counts once, however many readings it has.

## Commands

### `bp import [FILE...]`

Merges Omron exports into `bp.csv` (see [Importing Omron exports](#importing-omron-exports)).

- **Without `FILE`**: imports every `.csv` and `.xlsx` file in `data/inbox/` and moves them to `data/imported/`.
- **With `FILE`**: imports the given files but **_leaves them in place_**.

Prints the number of readings and new readings per file, and the new total in `bp.csv`.

---

### `bp legacy WORKBOOK`

Merges the `BP Data` sheet of the old Excel workbook (e.g. `excel/Blood Pressure.xlsx`) into `bp.csv`, with `source` set to `legacy`. It uses the same pre-processing and merging as `bp import`, so it is safe to run again.

```bash
bp legacy "$BP_HOME/excel/Blood Pressure.xlsx"
```

---

### `bp stats`

Prints the average SYS and DIA of each day with the number of readings, followed by the period average.

- `--from DATE`: First day (`YYYY-MM-DD`); default: first reading.
- `--to DATE`: Last day (`YYYY-MM-DD`); default: last reading.

---

### `bp report`

Writes an A4 PDF report for a date range to `reports/BP_<first day>_<last day>.pdf`, named after the first and last day with readings.

- `--from DATE`: First day (`YYYY-MM-DD`); default: 90 days before `--to`.
- `--to DATE`: Last day (`YYYY-MM-DD`); default: last reading.

The report is in **Czech** and contains:

- **Page 1**: header with the profile, period summary, chart of daily averages, chart of monthly ranges and the start of the daily table (newest day first).
- **Further pages**: the rest of the daily table in three columns.
- **Fixed scale**: charts use the same mmHg range in every report, so reports are easy to compare.
- **Home limits**: dashed lines at **135/85 mmHg** (ESH limits for home measurement).
- **Print friendly**: readable on black-and-white printers.

---

### `bp trend`

Writes a one-page A4 landscape report of the long-term trend to `reports/BP_trend_<first year>_<last year>.pdf`.

- `--from YEAR`: First year; default: first year with readings.
- `--to YEAR`: Last year; default: last year with readings.

The page shows quarterly averages with their typical range (25th to 75th percentile), a strip with the number of measured days per quarter, and a table with one row per year. Years with fewer than 30 measured days are greyed out.

## Installation

**bp** requires **Python** (>= 3.13) and **uv**.

```bash
cd bp-report

# Set the data folder path
cp .env.example .env

# Install dependencies and check that it runs
uv sync
uv run bp --help
```

To run `bp` from anywhere instead of `uv run bp` inside the repository, install it as an editable **uv** tool:

```bash
uv tool install --editable .
```

> [!warning]
> **bp** reads `.env` from the repository folder, so a global install **_must be editable_**. A regular install cannot find `.env`; in that case, set `BP_HOME` in your shell profile instead.
