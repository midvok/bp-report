# BP — Blood pressure report generator

> [!warning]
> This project is still a **_work in progress_**.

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
│   ├── cli_args.py   # Command-line options and help texts
│   ├── datadir.py    # Data folder: find it and name its files
│   ├── data.py       # Load, normalize and merge exports into bp.csv
│   ├── stats.py      # Daily, monthly and yearly averages
│   ├── report.py     # PDF report for a date range
│   ├── trend.py      # One-page long-term trend report
│   └── demo.py       # Synthetic demo data folder
├── docs/
│   └── data-format.md # Import, master and events table format
├── tests/            # pytest unit and smoke tests
├── .env.example      # Template for the data folder path
├── .env              # Your data folder path (not committed)
└── pyproject.toml
```

### Data folder

Set the data folder path as `BP_HOME` (see `.env.example`). **bp** uses the first value it finds: a `BP_HOME` environment variable, `.env` in the repository root, or `.env` in the user config folder (see [Install without cloning](#install-without-cloning)). All paths below are relative to `BP_HOME`. The folder itself **_must exist_**; **bp** creates the subfolders on first use.

```
BP-Reports/
├── data/
│   ├── inbox/        # Drop new exports and import files here
│   ├── imported/     # Imported files, named <first date>_to_<last date>_<source>
│   │   └── manual.csv  # Readings added with `bp add`
│   ├── backups/      # Daily copies of bp.csv
│   └── bp.csv        # Master table with all readings
├── reports/          # Generated PDF reports
├── excel/            # Old Excel workflow (legacy workbook, old exports)
└── profile.toml      # Patient details for the PDF header
```

`profile.toml` is optional. Its values are printed in the report header:

```toml
# Shown in the PDF report header
name = "Jan Novák"
born = "1980-01-01"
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

Each export is first normalized into the master table format: headers are matched case-insensitively without their unit, dates become `YYYY-MM-DD`, times `HH:MM`, and incomplete or implausible rows are dropped. A file without the required columns is **_skipped with a warning_** and stays in the inbox. See [Data format](docs/data-format.md) for the full rules.

### Merging

The normalized readings are then merged into `bp.csv`:

- **Duplicates**: a reading is identified by **date, time, SYS and DIA**, so overlapping exports are counted only once.
- **Pulse wins**: when a reading appears twice, the copy with a pulse value is kept (Omron exports beat legacy rows).
- **Newest wins**: if both copies have a pulse, the newly imported copy is kept, so re-importing an export updates the device and flags of existing rows.
- **Imported wins**: a manual reading on the same day with the same SYS and DIA, within 60 minutes or without a time, is replaced by the imported copy. The import lists the replaced readings.
- **All or nothing**: all files are loaded and merged in memory before anything is written. `bp.csv` is replaced atomically, so a crash **_never leaves a half-written file_** or a half-empty inbox.
- **Archiving**: after a successful import, the imported files are moved to `data/imported/` and renamed after their first and last reading date and their source (e.g. `2026-06-09_to_2026-12-05_omron.csv`). Files already in `data/imported/` are left as they are.

> [!tip]
> Before each change, **bp** copies `bp.csv` to `data/backups/bp.bak-<date>.csv`, once a day, and keeps the last 30 copies. Each copy holds the state before the day's first change, so a diff against `bp.csv` shows everything changed since.

### Master table

