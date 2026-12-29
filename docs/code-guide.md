# Code Guide

This document explains how the **bp** codebase works: the data flow through its modules, the libraries it uses, and short **pandas** and **matplotlib** examples of the techniques behind the reports.

## Data flow

**bp** works as a pipeline around one file, the master table `data/bp.csv`. `bp import` and `bp add` write it (backing it up daily and keeping imported files and `manual.csv` in `data/imported/`); every reporting command only reads it.

![Data flow through bp](diagrams/svg/code-guide-data-flow.svg)

| Module        | Role                                                                                   |
| :------------ | :------------------------------------------------------------------------------------- |
| `cli.py`      | Runs the commands, coordinates the pipeline, and prints summaries and output paths     |
| `cli_args.py` | Command-line options, argument validators, and help texts                              |
| `messages.py` | Styled errors, warnings with hints, and success notes printed to stderr via **Rich**   |
| `datadir.py`  | Resolves `BP_HOME` or the demo cache folder and names every path inside it             |
| `data.py`     | Loading, normalization, plausibility checks, merging, daily backups, and archiving     |
| `stats.py`    | Calculations: daily, monthly, quarterly, and yearly figures, plus half-up rounding     |
| `console.py`  | Terminal tables for `bp stats`: dashboard, daily view, and period views                |
| `export.py`   | Spreadsheet export of `bp stats` views to CSV and XLSX                                 |
| `report_style.py`  | Shared PDF theme dataclasses (page layout, fonts, palette, series, shading)            |
| `report_common.py` | Shared PDF drawing primitives (header, period table, grid, legend, footer, rich text)  |
| `report.py`        | A4 portrait monthly PDF report (overview KPIs, charts, monthly and daily tables)       |
| `report_yearly.py` | A4 portrait long-term yearly PDF report for `bp report -Y` (trend, quarterly, yearly)  |
| `demo.py`     | Deterministic generator for the 8-year synthetic demo dataset (`bp demo` / `--demo`)   |

## Libraries used

| Library               | Used for                                                       | Why                                                                                  |
| :-------------------- | :------------------------------------------------------------- | :----------------------------------------------------------------------------------- |
| **pandas**            | Reading CSV/XLSX, cleaning, merging, grouping, and averaging   | Tables with dates and missing values are its core strength; most steps are one line  |
| **matplotlib**        | Charts, tables, and multi-page PDF output                      | Draws charts and tables on one figure and writes multi-page PDFs on its own          |
| **openpyxl**          | Reading and writing `.xlsx` files                              | The Excel engine for **pandas**; also formats dates, widths, and percents in exports |
| **Rich**              | Terminal tables and styled status messages                     | Clean box tables and 16-color ANSI output that drops colors automatically when piped |
| **NumPy**             | Generating synthetic readings in `demo.py`                     | Fast random distributions, seasonal curves, and array interpolation                  |
| **python-dotenv**     | Loading `BP_HOME` from `.env` (repo root or user config)       | Keeps private data paths out of the code                                             |
| **platformdirs**      | Finding the user config folder and demo cache folder           | Handles Linux, macOS, and Windows paths portably                                     |
| **tomllib** (stdlib)  | Reading `profile.toml`                                         | Built into Python, no extra dependency                                               |
| **argparse** (stdlib) | CLI commands and options                                       | Built into Python and sufficient for five subcommands                                |

A dedicated PDF library such as **ReportLab** or **WeasyPrint** would give finer control over text layout, but needs a second tool for the charts. With **matplotlib** the whole page, including the tables, is one figure, and everything is placed in the same coordinates.

## Pandas basics

The examples below show the **pandas** features **bp** relies on, without the surrounding details. Each example continues with the `df` or `daily` table of the previous one.

### Loading and cleaning

**bp** reads CSV columns as text (`dtype=str`, `encoding="utf-8-sig"`) so stray values can't silently change a column's type, while XLSX files are read via `pd.read_excel()` so Excel date and time cells keep their native types before normalization.

```python
import pandas as pd

# In bp: pd.read_csv(path, dtype=str, encoding="utf-8-sig") or pd.read_excel(...)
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

### Merging without duplicates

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

### Daily averages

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

### Calendar periods and percentiles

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

## Report generation

### How a PDF page is built

**bp** uses three **matplotlib** objects:

- **Figure**: one page. `Figure(figsize=(8.27, 11.69))` is A4 portrait, in inches.
- **Axes**: a rectangle on the page that holds one chart or table. `fig.add_axes((left, bottom, width, height))` places it in fractions of the page (0–1), measured from the bottom-left corner.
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

# One line per column, plus dashed limit lines
ax.plot(daily.index, daily["sys"], marker="o", label="SYS")
ax.plot(daily.index, daily["dia"], marker="s", label="DIA")
ax.axhline(135, color="grey", linestyle="--", linewidth=0.8, label="limit 135/85")
ax.axhline(85, color="grey", linestyle="--", linewidth=0.8)

# Fixed scale and readable dates
ax.set_ylim(60, 180)
ax.set_ylabel("mmHg")
ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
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
    ["2026-12-01", 2, 140, 87],
    ["2026-12-02", 1, 131, 82],
    ["2026-12-03", 3, 152, 95],
]
cmap = LinearSegmentedColormap.from_list("bp", ["#e5f5e0", "#fee391", "#e34a33"])

# Map SYS 110–160 mmHg to 0–1 for the SYS cell color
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
> `bbox=[left, bottom, width, height]` stretches the table over the given part of the `Axes` (in **bp**, `Bbox.from_bounds(...)` is used to satisfy type checks). **bp** computes the height from the number of rows, so every row has the same height however long the table is.

### Example: a multi-page report

A report combines text, tables, and charts on one `Figure` per page. All positions are fractions of the page.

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
        cellText=[["2026-12-01", 140]], colLabels=["Date", "SYS"], loc="upper center"
    )

    fig.text(0.95, 0.02, "page 1/2", ha="right", fontsize=6, color="gray")
    pdf.savefig(fig)

    # 2. Next page: continue the table
    fig = Figure(figsize=A4)
    fig.text(0.95, 0.02, "page 2/2", ha="right", fontsize=6, color="gray")
    pdf.savefig(fig)
```
