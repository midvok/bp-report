# Code Guide

This document explains how the **bp** code works: the data flow through the modules, the libraries it uses, and short **pandas** and **matplotlib** examples of the techniques behind the reports.

## Data flow

**bp** works as a pipeline around one file, the master table `bp.csv`. `bp import` writes it, and every other command only reads it:

```text
data/inbox/*.csv, *.xlsx
   │
   │  bp import
   │    data.load_export()     read, normalize, split off implausible rows
   │    data.merge()           add to the master table, drop duplicates
   │    data.drop_manual_duplicates()
   │                           drop manual copies of imported readings
   │    data.backup_master()   daily copy to data/backups/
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

| Module        | Role                                                                  |
| :------------ | :-------------------------------------------------------------------- |
| `cli.py`      | Runs the commands; the only module that prints to the terminal        |
| `cli_args.py` | Command-line options, argument validators and help texts              |
| `console.py`  | Terminal output: dashboard and period tables                          |
| `datadir.py`  | Finds the data folder from `BP_HOME` or the demo folder, names files  |
| `data.py`     | Import, normalization and merging of `bp.csv`                         |
| `stats.py`    | All calculations: daily, monthly, quarterly and yearly figures        |
| `report.py`   | Visit report; also shared drawing helpers (colors, shading, rounding) |
| `trend.py`    | Long-term trend report, reusing the helpers from `report.py`          |

## Libraries used

| Library               | Used for                                                    | Why                                                                                 |
| :-------------------- | :---------------------------------------------------------- | :---------------------------------------------------------------------------------- |
| **pandas**            | Reading CSV/XLSX, cleaning, merging, grouping and averaging | Tables with dates and missing values are its core strength; most steps are one line |
| **matplotlib**        | Charts, tables and the PDF pages                            | Draws charts and tables on one page and writes multi-page PDFs on its own           |
| **openpyxl**          | Reading `.xlsx` files                                       | The engine pandas uses for Excel files; never imported directly                     |
| **python-dotenv**     | Loading `BP_HOME` from `.env` (repo root or user config)    | Keeps the private data path out of the code                                         |
| **platformdirs**      | Finding the user config folder and the demo cache folder    | Knows the config and cache folders of Linux, macOS and Windows                      |
| **tomllib** (stdlib)  | Reading `profile.toml`                                      | Built into Python, no extra dependency                                              |
| **argparse** (stdlib) | Commands and options                                        | Built into Python and enough for four commands                                      |

A dedicated PDF library such as **ReportLab** or **WeasyPrint** would give finer control over text layout, but needs a second tool for the charts. With **matplotlib** the whole page, including the tables, is one figure, and everything is placed in the same coordinates.

## Pandas basics

The examples below show the pandas features **bp** relies on, without the surrounding details. Each example continues with the `df` or `daily` table of the previous one.

### Loading and cleaning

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
