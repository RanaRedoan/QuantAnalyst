"""Writing tables, test results and their readings to a formatted Excel workbook."""
from __future__ import annotations

import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .interpret import pval

INK = "1F2933"
MUTED = "6B7280"
ACCENT = "0F766E"
HEAD_FILL = PatternFill("solid", fgColor="F1F5F4")
TOTAL_FILL = PatternFill("solid", fgColor="FAFAF9")
THIN = Side(style="thin", color="D6D3D1")
STRONG = Side(style="thin", color="57534E")

PCT_NAMES = {"c": "Column %", "r": "Row %", "t": "Total %"}


_NUMBER = __import__("re").compile(r"-?\d{1,15}(\.\d+)?")


def _label_value(text):
    """Category labels that are plain numbers (codes 1, 2, 3 without value labels) are written as numbers,
    so Excel doesn't flag them as "number stored as text"."""
    if isinstance(text, str) and _NUMBER.fullmatch(text.strip()):
        s = text.strip()
        v = float(s) if "." in s else int(s)
        if str(v) == s:  # keeps "007" or "1.50" as written
            return v
    return text


def write(target, tables: list[dict], display: str = "both", pct: str = "c",
          layout: str = "sheets", dataset_name: str = "", decimals: int = 1):
    """target: a path or a binary file object. display: both | n | pct. pct: c | r | t.
    layout: sheets (one table per sheet, plus a contents sheet) or single (all on one sheet)."""
    wb = Workbook()
    contents = wb.active
    contents.title = "Contents"
    _contents_header(contents, dataset_name, display, pct)
    used = {"Contents"}
    if layout == "single":
        ws = wb.create_sheet("Tables")
        row = 1
        for i, t in enumerate(tables, start=1):
            start = row
            row = write_table(ws, t, row, i, display, pct, decimals) + 2
            _contents_line(contents, i, t, f"'Tables'!A{start}")
        _fit_columns(ws)
    else:
        for i, t in enumerate(tables, start=1):
            name = _sheet_name(f"T{i} {t.get('title', '')}", used)
            ws = wb.create_sheet(name)
            write_table(ws, t, 1, i, display, pct, decimals)
            _fit_columns(ws)
            _contents_line(contents, i, t, f"'{name}'!A1")
    _print_setup(contents)
    contents.page_setup.orientation = "portrait"
    contents.column_dimensions["A"].width = 6
    contents.column_dimensions["B"].width = max([48] + [min(len(t.get("title", "")) + 4, 90) for t in tables])
    contents.column_dimensions["C"].width = max([40] + [min(len(t.get("subtitle", "")) + 4, 70) for t in tables])
    wb.save(target)


def _contents_header(ws, dataset_name, display, pct):
    """The first page: a centred title block over the list of tables."""
    shown = {"both": f"Counts and {PCT_NAMES[pct].lower()}", "n": "Counts",
             "pct": PCT_NAMES[pct]}[display]
    lines = [("QuantAnalyst tables", Font(size=14, bold=True, color=INK))]
    if dataset_name:
        lines.append((f"Data: {dataset_name}", Font(color=INK)))
    lines.append((f"Shows: {shown}", Font(color=INK)))
    lines.append((f"Made {datetime.now():%d %B %Y, %H:%M}", Font(color=MUTED)))
    for r, (text, font) in enumerate(lines, start=1):
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        c = ws.cell(r, 1, text)
        c.font = font
        c.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24
    r = len(lines) + 2
    for col, text in enumerate(("#", "Table", "Details"), start=1):
        c = ws.cell(r, col, text)
        c.font = Font(bold=True, color=INK)
        c.border = Border(bottom=STRONG)
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = ws.cell(r + 1, 1)
    ws._qa_next = r + 1  # type: ignore[attr-defined]


