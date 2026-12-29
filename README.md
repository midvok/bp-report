# BP — Blood Pressure Report Generator

> [!warning]
> This project is still a **_work in progress_**.

**bp** is a command-line tool that imports and merges blood pressure readings from any compatible **CSV** or **XLSX** file (such as exports from the **OMRON connect** app) and manual entries into one master table. It shows statistics in the terminal, exports summary tables to CSV or XLSX, and generates compact, printable **PDF** reports.

## Why bp

The free PDF reports from the **OMRON connect** app are impractical for reviewing blood pressure or bringing to a doctor's visit. The longest period the app exports is 6 months—with no longer-term overview—and that alone spreads over 50 pages without an overview page or useful statistics. If you want a better premium report, you have to pay a subscription just for the reports.

**bp** turns your raw exports into concise, print-friendly reports with fixed scales, period summaries, and long-term trends—**_locally, offline, and free_**.

## How it works

**bp** merges exports and manual readings into one master table (`data/bp.csv`) inside your `BP_HOME` data folder, then reads it to produce terminal summaries, spreadsheet exports, and printable PDF reports:

![How bp works](docs/images/readme-overview.svg)

## Installation

**bp** requires **uv** (see the [uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)) and **Git** (unless you download a ZIP archive; see [Run from a clone](#run-from-a-clone)). You don't need Python pre-installed: **uv** fetches the required Python version and creates an isolated environment automatically.

### Install from GitHub (without cloning)

Recommended for most users. Installs `bp` globally as a **uv** tool straight from GitHub:

```bash
# 1. Install bp as a global uv tool
uv tool install git+https://github.com/midvok/bp-report

# 2. Try it immediately with synthetic data (no BP_HOME needed)
bp --help
bp --demo stats
```

- **`bp` not found**: run `uv tool update-shell` and open a new terminal.
- **Use your own data**: configure `BP_HOME` before importing or generating reports (see [Setting BP_HOME](#setting-bp_home)).
- **Pin a version**: append `@<tag>` or `@<commit>` to the repository URL.
- **Update later**: run `uv tool upgrade bp-report`.
- **Uninstall**: run `uv tool uninstall bp-report` (your data folder stays untouched).

### Run from a clone

Keeps a local copy of the repository and runs `bp` inside its `.venv/` without installing it globally:

```bash
# 1. Get the code
git clone https://github.com/midvok/bp-report.git
cd bp-report

# 2. Create .env and set BP_HOME to an existing data folder
cp .env.example .env

# 3. Create .venv and install dependencies (omit --no-dev for development tools)
uv sync --no-dev

# 4. Run bp in the project environment
uv run bp --help
```

- **Avoid typing `uv run`**: activate the virtual environment with `source .venv/bin/activate` (Linux/macOS) or `.venv\Scripts\activate` (Windows), then you can run `bp` directly.
- **Without Git**: choose **Code → Download ZIP** on GitHub, unpack `bp-report-main`, and continue from step 2.
- **Development setup**: run `uv sync` without `--no-dev` to install testing, linting, and formatting tools (see [Developer notes](docs/developer-notes.md)).

### Global install from a clone

To run `bp` from any folder while keeping a local clone, install it as an editable **uv** tool from the repository root:

```bash
uv tool install --editable .
```

- **`bp` not found**: run `uv tool update-shell` and open a new terminal.
- **Keep `--editable`**: an editable install reads `.env` and code straight from the repository folder; a regular `uv tool install .` copies the code and ignores the repository `.env`.

## Data folder

Code and health data live in **_separate folders_**. The repository holds code only, while readings, exports, and reports live in the **data folder** (`BP_HOME`), which you can safely sync via **Nextcloud**, **OneDrive**, or similar storage.

> [!important]
> Health data **_never goes into the repository_**. `.gitignore` blocks `*.csv`, `*.xlsx`, and `*.pdf` files as a safety net.

All paths below are relative to `BP_HOME`. The root folder **_must exist_**; **bp** creates the subfolders on first use.

```text
BP-Reports/
├── data/
│   ├── backups/        # Daily copies of bp.csv (last 30 kept)
│   ├── imported/       # Archived import files (<first>_to_<last>_<source>)
│   │   └── manual.csv  # Readings added with `bp add`
│   ├── inbox/          # Drop new CSV and XLSX import files here
│   └── bp.csv          # Master table with all readings
├── reports/            # Generated PDF reports and stats exports
└── profile.toml        # Optional patient details for the PDF header
```

### Setting BP_HOME

**bp** resolves `BP_HOME` in the following order and uses the **_first value it finds_**:

1. **One-off command override**: set `BP_HOME` for a single invocation (overrides everything else).

```bash
BP_HOME=path/to/BP-Reports bp COMMAND [OPTIONS]
```

2. **Environment variable**: export `BP_HOME` in your shell profile or user environment.

```bash
# Linux (~/.bashrc) or macOS (~/.zshrc)
export BP_HOME=~/Documents/Health/BP-Reports
```

3. **Repository `.env`**: create `.env` in the repository root (used when running from a clone or an editable install).

```bash
cp .env.example .env
# Set inside .env:
# BP_HOME=~/Documents/Health/BP-Reports
```

4. **User config `.env`**: create `.env` in the user config folder (works with any install, including global installs from GitHub).

```bash
# Linux example
mkdir -p ~/.config/bp-report
echo 'BP_HOME=~/Documents/Health/BP-Reports' > ~/.config/bp-report/.env
```

Forward slashes and `~` work in `.env` on every OS. If `BP_HOME` is unset, **bp** prints the expected config file path in its error message.

| OS      | User config `.env`                             | Environment variable                           |
| :------ | :--------------------------------------------- | :--------------------------------------------- |
| Linux   | `~/.config/bp-report/.env`                     | `export BP_HOME=...` in `~/.bashrc`            |
| macOS   | `~/Library/Application Support/bp-report/.env` | `export BP_HOME=...` in `~/.zshrc`             |
| Windows | `%APPDATA%\bp-report\.env`                     | `setx BP_HOME "~\Documents\Health\BP-Reports"` |

### Patient profile

`profile.toml` is optional; its fields appear in the PDF report header:

```toml
# Shown in the PDF report header
name = "Jan Novák"
born = "1980-01-01"
device = "OMRON Complete"
```

## Usage

```bash
bp [OPTIONS] COMMAND [ARGS]
```

**Global options** (`--demo` also works after `COMMAND`):

- `-h, --help`: Show help.
- `-V, --version`: Show the version.
- `--demo`: Use the synthetic demo data folder instead of `BP_HOME`.

**Commands**:

| Command                                          | Summary                                                            |
| :----------------------------------------------- | :----------------------------------------------------------------- |
| [`bp import [FILE...]`](#bp-import-file)         | Merge CSV or XLSX files into `bp.csv` and archive them.            |
| [`bp add SYS/DIA [PULSE]`](#bp-add-sysdia-pulse) | Add a single reading by hand.                                      |
| [`bp stats`](#bp-stats)                          | Show the terminal dashboard, period tables, or export to CSV/XLSX. |
| [`bp report`](#bp-report)                        | Generate a monthly or yearly A4 portrait PDF report.               |
| [`bp demo`](#bp-demo)                            | Reset the demo data folder with fresh synthetic readings.          |

**Examples**:

```bash
bp import                     # Import all files from data/inbox/
bp add 132/84 72              # Add one reading with pulse, dated now
bp stats                      # Print the terminal dashboard
bp stats -M -n 12 --xlsx      # Export last 12 months to XLSX
bp report -n 12               # Write a 12-month PDF report
bp report -Y --from 2023      # Write a long-term yearly PDF from 2023
```

> [!note]
> All period statistics are **_averages of daily averages_**: every measured day counts once, regardless of how many readings were taken that day.

## Commands

### `bp import [FILE...]`

Merges CSV and XLSX files in the [import format](docs/data-format.md#import-table) into `bp.csv` and moves imported files to `data/imported/`.

- **Without `FILE`**: imports every `.csv` and `.xlsx` file in `data/inbox/`.
- **With `FILE`**: imports the given files and archives them. Files already inside `data/imported/` **_stay where they are_** and keep their filename source label.
- `--source NAME`: sets the source label for rows without a `source` column (default: filename label for archived files, else `omron` for OMRON devices and `legacy` for others).

Prints readings loaded and added per file, any skipped implausible rows, any replaced manual readings, and the new total in `bp.csv`.

> [!tip]
> Because `data/imported/` keeps every archived export and `manual.csv`, you can rebuild `bp.csv` from scratch: move `bp.csv` aside and run `bp import "$BP_HOME"/data/imported/*`.

> [!warning]
> Rebuilding **_loses manual edits made directly to `bp.csv`_**. Diff the rebuilt file against your old copy before deleting it.

### `bp add SYS/DIA [PULSE]`

Adds one reading with source `manual` to `bp.csv` and logs it in `data/imported/manual.csv` so rebuilds preserve it. Readings go through the same plausibility and duplicate checks as imports, and future timestamps are refused.

- **Without date/time options**: dates the reading now.
- `-d, --date DATE`: reading date in any [import date format](docs/data-format.md#values) (e.g. `2026-12-13`, `13.12.2026`, or `13/12` for the current year). Without `--time`, the time stays **_unknown_**.
- `-t, --time HH:MM`: 24-hour time; without `--date`, uses today.
- `PULSE`: optional pulse in bpm.

### `bp stats`

Shows blood pressure statistics in the terminal, or exports a table to `reports/`. Without options, prints the **dashboard** (overview of range, readings, sources, and flags; yearly averages plus the last 4 quarters; and averages for the last 90, 30, and 7 days).

- **Period** (any two of `--from`, `--to`, and `-n` can be combined; all three together is an error):
  - `--from DATE`, `--to DATE`: inclusive bounds accepting `YYYY`, `YYYY-MM`, or loose dates such as `2026-06-01` or `15/6` (defaults: first and last reading).
  - `-n, --count N`: number of days, months, quarters, or years matching the view (counts forward from `--from`, otherwise backward from `--to` or the last reading).
- **View**:
  - `-D, --daily`: one row per day (default when a period is given).
  - `-M, --monthly`: one row per calendar month.
  - `-Q, --quarterly`: one row per calendar quarter.
  - `-Y, --yearly`: one row per calendar year.
- **Export** (requires a period or view option):
  - `--csv`: write the view table (without the summary) to `reports/BP_stats_<view>_<first>_to_<last>.csv`.
  - `--xlsx`: write the view table to `.xlsx` instead (prefer **XLSX** for Excel locales that use a comma decimal separator).

### `bp report`

Writes an A4 portrait PDF report to `reports/`. By default it creates a **monthly report** (`reports/BP_report_<first>_to_<last>.pdf`, e.g. `BP_report_2026-07_to_2026-12.pdf`); with `-Y`/`--yearly` it creates a **long-term yearly report** (`reports/BP_report_yearly_<first>_to_<last>.pdf`, e.g. `BP_report_yearly_2019_to_2026.pdf`).

- **View**:
  - `-M, --monthly`: monthly report aligned to full calendar months (default).
  - `-Y, --yearly`: long-term yearly report (`Long-term blood pressure report`).
- **Period** (inclusive bounds; any two of `--from`, `--to`, and `-n` can be combined; all three together is an error):
  - `--from PERIOD`: first month (`YYYY-MM`) or year (`YYYY`). In monthly mode without `--to` or `-n`, covers up to 12 months forward (capped at the last reading). Yearly mode requires `YYYY` only and runs through the last reading by default.
  - `--to PERIOD`: last month or year, inclusive (default: last reading).
  - `-n, --count N`: number of months (default: 12) or years with `-Y` (default: all years with readings). Counts forward from `--from`, otherwise backward from `--to` or the last reading.

Monthly report (`-M`, default):

- **Page 1**: patient header, overview KPI cards and period metadata (an in-progress current month is clamped to today so future days do not reduce coverage), daily rolling-average and monthly range charts (sharing the same y-scale and month ticks), and a monthly summary table.
- **Continuation pages**: daily averages in three columns, newest day first.
- **Fixed scales and limits**: consistent mmHg y-axis and cell shading across reports, dashed **135/85 mmHg** home hypertension limits (ESH guidelines), and greyscale-safe colors.

Yearly report (`-Y`):

- Shows a centered 30-day (≤18 months) or 90-day (>18 months) rolling average with its 25th–75th percentile band (plotted weekly for compact PDFs), an aligned quarterly DIA–SYS range-bar chart (measured days shown inside each bar, sparse quarters below 25 % coverage dimmed), and a yearly summary table matching the monthly report (sparse years greyed out).

### `bp demo`

Rebuilds the **demo data folder** with 8 years of synthetic readings up to yesterday (older legacy rows plus newer OMRON readings in `bp.csv`, two overlapping CSV/XLSX exports in `data/inbox/` with one broken reading, and a demo `profile.toml`).

```bash
bp --demo stats
bp --demo import
bp --demo report
bp demo           # Reset the demo folder to start over
```

Add `--demo` to any command to run against this folder; it is created automatically on first use. Demo commands **_never read `BP_HOME` or `.env`_**, so real data is never touched.

| OS      | Demo folder                           |
| :------ | :------------------------------------ |
| Linux   | `~/.cache/bp-report/demo`             |
| macOS   | `~/Library/Caches/bp-report/demo`     |
| Windows | `%LOCALAPPDATA%\bp-report\Cache\demo` |

> [!warning]
> `bp demo` **_deletes everything in the demo folder_**, including any reports created there.

## Importing and merging

Any CSV or XLSX file matching the [import table format](docs/data-format.md#import-table) can be imported—**OMRON connect** exports (`Your Requested OMRON Report from <start> to <end>.csv` or `.xlsx`) work out of the box.

```bash
# 1. Drop new export files into the inbox (or pass file paths directly to `bp import`)
mv ~/Downloads/"Your Requested OMRON Report"*.xlsx "$BP_HOME/data/inbox/"

# 2. Normalize, merge into bp.csv, and archive
bp import
```

### Pre-processing

Headers are matched case-insensitively without units, dates become `YYYY-MM-DD`, times become 24-hour `HH:MM`, and incomplete or implausible rows are filtered out. Files missing required columns or containing invalid formats are **_skipped with a warning_** and left in the inbox.

### Merging rules

- **Deduplication**: readings are keyed by **date, time, SYS, and DIA**, so overlapping exports are safe.
- **Pulse wins**: if a duplicate appears, the copy with a pulse value is kept.
- **Newest wins**: if both copies have a pulse, the newly imported row replaces the old one, updating device and flag fields.
- **Imported wins over manual**: a manual reading on the same day with matching SYS/DIA (and pulse, if both have one), within 60 minutes or without a time, is replaced by the imported copy and reported.
- **Atomic writes and backups**: all files are merged in memory before writing `bp.csv` atomically, and **bp** saves one daily backup to `data/backups/bp.bak-<date>.csv` (keeping the last 30) before modifying it.
- **Archiving**: imported files are moved to `data/imported/` and named `<first>_to_<last>_<source>.<ext>`.

### Master table

`data/bp.csv` stores one row per reading, newest first: `date`, `time`, `sys`, `dia`, `pulse`, `source`, `device`, `ihb`, `movement`, and `cuff_error`. See [Data format](docs/data-format.md#master-table) for exact column types and values.

## Documentation

| Document                                        | Contents                                                            |
| :---------------------------------------------- | :------------------------------------------------------------------ |
| [Data format](docs/data-format.md)              | Import, master, manual journal, and events table specifications.    |
| [Blood pressure statistics](docs/statistics.md) | Formulas, percentiles, ESH limits, rounding, and color scales.      |
| [Code guide](docs/code-guide.md)                | Data flow, module roles, libraries, and pandas/matplotlib notes.    |
| [Developer notes](docs/developer-notes.md)      | Repository layout, **uv** workflow, versioning, linting, and tests. |
