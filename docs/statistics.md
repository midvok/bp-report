# Blood Pressure Statistics

This document explains how **bp** turns single readings into the numbers in the reports: which formula is used where, and why. All calculations live in `stats.py`, except for the cleaning rules in `data.py` and the display rules in `report.py`.

Less common math symbols are explained in the [Math glossary](#math-glossary).

## Data cleaning

### Plausibility checks

A reading is kept only if all its values lie in a plausible range and SYS is above DIA:

| Value | Plausible range |
| :---- | :-------------- |
| SYS   | 60–300 mmHg     |
| DIA   | 30–200 mmHg     |
| Pulse | 30–250 bpm      |

$$
\text{valid} = (60 \le \text{SYS} \le 300) \land (30 \le \text{DIA} \le 200) \land (\text{SYS} > \text{DIA})
$$

The ranges are **_deliberately wide_**. They are not a medical judgment, they only catch typos, such as a missing digit in a hand-typed row of the old Excel workbook. A missing pulse is allowed; a pulse outside its range rejects the reading. Rejected readings are listed by `bp import`, never dropped silently.

### Duplicate readings

A reading is identified by its **date, time, SYS and DIA**. Overlapping exports therefore count each reading only once. See [Data format](data-format.md) for which copy wins.

## Averages

### Daily average

The daily average is the mean of all readings $x_1, \dots, x_n$ of one day $d$, separately for SYS and DIA:

$$
\bar{x}_d = \frac{1}{n_d} \sum_{i=1}^{n_d} x_i
$$

**Why**: Single readings vary a lot, even minutes apart. The **ESH** guidelines recommend two readings in the morning and two in the evening and judging their average, not any single value.

### Average of daily averages

Every figure for a longer period (the report summary, months, quarters, years) is the mean of the daily averages of its $D$ measured days:

$$
\bar{x}_{\text{period}} = \frac{1}{D} \sum_{d=1}^{D} \bar{x}_d
$$

**Why**: Every day **_counts once_**, however many readings it has. Otherwise days with extra readings would weigh more, and those are often the days with high values, when a reading is repeated to check it.

The daily averages are kept at **_full precision_** in this step; rounding happens only when values are printed (see [Rounding half up](#rounding-half-up)).

| Day     | Readings      | Daily average |
| :------ | :------------ | :------------ |
| Monday  | 150, 145, 140 | 145           |
| Tuesday | 125           | 125           |

- **Mean of all readings**: (150 + 145 + 140 + 125) / 4 = **140**
- **Mean of daily averages**: (145 + 125) / 2 = **135**

### Calendar periods

Months, quarters and years use the same mean of daily averages, grouped by calendar period. Periods without readings are kept as **empty rows**, so the charts show a gap instead of joining distant values with a straight line.

In the monthly report's monthly chart, each bar spans from the monthly DIA average to the monthly SYS average. The bar shows the two averages, **_not their spread_**; its length is the average pulse pressure (SYS − DIA). Sparse months below 25 % coverage are dimmed with a dashed border, matching the quarterly range bars in `bp report -Y` (which also show the measured-day count inside each bar).

### Rolling average

The daily chart in `bp report` overlays a **centered rolling average** on top of the faint daily averages so short-term drift stands out from day-to-day noise. The window length $W$ adapts to the report span: **7 calendar days** for periods up to 4 months, and **14 calendar days** for longer periods.

For each calendar day $d$, the rolling average $\hat{x}_d$ is the mean of the daily averages $\bar{x}_t$ of all measured days $t \in M$ that fall inside the centered window $W_d$:

$$
W_d = \left\{\, t \in M : d - \left\lfloor \frac{W - 1}{2} \right\rfloor \le t \le d + \left\lfloor \frac{W}{2} \right\rfloor \,\right\}, \qquad \hat{x}_d = \frac{1}{|W_d|} \sum_{t \in W_d} \bar{x}_t
$$

Because it averages daily averages, **_each measured day still counts once_** regardless of how many readings were taken that day. In **pandas**, the daily averages are reindexed onto every calendar day and smoothed with `DataFrame.rolling(f"{window}D", min_periods=1, center=True).mean()`.

- **Centered window (`center=True`)**: a 7-day window spans $[d - 3,\ d + 3]$ and a 14-day window spans $[d - 6,\ d + 7]$, so peaks and dips line up with their actual dates instead of lagging behind by half a window like a trailing average.
- **Edges (`min_periods=1`)**: partial windows are averaged whenever at least one measured day falls inside them, so the line starts and ends right at the data edges instead of leaving blank lead-in and lead-out gaps (edge points therefore average fewer days than interior points).
- **Gap breaks**: `bp report` splits readings into segments wherever consecutive measured days are more than **5 days** apart (7-day window) or **8 days** apart (14-day window), so the curve **_never bridges long gaps_** such as holidays. Short or sparse segments (shorter than $2W$ calendar days, fewer than $W$ measured days, or below 35 % measured-day coverage) are drawn as markers with faint connecting lines instead of a rolling average.

The long-term chart in `bp report -Y` uses the same centered rolling calculation with longer windows: **30 calendar days** for spans up to 550 days (~18 months) and **90 calendar days** for longer spans, breaking across unmeasured gaps longer than **21** or **45 days** respectively. To keep multi-year vector PDFs compact without losing visual detail, `bp report -Y` plots every 7th day along with exact start/end dates and gap boundaries (an optional two-pass smoothing flag tapers the boxcar edges when enabled in code).

## Spread

### Percentile 25–75 band

The trend report chart shows how much the daily averages vary within each rolling window by the 25th and 75th **percentile** ($Q_1$ and $Q_3$), and the monthly and yearly summary tables report the same percentiles per calendar period. Half of the measured days lie between them: the **interquartile range**.

The **pandas** package computes a percentile $p$ of the sorted daily averages $x_0 \le x_1 \le \dots \le x_{D-1}$ by linear interpolation:

$$
h = (D - 1)\,p, \qquad Q_p = x_{\lfloor h \rfloor} + \left(h - \lfloor h \rfloor\right)\left(x_{\lfloor h \rfloor + 1} - x_{\lfloor h \rfloor}\right)
$$

**Why percentiles instead of other measures**:

- **Minimum and maximum**: one unusual day (illness, a bad night) would set the whole range.
- **Standard deviation**: assumes values spread evenly around the mean. Blood pressure has occasional high days, which stretch it, and "±8 mmHg" is harder to explain than a range.
- **Percentiles**: robust against single outliers and easy to read: "half of the days were between 128 and 141".

## Limits

### Home limit 135/85 mmHg

The dashed lines in all charts and the middle of the color scale are the hypertension limits for **home measurement** from the **ESH** guidelines:

| Setting               | Hypertension from |
| :-------------------- | :---------------- |
| Home measurement      | ≥ 135/85 mmHg     |
| Office (doctor) visit | ≥ 140/90 mmHg     |

**Why the home limit**: Readings at home are lower on average than at the doctor's office, where stress raises them (the **white coat effect**). All readings in **bp** are home readings, so the office limit would be too lenient.

### Share of high days

The trend table shows the share of measured days whose average reaches the limit, separately for SYS and DIA:

$$
\text{high}_{\text{SYS}} = \frac{\left|\{\, d : \bar{x}_d^{\text{SYS}} \ge 135 \,\}\right|}{D}
$$

**Why**: An average can hide how often the pressure is high. A year with an average of 132 can have 10 % or 40 % of its days above 135, and the second is the more worrying one. The comparison uses $\ge$ because the guidelines define hypertension as "135 or more".

## Year-over-year change

The trend table compares each year with the **previous year that has data**:

$$
\Delta_y = \bar{x}_y - \bar{x}_{y'}
$$

where $y'$ is the latest earlier year with at least one measured day. Years without readings are skipped, so a gap year doesn't turn the change into an empty cell.

Years with **fewer than 30 measured days** are printed in grey. Their averages depend on a few days and may not represent the whole year. The threshold of 30 is a practical choice, **_not a guideline value_**.

## Display rules

### Rounding half up

Whole-number values in the tables and chart labels are rounded **half up**, as in Excel:

$$
\operatorname{round}(x) = \lfloor x + 0.5 \rfloor
$$

**Why**: Python's built-in `round()` rounds halves to the nearest **even** number (`round(134.5)` is 134, `round(135.5)` is 136). That avoids bias in large sums, but makes **bp** disagree with the old Excel reports, where 134.5 shows as 135.

> [!important]
> Rounding is **_for display only_**. All calculations, chart points and cell colors use the full-precision values.

Rounding half up is used in:

- **Daily table**: the SYS and DIA averages in the monthly report.
- **Monthly chart**: the value labels at the ends of each bar.
- **Trend table**: the percentile 25–75 ranges.

Averages with one decimal (the period summary, the yearly averages and the changes) use Python's standard formatting instead.

### Fixed color scale

The SYS and DIA cells in the tables are shaded from pale green to deep red. A value $v$ is mapped to a level between 0 and 1 on a **fixed mmHg range** and clamped at its ends:

$$
\text{level} = \min\left(\max\left(\frac{v - \text{low}}{\text{high} - \text{low}},\ 0\right),\ 1\right)
$$

| Table                 | SYS range | DIA range |
| :-------------------- | :-------- | :-------- |
| Daily (monthly report) | 110–160   | 70–100    |
| Yearly (trend report) | 120–150   | 75–95     |

**Why**:

- **Fixed, not relative**: a color always means the same pressure, so two reports can be compared at a glance. A scale stretched to each period's minimum and maximum would color a good period as red as a bad one.
- **Limit in the middle**: both ranges are centered on 135/85, so values below the limit stay green to yellow.
- **Narrower yearly range**: yearly averages vary far less than single days and would all look the same on the daily range.

### Text color by luminance

Dark cells get white text. The brightness of the cell color is its **luma**, a weighted sum of its red, green and blue parts (each 0–1, ITU-R BT.601 weights):

$$
L = 0.299\,R + 0.587\,G + 0.114\,B
$$

The text is white if $L < 0.45$, otherwise black. **Why the weights**: the eye is far more sensitive to green than to blue, so a plain average of R, G and B would rate deep red as too light.

### Terminal level colors

In `bp stats`, the SYS and DIA averages are colored in three levels:

| Level    | SYS     | DIA    | Color  |
| :------- | :------ | :----- | :----- |
| Normal   | < 135   | < 85   | cyan   |
| Elevated | 135–140 | 85–90  | yellow |
| High     | > 140   | > 90   | red    |

**Why these bounds**: yellow starts at the home limit and red above the office limit, so red means "high even by the doctor's standard". The colors are the terminal theme's own cyan, yellow and red. **Why cyan, not green**: on many dark themes green and yellow look alike, while cyan stays clearly apart from both.

> [!note]
> Unlike the PDF cell colors, the levels use the **_rounded_** value, so the color always matches the number shown. Sparse rows stay grey and get no level color.

### Fixed chart scale

All charts use the same y range of **60–180 mmHg**. It is widened only if a value falls outside, keeping 5 mmHg of space around it. **Why**: like the color scale, a fixed scale makes reports comparable; an automatic scale would make a 5 mmHg change look as steep as a 30 mmHg change.

## Math glossary

| Symbol                                                                            | Meaning                                                                   | Example                                                                                       |
| :-------------------------------------------------------------------------------- | :------------------------------------------------------------------------ | :-------------------------------------------------------------------------------------------- |
| **Floor**<br>$\lfloor x \rfloor$                                                  | Round down: the largest whole number not greater than $x$                 | $\lfloor 3.7 \rfloor = 3$, $\lfloor -3.7 \rfloor = -4$                                        |
| **Set&#8209;builder&nbsp;notation**<br>$\lbrace\, d : \text{condition} \,\rbrace$ | The set of all $d$ for which the condition holds; read ":" as "such that" | $\lbrace\, d : \bar{x}_d \ge 135 \,\rbrace$ is the set of days with an average of 135 or more |
| **Cardinality**<br>$\lvert A \rvert$                                              | The number of elements in the set $A$; not an absolute value              | $\lvert \lbrace \text{Mon}, \text{Wed}, \text{Fri} \rbrace \rvert = 3$                        |

## References

### Blood pressure guidelines

- **ESH 2023**: Mancia G et al. [2023 ESH Guidelines for the management of arterial hypertension](https://doi.org/10.1097/HJH.0000000000003480). _Journal of Hypertension_ 41(12): 1874–2071, 2023. Source of the home limit 135/85 mmHg and the office limit 140/90 mmHg.
- **ESH 2021**: Stergiou GS et al. [2021 European Society of Hypertension practice guidelines for office and out-of-office blood pressure measurement](https://doi.org/10.1097/HJH.0000000000002843). _Journal of Hypertension_ 39(7): 1293–1302, 2021. Source of the home measurement routine (two readings in the morning and evening).

### Percentile calculation

- **pandas**: [`Series.quantile`](https://pandas.pydata.org/docs/reference/api/pandas.Series.quantile.html) — the method **bp** uses; `interpolation="linear"` is the default.
- **NumPy**: [`numpy.quantile`](https://numpy.org/doc/stable/reference/generated/numpy.quantile.html) — explains the available methods in more detail; `"linear"` matches pandas.
- **Hyndman & Fan**: [Sample Quantiles in Statistical Packages](https://doi.org/10.1080/00031305.1996.10473566). _The American Statistician_ 50(4): 361–365, 1996. Compares nine percentile definitions; the linear method is their **type 7**.

### Rolling average

- **pandas**: [`DataFrame.rolling`](https://pandas.pydata.org/docs/reference/api/pandas.DataFrame.rolling.html) — the calendar-day rolling window method **bp** uses (`min_periods=1`, `center=True`).