def _contents_line(ws, i, t, ref):
    r = ws._qa_next  # type: ignore[attr-defined]
    ws.cell(r, 1, i).font = Font(color=MUTED)
    ws.cell(r, 1).alignment = Alignment(horizontal="right")
    c = ws.cell(r, 2, t.get("title", ""))
    c.hyperlink = f"#{ref}"
    c.font = Font(color=ACCENT, underline="single")
    ws.cell(r, 3, t.get("subtitle", "")).font = Font(color=MUTED)
    ws._qa_next = r + 1  # type: ignore[attr-defined]


def write_table(ws, t: dict, row: int, number: int, display: str, pct: str, decimals: int) -> int:
    """Write one table starting at `row`; returns the last row used."""
    start_row = row
    ws.cell(row, 1, f"Table {number}. {t.get('title', '')}").font = Font(size=13, bold=True, color=INK)
    row += 1
    if t.get("subtitle"):
        ws.cell(row, 1, t["subtitle"]).font = Font(color=MUTED, italic=True)
        row += 1
    if t.get("kind") == "error":
        ws.cell(row, 1, t.get("message", "")).font = Font(color="B91C1C")
        return row
    row += 1
    if t.get("chart") and t.get("export_chart") and not t.get("export_table", True):
        # chart only: the chart where the table would be, then the reading and tests below it
        try:
            row = add_chart(ws, t["chart"], row, 1)
        except Exception:  # noqa: BLE001
            pass
        for note in t.get("notes", []):
            ws.cell(row, 1, note).font = Font(color=MUTED, italic=True, size=9)
            row += 1
        return _reading_and_tests(ws, t, row) - 1
    counts = t["value_type"] == "counts"
    per_leaf = 2 if counts and display == "both" else 1
    n_leaves = len(t["groups"])
    last_col = 1 + n_leaves * per_leaf
    pct_fmt = "0." + "0" * decimals + "%" if decimals else "0%"
    num_fmt = "#,##0" if not t.get("weighted") else "#,##0.0"

    # header: the same look for every table, a "Total" banner (or the column variable) over N | %
    header = t["header"]
    first_header_row = row
    if not t.get("col_vars"):
        if last_col > 2:
            ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=last_col)
        c = ws.cell(row, 2, "Total")
        c.font = Font(bold=True, color=INK)
        c.alignment = Alignment(horizontal="center", vertical="center")
        row += 1
        if counts:
            subs = ["N", "%"] if display == "both" else ["N" if display == "n" else "%"]
        else:
            subs = [cell["text"] or "Value" for cell in header[-1][1:]]
        for k, text in enumerate(subs[: last_col - 1]):
            c = ws.cell(row, 2 + k, text)
            c.font = Font(bold=True, color=MUTED)
            c.alignment = Alignment(horizontal="center", wrap_text=True)
        row += 1
    else:
        for level, cells in enumerate(header):
            if not any(c["text"] for c in cells):
                continue
            col = 2
            for cell in cells[1:]:
                span = cell["span"] * per_leaf
                c = ws.cell(row, col, _label_value(cell["text"]))
                c.font = Font(bold=True, color=INK if not cell.get("var") else ACCENT)
                c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                if span > 1:
                    ws.merge_cells(start_row=row, start_column=col, end_row=row, end_column=col + span - 1)
                col += span
            row += 1
        if counts and display == "both":
            for j in range(n_leaves):
                ws.cell(row, 2 + 2 * j, "N").font = Font(bold=True, color=MUTED)
                ws.cell(row, 3 + 2 * j, "%").font = Font(bold=True, color=MUTED)
                for k in (2 + 2 * j, 3 + 2 * j):
                    ws.cell(row, k).alignment = Alignment(horizontal="center")
            row += 1
    stub = ws.cell(row - 1, 1, t.get("stub", ""))
    stub.font = Font(bold=True, color=INK)
    stub.alignment = Alignment(vertical="bottom", wrap_text=True)
    for r in range(first_header_row, row):
        for c in range(1, last_col + 1):
            ws.cell(r, c).fill = HEAD_FILL
    for c in range(1, last_col + 1):
        ws.cell(first_header_row, c).border = Border(top=STRONG)
        ws.cell(row - 1, c).border = Border(bottom=STRONG)

    # body
    for r in t["rows"]:
        is_total = r["type"] == "total"
        label = ws.cell(row, 1, _label_value(r["label"]))
        label.font = Font(bold=is_total, color=MUTED if r["type"] == "missing" else INK,
                          italic=r["type"] == "missing")
        label.alignment = Alignment(horizontal="left")
        col = 2
        for cell in r["cells"]:
            if counts:
                vals = []
                if display in ("both", "n"):
                    vals.append((cell["n"], num_fmt))
                if display in ("both", "pct"):
                    p = cell.get(pct)
                    vals.append((None if p is None else round(p / 100.0, 8), pct_fmt))
                for v, fmt in vals:
                    c = ws.cell(row, col, v)
                    c.number_format = fmt
                    c.font = Font(bold=is_total, color=INK)
                    col += 1
            else:
                v = cell.get("value")
                c = ws.cell(row, col, v)
                c.number_format = _stat_format(r, t, col - 2, v, decimals)
                c.font = Font(bold=is_total, color=INK)
                col += 1
        if is_total:
            for c in range(1, last_col + 1):
                ws.cell(row, c).border = Border(top=THIN, bottom=STRONG)
                ws.cell(row, c).fill = TOTAL_FILL
        row += 1
    if t["rows"] and t["rows"][-1]["type"] != "total":
        for c in range(1, last_col + 1):
            ws.cell(row - 1, c).border = Border(bottom=STRONG)

    # notes, reading, tests
    for note in t.get("notes", []):
        ws.cell(row, 1, note).font = Font(color=MUTED, italic=True, size=9)
        row += 1
    row = _reading_and_tests(ws, t, row)
    if t.get("chart") and t.get("export_chart", True):
        try:
            row = max(row, add_chart(ws, t["chart"], start_row, last_col + 2))
        except Exception:  # noqa: BLE001 — never lose the tables over a chart
            pass
    return row - 1


