# Developer Notes

This document explains how **bp** is set up, run and built: the **uv** workflow, the code tools, the package layout, the data flow and the libraries behind the PDF reports. For usage see the [README](../README.md), for the file formats see [Data format](data-format.md) and for the formulas behind the numbers see [Statistics](statistics.md).

## Project setup with uv

**uv** is a Python project manager. It installs Python itself, creates the virtual environment, resolves the dependencies and runs commands in that environment. It replaces `pyenv`, `venv`, `pip` and `pip-tools` with one fast tool.

The files uv works with, as they appear in **bp**:

```text
bp-report/
├── .venv/                  # Virtual environment, created by uv sync
│   ├── bin/                # python, bp and the other commands
│   ├── lib/                # Installed packages
│   └── pyvenv.cfg          # Which Python the venv was built from
├── src/
│   └── bp_report/          # The package (see Package layout)
│       ├── __init__.py
│       ├── cli.py
│       └── ...
├── .python-version         # Python version of the project
├── README.md
├── pyproject.toml          # Project definition
└── uv.lock                 # Exact versions of all dependencies
```

`uv init --package NAME` creates this skeleton for a new project. The first `uv sync` adds `.venv/` and `uv.lock`.

### What uv manages

| File              | Purpose                                                                | Committed |
| :---------------- | :--------------------------------------------------------------------- | :-------- |
| `pyproject.toml`  | Project metadata, dependencies, the `bp` command and the build backend | Yes       |
| `uv.lock`         | Exact versions of every dependency, including indirect ones            | Yes       |
| `.python-version` | Python version of the project                                          | Yes       |
| `.venv/`          | Virtual environment with Python, the dependencies and **bp** itself    | No        |

- **Requirements and versions**: `pyproject.toml` says what the project needs (e.g. `pandas>=3.1.2`), and `uv.lock` records what was actually installed. Committing the lock file gives **_the same versions on every machine_**.
- **Disposable venv**: `.venv/` can be deleted at any time; `uv sync` rebuilds it from the lock file.
- **Dependency groups**: `[dependency-groups] dev` holds tools that are only needed for development (**JupyterLab**, **spyder-kernels**, and the code tools **yapf**, **Ruff** and **Pyright**). `uv sync` installs them by default, and `uv sync --no-dev` leaves them out.

#### pyproject.toml

The project definition. `uv add` and `uv remove` edit the `dependencies` list, so the file rarely needs editing by hand.

```toml
[project]
name = "bp-report"                       # Project name; the package is bp_report
version = "0.1.0"
description = "Import Omron blood pressure exports and generate PDF reports"
readme = "README.md"
requires-python = ">=3.13"
dependencies = [                         # Needed to run bp
    "matplotlib>=3.11.2",
    "openpyxl>=3.1.5",
    "pandas>=3.1.2",
    "python-dotenv>=1.2.4",
]

[project.scripts]
bp = "bp_report.cli:main"                # Command = module:function

[build-system]                           # How the package is built and installed
requires = ["uv_build>=0.13.9,<0.14.0"]
build-backend = "uv_build"

[dependency-groups]
dev = [                                  # Development tools only
    "jupyterlab>=4.6.7",
    "pandas-stubs>=3.1.2.261202",
    "pyright>=1.1.414",
    "ruff>=0.17.7",
    "spyder-kernels>=3.1.7",
    "yapf>=0.43.0",
]
```

### Why a uv project instead of a script

A standalone `script.py` (run with `python script.py`) is fine for a quick job. Once it needs third-party packages, you either rely on whatever is installed globally or juggle separate tools (such as **venv**, **virtualenv**, **pip-tools**, **Poetry** or **Pipenv**). A **uv** project handles all of this explicitly in one tool:

- **One-command setup**: `uv sync` installs the right Python and all dependencies, so a new machine is ready in seconds.
- **Same versions everywhere**: the lock file pins every package, so code that works today still works next year and on another computer.
- **Isolated**: packages live in the project's `.venv/`, not in the system Python. Upgrading one project can't break another one or the system's own tools.
- **No manual activation**: `uv run` syncs and uses the project environment automatically, so **_no forgotten or stale venvs_**.
- **A real CLI**: Run `bp` directly with subcommands and `--help` instead of `python path/to/script.py`.
- **Room to grow**: the code is split into modules that import each other (`from bp_report import stats`), which works reliably only in an installed package.

