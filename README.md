# QuantAnalyst

A Windows app that makes survey and spreadsheet analysis easy for everyone. Open a data file, click the questions you care about, and get clean frequency tables and crosstabs, the right statistical test for each table, and a plain-English explanation of what the numbers show. Export everything to a formatted Excel workbook. It works fully offline: your data never leaves your computer.

![QuantAnalyst showing a crosstab with its explanation and a chi-square test](docs/screenshot.png)

## Download

**[Download the latest installer](https://github.com/RanaRedoan/QuantAnalyst/releases/latest)**: open the page and click `QuantAnalyst-Setup-….exe` under *Assets*. No admin rights needed.

## What it does

- **Opens common data files**: Excel (`.xlsx`, `.xls`), CSV and text, Stata (`.dta`), SPSS (`.sav`, `.zsav`, `.por`), SAS (`.sas7bdat`, `.xpt`), JSON and OpenDocument. Variable labels and value labels (such as 1 = Male) are read automatically, and you choose the sheet when a workbook has several.
- **Data browser** like Stata's browse window, with a switch between labels and codes, a searchable variable list, and a details panel for each variable.
- **Frequency tables in one click**: click a question to see counts, percentages and a small bar for each answer.
- **Crosstabs**: put questions in Rows and Columns. Several column variables can sit side by side (sex, then urban/rural) or be nested (sex within each district). Show N and %, N only or % only, as column, row or total percentages, with optional shading to spot patterns.
- **Multiple-response questions** (select all that apply) are detected and shown in one table.
- **Many tables at once**: every question in Rows gets its own table, all split the same way.
- **Numbers get averages**: numeric variables such as age or income show N, mean, standard deviation, median, minimum and maximum, for everyone and for each group.
- **Suggested statistical tests**, picked from the kind of variables: chi-square (or Fisher's exact test for small 2×2 tables), t-test, ANOVA, Mann-Whitney, Kruskal-Wallis, correlation, and a goodness-of-fit test. Each comes with its effect size.
- **Plain-language explanations** under every table and test, for example "Owns a smartphone and Area of residence are related: the differences you see in the table are unlikely to be due to chance alone."
- **Survey weights**: pick a weight variable and all tables are weighted.
- **Excel export** with one sheet per table (and a linked contents sheet) or all tables on one sheet, including the explanations and any tests you ran.
- **Updates itself**: shows when a new version is out and installs it in one click.
- **A built-in sample survey**, so new users can try every feature straight away.

## Privacy

Everything runs on your own computer. QuantAnalyst does not need the internet and does not send your data anywhere.

## For developers

Run from source, run the tests and build the installer: see [docs/DEVELOPING.md](docs/DEVELOPING.md).

## License

MIT, see [LICENSE](LICENSE). The Inter font is under the SIL Open Font License (`quantanalyst/web/fonts/OFL.txt`).