def _reading_and_tests(ws, t: dict, row: int) -> int:
    if t.get("interpretation") and t.get("export_reading", True):
        row += 1
        ws.cell(row, 1, "What this shows").font = Font(bold=True, color=ACCENT)
        row += 1
        for s in t["interpretation"]:
            ws.cell(row, 1, f"• {s}").font = Font(color=INK)
            row += 1
    for res in (t.get("test_results", []) or []) if t.get("export_tests", True) else []:
        row += 1
        ws.cell(row, 1, res.get("name", "Test")).font = Font(bold=True, color=ACCENT)
        row += 1
        ws.cell(row, 1, test_line(res)).font = Font(color=MUTED)
        row += 1
        for s in res.get("interpretation", []):
            ws.cell(row, 1, f"• {s}").font = Font(color=INK)
            row += 1
        for w in res.get("warnings", []):
            ws.cell(row, 1, f"Note: {w}").font = Font(color="B45309", italic=True, size=9)
            row += 1
    return row


PALETTE = ["257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17", "6A4CE2", "EC4647"]


def add_chart(ws, spec: dict, top: int, left: int) -> int:
    """A native Excel chart next to the table, drawn from a small data block beside it.
    Returns the first row below the chart, so tables on one sheet never run under it."""
    from openpyxl.chart import BarChart, Reference

    cats, series = spec["categories"], spec["series"]
    data_col = left + 11  # the chart covers about ten columns; its numbers sit just right of it
    ws.cell(top, data_col, "Chart data").font = Font(bold=True, color=MUTED, size=9)
    ws.cell(top + 1, data_col, spec.get("measure", "")).font = Font(color=MUTED, size=9)
    for k, sr in enumerate(series, start=1):
        ws.cell(top + 1, data_col + k, sr["name"]).font = Font(color=MUTED, size=9)
    for i, cat in enumerate(cats, start=2):
        ws.cell(top + i, data_col, _label_value(cat)).font = Font(color=MUTED, size=9)
        for k, sr in enumerate(series, start=1):
            v = sr["values"][i - 2]
            c = ws.cell(top + i, data_col + k, None if v is None else round(float(v), 4))
            c.number_format = "0.0" if spec.get("unit") == "%" else "#,##0.00"
            c.font = Font(color=MUTED, size=9)
    kind = spec["type"]
    ch = BarChart()
    ch.type = "col" if kind == "hist" else "bar"
    if kind == "stacked":
        ch.grouping = "percentStacked"
        ch.overlap = 100
    ch.gapWidth = 5 if kind == "hist" else 60
    ch.title = spec.get("title", "")
    ch.y_axis.title = spec.get("measure", "")
    ch.y_axis.majorGridlines = None if kind == "stacked" else ch.y_axis.majorGridlines
    ch.legend = None if len(series) < 2 else ch.legend
    if ch.legend is not None:
        ch.legend.position = "b"
    data = Reference(ws, min_col=data_col + 1, max_col=data_col + len(series), min_row=top + 1,
                     max_row=top + 1 + len(cats))
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=data_col, min_row=top + 2, max_row=top + 1 + len(cats)))
    if ch.type == "bar":
        ch.x_axis.scaling.orientation = "maxMin"  # first category on top, like the table
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    for k, sr in enumerate(ch.series):
        color = PALETTE[k % len(PALETTE)]
        sr.graphicalProperties.solidFill = color
        sr.graphicalProperties.line.solidFill = color
    rows_tall = max(14, min(32, 4 + len(cats) * (len(series) if kind == "grouped" else 1)))
    ch.height = rows_tall * 0.53
    ch.width = 17
    ws.add_chart(ch, ws.cell(top, left).coordinate)
    return top + rows_tall + 1