`data/bp.csv` holds one row per reading, newest first: date, time, SYS, DIA, pulse, source, device and the quality flags `ihb`, `movement` and `cuff_error`. See [Data format](docs/data-format.md#master-table) for all columns and value formats.

## Usage

```bash
bp COMMAND [ARGS] [OPTIONS]
```

**Options**:

- `-h, --help`: Show the help.
- `-V, --version`: Show the version.
- `--demo`: Use the demo data folder instead of `BP_HOME` (see [`bp demo`](#bp-demo)).

**Commands**:

- [`bp import [FILE...]`](#bp-import-file): Merge Omron exports and other import files into `bp.csv`.
- [`bp add SYS/DIA [PULSE]`](#bp-add-sysdia-pulse): Add one reading to `bp.csv` by hand.
- [`bp stats`](#bp-stats): Print daily averages and the period average.
- [`bp report`](#bp-report): Write the PDF report for a date range.
- [`bp trend`](#bp-trend): Write the one-page long-term trend report.
- [`bp demo`](#bp-demo): Rebuild the demo data folder with synthetic readings.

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

Merges Omron exports and other import files into `bp.csv` (see [Importing Omron exports](#importing-omron-exports) and [Data format](docs/data-format.md)).

- **Without `FILE`**: imports every `.csv` and `.xlsx` file in `data/inbox/` and moves them to `data/imported/`.
- **With `FILE`**: imports the given files and moves them to `data/imported/` as well. Files already in `data/imported/` **_stay as they are_**, so a rebuild keeps their names and, without `--source`, takes the source from the file name.
- `--source NAME`: set the source of the readings; a `source` column in the file still wins. Default: the label in the file name for files in `data/imported/`, else `omron` for OMRON devices and `legacy` for others.

Prints the number of readings and new readings per file, the implausible readings it skipped, and the new total in `bp.csv`.

> [!tip]
> `data/imported/` holds every file imported from the inbox and the readings added with `bp add`, so it can rebuild `bp.csv` from scratch: move `bp.csv` away and run `bp import "$BP_HOME"/data/imported/*`.

> [!warning]
> A rebuild **_loses every hand edit to `bp.csv`_**. Compare the new `bp.csv` with the one you moved away before deleting it.

---

### `bp add SYS/DIA [PULSE]`

Adds one reading to `bp.csv`, e.g. from a device without an export. The reading gets the source `manual` and is checked like an import, so implausible values are refused and a reading already in `bp.csv` is not added twice. A reading that an import already covers is refused too (see [Merging](#merging)).

Each reading is also kept in `data/imported/manual.csv`, so rebuilding `bp.csv` from `data/imported/` restores it. **_Fix typos in manual readings there as well as in `bp.csv`_**, or a rebuild brings them back.

- **Without options**: dates the reading now.
- `-d, --date DATE`: Day of the reading, in any [import date format](docs/data-format.md#values) such as `2026-12-13` or `13.12.2026`; a day and month without a year (`13.12.` or `13/12`) are in the current year. Without `--time`, its time is **_unknown_**.
- `-t, --time HH:MM`: Time of the reading, 24-hour; without `--date`, the day is today.
- `PULSE`: Pulse in bpm (optional).

Readings in the future are refused, so give `--date` for last night's reading after midnight.

---

### `bp stats`

Prints the average SYS and DIA of each day with the number of readings, followed by the period average.

- `--from DATE`: First day (`YYYY-MM-DD`); default: first reading.
- `--to DATE`: Last day (`YYYY-MM-DD`); default: last reading.
- `--csv`, `--xlsx`: Write the table of the view, without the summary, to `reports/BP_stats_<view>_<first day>_to_<last day>.csv` or `.xlsx` instead of printing it. Shares of high days are fractions from 0 to 1, shown as percent in XLSX. Needs a period or view option. Prefer XLSX for Excel where the decimal separator is a comma.

---

### `bp report`

Writes an A4 PDF report for a date range to `reports/BP_report_<first day>_to_<last day>.pdf`, named after the first and last day with readings.

- `--from DATE`: First day (`YYYY-MM-DD`); default: 90 days before `--to`.
- `--to DATE`: Last day (`YYYY-MM-DD`); default: last reading.

The report is in **English** and contains:

- **Page 1**: header with the profile, period summary, chart of daily averages, chart of monthly ranges and the start of the daily table (newest day first).
- **Further pages**: the rest of the daily table in three columns.
- **Fixed scale**: charts use the same mmHg range in every report, so reports are easy to compare.
- **Home limits**: dashed lines at **135/85 mmHg** (ESH limits for home measurement).
- **Print friendly**: readable on black-and-white printers.

---

### `bp trend`

Writes a one-page A4 landscape report of the long-term trend to `reports/BP_trend_<first year>_to_<last year>.pdf`.

- `--from YEAR`: First year; default: first year with readings.
- `--to YEAR`: Last year; default: last year with readings.

The page shows quarterly averages with their typical range (25th to 75th percentile), a strip with the number of measured days per quarter, and a table with one row per year. Years with fewer than 30 measured days are greyed out.

---

### `bp demo`

Rebuilds the **demo data folder** with **synthetic** readings, to try **bp** without real data or to make screenshots. With the **`--demo`** option, every command uses this folder instead of `BP_HOME`; **bp** builds it on first use. Run `bp demo` again to start over or to move the readings up to yesterday.

```bash
bp --demo import
bp --demo stats
bp --demo report
bp demo           # Start over, for example to import again
```

The demo folder holds:

- **`data/bp.csv`**: eight years of readings of a made-up patient up to six months ago: first sparse **legacy** rows, then **OMRON** readings with time, pulse and flags.
- **`data/inbox/`**: the last seven months up to yesterday as an OMRON connect-style CSV and XLSX export, overlapping `bp.csv` by one month and with one broken reading for `bp import` to skip.
- **`profile.toml`**: a demo patient for the report header.

It lives in the user cache folder, and `bp demo` prints its path. Demo commands **_never read `BP_HOME` or `.env`_**, so they never touch real data. Runs on the same day generate the same data.

| OS      | Demo folder                            |
| :------ | :------------------------------------- |
| Linux   | `~/.cache/bp-report/demo`              |
| macOS   | `~/Library/Caches/bp-report/demo`      |
| Windows | `%LOCALAPPDATA%\bp-report\Cache\demo`  |

> [!warning]
> `bp demo` **_deletes everything in the demo folder_**, including reports made there.

## Installation

This tool (**bp**) only requires **uv** on your machine (see the [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)). You don't need Python pre-installed—**uv** fetches the required Python version if needed and installs all packages into a local `.venv/` folder, leaving any existing Python untouched.

```bash
# 1. Get the code
git clone https://github.com/midvok/bp-report.git
cd bp-report

# 2. Create .env, then set BP_HOME in it to an existing data folder
cp .env.example .env

# 3. Install bp and its dependencies (omit --no-dev for development setup)
uv sync --no-dev

# 4. Run bp: show the help, import new exports, write the PDF report
uv run bp --help
uv run bp import
uv run bp report
```

- **Without Git**: on the GitHub page, choose **Code → Download ZIP** and unpack it. The folder is named `bp-report-main`; continue with step 2 inside it.
- **Exports**: `bp import` reads them from `data/inbox/` in the data folder (see [Importing Omron exports](#importing-omron-exports)).
- **Development**: run `uv sync` without `--no-dev`, which also installs the development tools (see [Developer notes](docs/developer-notes.md#running-and-installing-bp)).

### Global install (optional)

To run `bp` from any folder instead of `uv run bp` inside the repository, install it as an editable **uv** tool from the repository folder:

```bash
uv tool install --editable .
```

If `bp` isn't found afterwards, run `uv tool update-shell` and open a new terminal; it adds the folder with uv's tool commands to `PATH`.

> [!note]
> An editable install reads `.env` from the repository folder. A regular install (`uv tool install .`) can't find it and uses the config file or environment variable instead (see [Install without cloning](#install-without-cloning)).

### Install without cloning

To use **bp** without keeping a copy of the code, install it straight from GitHub as a **uv** tool:

```bash
uv tool install git+https://github.com/midvok/bp-report
```

Add `@<tag>` or `@<commit>` to the URL to install a specific version. Run `uv tool upgrade bp-report` to update. There's no repository folder in this case, so set `BP_HOME` in one of two ways:

- **Config file**: create `.env` in the user config folder with the line `BP_HOME=~/Documents/Health/BP-Reports`. Forward slashes and `~` work on every OS.
- **Environment variable**: set `BP_HOME` in your shell profile or user environment. After `setx` on Windows, open a new terminal.

| OS      | Config file                                    | Environment variable                           |
|---------|------------------------------------------------|------------------------------------------------|
| Linux   | `~/.config/bp-report/.env`                     | `export BP_HOME=...` in `~/.bashrc`            |
| macOS   | `~/Library/Application Support/bp-report/.env` | `export BP_HOME=...` in `~/.zshrc`             |
| Windows | `%APPDATA%\bp-report\.env`                     | `setx BP_HOME "~\Documents\Health\BP-Reports"` |

If `BP_HOME` is missing, **bp** prints the config file path in its error message.