Running a module file directly (`python src/bp_report/cli.py`) therefore doesn't work: system Python lacks the dependencies, and internal imports will fail.

## Running and installing bp

**bp** runs in the project environment in `.venv/`, which **uv** creates and keeps up to date. There is no need to activate it: `uv run` uses it for every command.

### Setting up the environment

The only requirement is **uv** (see [Installing uv](https://docs.astral.sh/uv/getting-started/installation/)). If the Python version set in `.python-version` is missing, uv downloads it.

```bash
# 1. Go to the repository folder
cd bp-report

# 2. Create .env, then set BP_HOME in it to the data folder
cp .env.example .env

# 3. Create .venv with Python, the dependencies, the dev tools and bp itself
uv sync

# 4. Check that it runs
uv run bp --help
```

`uv sync` installs the exact versions from `uv.lock`, so every machine gets the same environment. After pulling changes there is no need to rerun it: `uv run` syncs `.venv` before every run.

### Running bp in the project environment

Ways to run **bp** in the project environment:

```bash
# Run the command (preferred)
uv run bp stats

# Run the module, e.g. under a debugger
uv run python -m bp_report.cli stats

# Open a Python shell or JupyterLab with the project environment
uv run python
uv run jupyter lab
```

> [!tip]
> `uv sync` installs **bp** into `.venv` as an **editable install**: the venv points to `src/` instead of holding a copy. Code changes take effect on the next run, without reinstalling.

### Installing bp as a global tool

To run `bp` from any folder without `uv run`, install it as a **uv tool**, the uv counterpart of **pipx**:

```bash
uv tool install --editable .
```

The install does three things:

1. Creates a separate environment under `~/.local/share/uv/tools/bp-report/`, with its own Python and the dependencies from `pyproject.toml`, without the `dev` group.
2. Links that environment to the repo's `src/` folder instead of copying the code (that's what `--editable` means).
3. Puts a `bp` launcher into `~/.local/bin/`.

Because of the link, the tool always runs the current code in the repo. Whether a change needs a reinstall depends on what it touches:

| Change                                         | Reinstall | Why                                              |
| :--------------------------------------------- | :-------- | :----------------------------------------------- |
| Edit or add a module in `src/bp_report/`       | No        | The tool reads the code from `src/` on every run |
| Edit `.env`                                    | No        | It is read on every run                          |
| Add or remove a dependency                     | Yes       | The tool environment has its own packages        |
| Add or rename a command in `[project.scripts]` | Yes       | The launchers are created at install time        |
| Move or rename the repo folder                 | Yes       | The link points to the old path                  |

```bash
# Reinstall after a dependency or command change
uv tool install --editable --reinstall .

# Show installed tools, or remove bp
uv tool list
uv tool uninstall bp-report
```

> [!warning]
> The install **_must be editable_**. `data.py` finds `.env` relative to its own file, two folders up from `src/bp_report/`. A regular install copies the code into the tool environment, where there is no `.env`.

> [!note]
> Inside the repo, `uv run bp` needs none of this: it syncs `.venv` with `pyproject.toml` before every run.

### uv command reference

#### Project and environment

| Command                  | Purpose                                        |
| :----------------------- | :--------------------------------------------- |
| `uv init --package NAME` | Create a new project with the src layout       |
| `uv sync`                | Create or update `.venv` to match `uv.lock`    |
| `uv sync --no-dev`       | The same, without the development tools        |
| `uv run bp ...`          | Run **bp** in the project environment          |
| `uv run python`          | Open a Python shell in the project environment |
| `uv python list`         | Show installed and available Python versions   |
| `uv python install 3.14` | Install another Python version                 |
| `uv tool list`           | Show globally installed tools                  |

#### Packages

| Command                          | Purpose                                                     |
| :------------------------------- | :---------------------------------------------------------- |
| `uv add NAME`                    | Add a dependency to `pyproject.toml`, lock and install it   |
| `uv add --dev NAME`              | Add a development-only dependency                           |
| `uv remove NAME`                 | Remove a dependency                                         |
| `uv lock --upgrade`              | Upgrade all dependencies to the newest allowed versions     |
| `uv lock --upgrade-package NAME` | Upgrade one dependency                                      |
| `uv tree`                        | Show the dependency tree                                    |
| `uv tree --outdated --depth 1`   | Show which direct dependencies have newer versions          |
| `uv pip list`                    | List the packages installed in `.venv` with their versions  |
| `uv pip show NAME`               | Show one installed package: version, location, requirements |
| `uv pip check`                   | Check that the installed packages are compatible            |

The `uv pip` commands look at what is **_actually installed_** in `.venv`; the other commands work with `pyproject.toml` and `uv.lock`. Add packages with `uv add`, not `uv pip install`: `uv pip install` changes only `.venv`, and the next `uv sync` removes the package again.

## Checking and formatting code

Three development tools keep the code consistent and catch mistakes. They use **static analysis**: they read the source code without running it. All three are configured in `pyproject.toml`:

| Tool        | Job                                                                                     | Config section   |
| :---------- | :-------------------------------------------------------------------------------------- | :--------------- |
| **yapf**    | **Formatter**: rewrites the layout (line breaks, indentation, spacing)                  | `[tool.yapf]`    |
| **Ruff**    | **Linter**: finds unused imports, undefined names and common bug patterns               | `[tool.ruff]`    |
| **Pyright** | **Type checker**: finds values of the wrong type, e.g. `None` where a `str` is required | `[tool.pyright]` |

All three are in the `dev` dependency group, so `uv sync` installs them and `uv run` runs them from `.venv`.

### Running the tools

Run them in this order: format first, so the linter and the type checker see the final code.

```bash
# 1. Format: preview the changes, then apply them
uv run yapf --diff src/bp_report/cli.py
uv run yapf --in-place src/bp_report/cli.py

# 2. Lint
uv run ruff check src/bp_report/cli.py

# 3. Check types
uv run pyright src/bp_report/cli.py
```

For the whole package, pass the folder instead of a file. **yapf** also needs `--recursive`:

```bash
uv run yapf --diff --recursive src/
uv run yapf --in-place --recursive src/
uv run ruff check src/
uv run pyright src/
```

> [!tip]
> Join commands with `;` to run every tool and see all problems at once:
>
> ```bash
> uv run ruff check src/; uv run pyright src/
> # Or specify a particular file
> f=src/; uv run ruff check "$f"; uv run pyright "$f"
> ```

More **Ruff** commands:

| Command                               | Purpose                                                 |
| :------------------------------------ | :------------------------------------------------------ |
| `uv run ruff check --fix src/`        | Fix the issues Ruff can fix itself, e.g. unused imports |
| `uv run ruff check --statistics src/` | Count the issues per rule                               |
| `uv run ruff rule B905`               | Explain a rule by its code                              |

### What the configuration does

- **yapf**: PEP 8 style with 88 columns and closing brackets on their own line. The project's `[tool.yapf]` takes precedence over a personal yapf style file, so the code is formatted the same way on every machine.
- **Ruff**: Ruff's default rules (syntax errors, unused and undefined names) plus **Bugbear** (`B`, likely bugs), import sorting (`I`) and syntax upgrades for Python 3.13 (`UP`).
- **Pyright**: the `basic` checking level, using the packages in `.venv`. **Pylance**, the Python extension in **VS Code**, is built on Pyright and reads the same section, so the editor and the command line report the same problems. **pandas-stubs** gives Pyright the pandas types; without it, most pandas code shows false errors.

> [!warning]
> Don't use `ruff format`. It formats like **black** and would **_undo the yapf layout_**, e.g. by putting every argument on its own line.

> [!note]
> By default, Pylance checks **_only the files open in the editor_**. Run `uv run pyright src/` to see the problems in all modules.

## Package layout

### Why src/bp_report/

The code lives two folders deep, and each folder has its own job:

- **`bp_report/`** is the **import package**: its name is what code imports (`from bp_report import stats`).\
  It is the project name `bp-report` with `-` replaced by `_`, because Python names can't contain `-`. The **uv_build** backend looks for the package under exactly this name.
- **`src/`** keeps the package **_off the import path_** of the repo root. Python can import `bp_report` only from the install in `.venv`, so the code always runs the way the `bp` command runs it, never from a stray folder by accident.

> [!note]
> **Why not a flat `bp_report/` or a bare `src/`?**
>
> A flat `bp_report/` in the repo root (the "flat layout") works too, but Python then imports it straight from the current folder, which can hide packaging mistakes until the code runs somewhere else.
>
> A bare `src/` with the modules directly inside makes `src` the package name: imports would read `from src import stats`, and the installed package would be called `src`, clashing with any other project that does the same.

> [!tip]
> The **src layout** pays off once a `tests/` suite is added next to `src/`: tests import the installed `bp_report`, exactly as the `bp` command does. They can point `BP_HOME` at a temporary data folder, because an environment variable wins over `.env`.

### From the bp command to cli.main()

The `bp` command is declared in `pyproject.toml`:

```toml
[project.scripts]
bp = "bp_report.cli:main"
```

1. `uv sync` installs the project and generates a small launcher, `.venv/bin/bp`.
2. The launcher runs `from bp_report.cli import main` and calls `main()`.
3. `main()` parses the arguments with **argparse** and calls the matching `cmd_*` function.
4. Each `cmd_*` function calls the modules that do the work.

## Data flow

**bp** works as a pipeline around one file, the master table `bp.csv`. `bp import` writes it, and every other command only reads it:

```text
data/inbox/*.csv, *.xlsx
   │
   │  bp import
   │    data.load_export()     read, normalize, split off implausible rows
   │    data.merge()           add to the master table, drop duplicates
   │    data.archive()         move the file to data/imported/
   ▼
data/bp.csv
   │
   │  bp stats | report | trend
   │    stats.daily_means()    one row per day
   │    stats.monthly_means()  months (visit report)
   │    stats.summarize()      quarters and years (trend report)
   ▼
terminal                       ← bp stats
reports/BP_report_*.pdf        ← bp report
reports/BP_trend_*.pdf         ← bp trend
```

| Module      | Role                                                                  |
| :---------- | :-------------------------------------------------------------------- |
| `cli.py`    | Command-line parsing; the only module that prints to the terminal     |
| `data.py`   | Data folder paths, import, normalization and merging of `bp.csv`      |
| `stats.py`  | All calculations: daily, monthly, quarterly and yearly figures        |
| `report.py` | Visit report; also shared drawing helpers (colors, shading, rounding) |
| `trend.py`  | Long-term trend report, reusing the helpers from `report.py`          |

## Report generation

### Libraries used

| Library               | Used for                                                    | Why                                                                                 |
| :-------------------- | :---------------------------------------------------------- | :---------------------------------------------------------------------------------- |
| **pandas**            | Reading CSV/XLSX, cleaning, merging, grouping and averaging | Tables with dates and missing values are its core strength; most steps are one line |
| **matplotlib**        | Charts, tables and the PDF pages                            | Draws charts and tables on one page and writes multi-page PDFs on its own           |
| **openpyxl**          | Reading `.xlsx` files                                       | The engine pandas uses for Excel files; never imported directly                     |
| **python-dotenv**     | Loading `BP_HOME` from `.env`                               | Keeps the private data path out of the code                                         |
| **tomllib** (stdlib)  | Reading `profile.toml`                                      | Built into Python, no extra dependency                                              |
| **argparse** (stdlib) | Commands and options                                        | Built into Python and enough for four commands                                      |

A dedicated PDF library such as **ReportLab** or **WeasyPrint** would give finer control over text layout, but needs a second tool for the charts. With **matplotlib** the whole page, including the tables, is one figure, and everything is placed in the same coordinates.

### Pandas basics

The examples below show the pandas features **bp** relies on, without the surrounding details. Each example continues with the `df` or `daily` table of the previous one.

#### Loading and cleaning

**bp** reads every column as text (`dtype=str`) and converts it explicitly, so a stray value can't silently change a column's type.

```python
import pandas as pd

# In bp: raw = pd.read_csv(path, dtype=str) or pd.ExcelFile(path).parse(sheet)
raw = pd.DataFrame({
    "Date": ["2026-12-01", "2026-12-01", "2026-12-02", "2026-12-02", "2026-12-03"],
    "Systolic (mmHg)": ["142", "138", "x", "131", "80"],
    "Diastolic (mmHg)": ["88", "86", "85", "82", "95"],
})

df = raw.rename(columns={
    "Date": "date",
    "Systolic (mmHg)": "sys",
    "Diastolic (mmHg)": "dia",
})

# Convert text to numbers; invalid values become NaN
for col in ("sys", "dia"):
    df[col] = pd.to_numeric(df[col], errors="coerce")

# Drop incomplete rows; Int64 (capital I) is an integer type that allows missing values
df = df.dropna(subset=["sys", "dia"]).astype({"sys": "Int64", "dia": "Int64"})

# Filter with a boolean mask: | is "or", ~ is "not"
bad = (df["sys"] <= df["dia"]) | ~df["sys"].between(60, 300)
df = df[~bad].reset_index(drop=True)
```

#### Merging without duplicates

```python
new = pd.DataFrame({
    "date": ["2026-12-02", "2026-12-04"],
    "sys": [131, 129],
    "dia": [82, 80],
}).astype({"sys": "Int64", "dia": "Int64"})

# Stack both tables, then keep one row per reading (the newest copy)
combined = pd.concat([df, new], ignore_index=True)
df = combined.drop_duplicates(["date", "sys", "dia"], keep="last")
df = df.sort_values("date", ignore_index=True)
```

#### Daily averages

Dates are stored as `YYYY-MM-DD` text, which sorts and compares like a date, so `between()` filters a date range without converting.

```python
period = df[df["date"].between("2026-12-01", "2026-12-31")]

# One row per day, named aggregations: new_column=(source_column, function)
daily = period.groupby("date").agg(
    count=("sys", "size"),
    sys=("sys", "mean"),
    dia=("dia", "mean"),
)

# Average of the daily averages
print(daily[["sys", "dia"]].mean())

# Newest day first, as in the report table
for day, row in daily.iloc[::-1].iterrows():
    print(day, row["count"], round(row["sys"]), round(row["dia"]))
```

#### Calendar periods and percentiles

`to_period()` turns dates into calendar periods (`"M"` month, `"Q"` quarter, `"Y"` year), which `groupby()` then uses as group labels.

```python
quarters = pd.to_datetime(daily.index).to_period("Q")
groups = daily.groupby(quarters)

summary = pd.DataFrame({
    "days": groups.size(),
    "sys": groups["sys"].mean(),
    "sys_q1": groups["sys"].quantile(0.25),
    "sys_q3": groups["sys"].quantile(0.75),
    "sys_high": (daily["sys"] >= 135).groupby(quarters).mean(),
})

# Add empty quarters as NaN rows, so charts show the gap
full = pd.period_range(summary.index.min(), summary.index.max(), freq="Q")
summary = summary.reindex(full)

# Change from the previous quarter with data
change = summary["sys"].dropna().diff()
```

### How a PDF page is built

**bp** uses three **matplotlib** objects:

- **Figure**: one page. `Figure(figsize=(8.27, 11.69))` is A4 portrait, in inches.
- **Axes**: a rectangle on the page that holds one chart or table. `fig.add_axes((left, bottom, width, height))` places it in fractions of the page (0–1), measured from the bottom left corner.
- **PdfPages**: the PDF file. Each `pdf.savefig(fig)` adds one page.

**bp** creates `Figure` objects directly instead of using `matplotlib.pyplot`. **pyplot** keeps global state for interactive work (current figure, GUI windows), which a script that only writes PDFs doesn't need.

### Example: a basic chart

```python
import matplotlib.dates as mdates
import pandas as pd
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

daily = pd.DataFrame(
    {"sys": [140, 131, 136, 129], "dia": [87, 82, 86, 80]},
    index=pd.to_datetime(["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]),
)

fig = Figure(figsize=(8.27, 11.69))
ax = fig.add_axes((0.1, 0.55, 0.8, 0.35))

# One line per column, plus a dashed limit line
ax.plot(daily.index, daily["sys"], marker="o", label="SYS")
ax.plot(daily.index, daily["dia"], marker="s", label="DIA")
ax.axhline(135, color="grey", linestyle="--", linewidth=0.8, label="limit 135/85")
ax.axhline(85, color="grey", linestyle="--", linewidth=0.8)

# Fixed scale and readable dates
ax.set_ylim(60, 180)
ax.set_ylabel("mmHg")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m."))
ax.grid(axis="y", linestyle="--")
ax.legend(loc="upper right")
ax.set_title("Daily average blood pressure")

with PdfPages("chart.pdf") as pdf:
    pdf.savefig(fig)
```

Other chart types **bp** uses work the same way on an `Axes`:

- `ax.bar(x, heights, bottom=...)`: bars that start at `bottom` instead of 0, used for the monthly DIA–SYS bars.
- `ax.fill_between(x, low, high, alpha=0.2)`: a shaded band, used for the percentile 25–75 band.
- `ax.annotate(text, (x, y), xytext=(0, 3), textcoords="offset points")`: a value label next to a point.

### Example: a basic table

`ax.table()` draws a table into an `Axes`. Cell colors come from a **colormap**, which maps a number between 0 and 1 to a color.

```python
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

rows = [
    ["01.12.2026", 2, 140, 87],
    ["02.12.2026", 1, 131, 82],
    ["03.12.2026", 3, 152, 95],
]
cmap = LinearSegmentedColormap.from_list("bp", ["#e5f5e0", "#fee391", "#e34a33"])

# Map SYS 110-160 mmHg to 0-1 for the SYS cell color
fills = [["white"] * 2 + [cmap((sys - 110) / 50), "white"] for _, _, sys, _ in rows]

fig = Figure(figsize=(8.27, 11.69))
ax = fig.add_axes((0.1, 0.7, 0.5, 0.2))
ax.axis("off")

table = ax.table(
    cellText=rows,
    cellColours=fills,
    colLabels=["Date", "Count", "SYS", "DIA"],
    cellLoc="right",
    bbox=[0, 0, 1, 1],
)
table.auto_set_font_size(False)
table.set_fontsize(8)

# Style single cells by (row, column); row 0 is the header
for (r, c), cell in table.get_celld().items():
    cell.set_linewidth(0.3)
    if r == 0:
        cell.set_facecolor("#dbe5f1")
        cell.set_text_props(weight="bold", ha="center")

with PdfPages("table.pdf") as pdf:
    pdf.savefig(fig)
```

> [!note]
> `bbox=[left, bottom, width, height]` stretches the table over the given part of the `Axes`. **bp** sets the height from the number of rows, so every row has the same height however long the table is.

### Example: a multi-page report

A report combines text, tables and charts on one `Figure` per page. All positions are fractions of the page.

```python
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure

A4 = (8.27, 11.69)

with PdfPages("report.pdf", metadata={"Title": "Blood pressure"}) as pdf:
    # 1. First page: title, chart on the right, table on the left
    fig = Figure(figsize=A4)
    fig.text(0.95, 0.95, "Daily blood pressure", ha="right", fontsize=14, weight="bold")

    chart = fig.add_axes((0.47, 0.5, 0.48, 0.35))
    chart.plot([1, 2, 3], [140, 131, 136], marker="o")
    chart.set_ylim(60, 180)

    table = fig.add_axes((0.05, 0.05, 0.35, 0.85))
    table.axis("off")
    table.table(
        cellText=[["01.12.2026", 140]], colLabels=["Date", "SYS"], loc="upper center"
    )

    fig.text(0.95, 0.02, "page 1/2", ha="right", fontsize=6, color="gray")
    pdf.savefig(fig)

    # 2. Next page: continue the table
    fig = Figure(figsize=A4)
    fig.text(0.95, 0.02, "page 2/2", ha="right", fontsize=6, color="gray")
    pdf.savefig(fig)
```
