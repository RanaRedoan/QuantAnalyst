# QuantAnalyst

A Windows app that makes data analysis easy for everyone, for any dataset: surveys, monitoring data, administrative records, spreadsheets. Open a data file, click the variables you care about, and get clean frequency tables and crosstabs, the right statistical test for each table, and a plain-English explanation of what the numbers show. Export everything to a formatted Excel workbook. It works fully offline: your data never leaves your computer.

![QuantAnalyst showing a nested crosstab with its chart, explanation and a chi-square test](docs/screenshot.png)

## Download

**[Download the latest installer](https://github.com/RanaRedoan/QuantAnalyst/releases/latest)**: open the page and click `QuantAnalyst-Setup-….exe` under *Assets*. No admin rights needed.

## What it does

- **Opens common data files**: Excel (`.xlsx`, `.xls`), CSV and text, Stata (`.dta`), SPSS (`.sav`, `.zsav`, `.por`), SAS (`.sas7bdat`, `.xpt`), JSON and OpenDocument. Variable labels and value labels (such as 1 = Male) are read automatically, and you choose the sheet when a workbook has several.
- **A desktop-style workspace**: menu bar (File, Edit, View, Data, Statistics, Graphics, Window, Help), toolbar, a Name | Label variable list, a data editor like Stata's browse window (labels or codes) and a properties pane for each variable.
- **Light and dark themes**, adjustable text size, and keyboard shortcuts (Ctrl+O, Ctrl+S, Ctrl+E, Ctrl+1/2, Ctrl+=/-).
- **Frequency tables in one click**: click a question to see counts, percentages and a small bar for each answer.
- **Crosstabs**: put questions in Rows and Columns. Several column variables can sit side by side or be nested, in the order you put them (the first is the outer one). Show N and %, N only or % only, as column, row or total percentages, with optional shading to spot patterns.
- **Multiple-response questions** (select all that apply), laid out like Stata's mrtab. You choose the variables: tick them in the list (or filter by the question's stem and tick all shown) and combine them, or split one variable that holds codes such as "1 3 5".
- **Charts suggested from the data**, opened with each table's Chart button: a donut or pie for a few answers, columns or a line for numbers and ranges, 100% stacked bars for crosstabs, a histogram for numbers. Each chart has a type picker (bar, column, stacked, pie, donut, line), and Excel uses the same type.
- **Many tables at once**: every question in Rows gets its own table, all split the same way.
- **Numbers your way**: a numeric variable such as household size can be shown as a full table, as a summary (N, mean, standard deviation, median, mode, minimum, maximum) for everyone and for each group, or in your own labelled ranges such as "1 to 4 members".
- **Suggested statistical tests**, picked from the kind of variables: chi-square (or Fisher's exact test for small 2×2 tables), t-test, ANOVA, Mann-Whitney, Kruskal-Wallis, correlation, and a goodness-of-fit test. Each comes with its effect size, and an (i) button shows how it was worked out, step by step, with the table's own numbers. Multiple-response questions get Cochran's Q, a chi-square test for each option by group (Holm-adjusted, with the options that differ marked * in the table) and a comparison of how many answers people chose.
- **Regression without the jargon** (Statistics › Regression): pick an outcome and the variables that may explain it. A number gets a linear regression, a yes/no answer (or one answer against the rest) a logistic regression with odds ratios, and a multiple-response question a model of how many answers were chosen. Categories are compared with a reference group, and the result comes with 95% confidence intervals, model fit, cautions and a plain-English reading. It exports to Excel like any table.
- **Settings for all tables, or one**: Show (N and %, N, %), Percent of, Missing and Columns at the top apply to every table; any table can choose its own on its card.
- **Plain-language explanations** under every table and test, for example "Owns a smartphone and Area of residence are related: the differences you see in the table are unlikely to be due to chance alone."
- **Edit the data**: change a value by double-clicking it, rename variables, edit variable and value labels, and delete variables or rows (selected ones, or every row where a condition is true). Everything can be undone and redone.
- **New variables**: write a formula (`income / hh_size`, `age >= 18 & sex == "Female"`, `rowsum(q8_*)`, `year(interview_date)`, …) with a live preview and plain-language messages when something is wrong; give different values to different rows with If / else (age groups and the like); or Recode old values into new ones (`18/24 → 1 "18 to 24"`), into the same or a new variable.
- **A log of every change**, written like Stata commands with the time (`rename q1 age`, `generate adult = age >= 18`). Save it as a .log file, or keep it in the project.
- **Save the changed data** as Stata (.dta), SPSS (.sav), Excel or CSV, with variable and value labels where the format has them. Saving never replaces the file you opened unless you confirm it.
- **Weights**: pick a weight variable and all tables are weighted.
- **Excel export** with one sheet per table (and a linked contents sheet) or all tables on one sheet. For each table choose the table, its chart (a native, editable Excel chart with no border) or both; explanations and test results have their own "Include in export" box.
- **Projects (.qap)**: save your work and open it later to carry on from the same place: the data file, your changes to it, tables, tests, multiple-response sets, weight and settings. Double-click a .qap file to open it.
- **Updates itself**: shows when a new version is out and installs it in one click.
- **Built-in sample data**, so new users can try every feature straight away.

## Privacy

Everything runs on your own computer. QuantAnalyst does not need the internet and does not send your data anywhere.

## For developers

Run from source, run the tests and build the installer: see [docs/DEVELOPING.md](docs/DEVELOPING.md).

## License

MIT, see [LICENSE](LICENSE). The bundled Inter font (used where Segoe UI is not available) is under the SIL Open Font License (`quantanalyst/web/fonts/OFL.txt`).