def test_line(res: dict) -> str:
    parts = []
    if res.get("statistic") is not None and res.get("statistic_label"):
        parts.append(f"{res['statistic_label']} = {res['statistic']:.3f}")
    if res.get("df") not in (None, ""):
        parts.append(f"df = {res['df']}")
    parts.append(pval(res.get("p")))
    if res.get("effect") is not None and res.get("effect_label") and res.get("effect_label") != res.get("statistic_label"):
        parts.append(f"{res['effect_label']} = {res['effect']:.3f}")
    if res.get("spearman") is not None:
        parts.append(f"Spearman ρ = {res['spearman']:.3f} ({pval(res.get('spearman_p'))})")
    parts.append(f"N = {res.get('n', '')}")
    return "   ·   ".join(parts)


def _stat_format(row: dict, t: dict, j: int, v, decimals: int = 1) -> str:
    key = row.get("stat")
    if key is None and t.get("stat_columns"):
        cols = t["stat_columns"]
        key = cols[j % len(cols)]
    if key == "n":
        return "#,##0" if not t.get("weighted") else "#,##0.0"
    if key in ("r", "rho"):
        return "0.000"
    if key == "pct":  # same decimals as the % in frequency tables
        return ("0." + "0" * decimals if decimals else "0") + '"%"'
    return "#,##0.00"


def _print_setup(ws):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 100  # every export opens at the same, readable size


def _fit_columns(ws):
    _print_setup(ws)
    widths: dict[int, int] = {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is None or c.coordinate in ws.merged_cells:
                continue
            v = c.value
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                text = str(v)
            else:  # as shown, e.g. 1,201.14 or 95.5%, not 1201.142857142857
                text = f"{v:,.2f}" if isinstance(v, float) else f"{v:,}"
            if c.column == 1 and (text.startswith("•") or text.startswith("Note:") or
                                  text.startswith("Table ") or len(text) > 60):
                continue  # long sentences may run across; don't widen the label column for them
            widths[c.column] = max(widths.get(c.column, 0), min(len(text), 60))
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(10, w + 2) if col > 1 else max(18, w + 2)


def _sheet_name(text: str, used: set) -> str:
    name = re.sub(r"[\[\]\*\?/\\:]", "", text).strip()[:31] or "Table"
    base, k = name, 2
    while name in used:
        suffix = f" ({k})"
        name = base[: 31 - len(suffix)] + suffix
        k += 1
    used.add(name)
    return name
