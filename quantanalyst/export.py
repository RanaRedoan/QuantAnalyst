"""Writing tables, test results and their readings to a formatted Excel workbook."""
from __future__ import annotations

import math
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
    # a table can have its own Show / Percent of (set on its card); the contents then says so
    mixed = any((t.get("display") or display, t.get("pct") or pct) != (display, pct)
                for t in tables if t.get("value_type") == "counts")
    _contents_header(contents, dataset_name, display, pct, mixed)
    used = {"Contents"}
    # every table sheet keeps column A and row 1 empty as a margin: the table starts in B2
    if layout == "single":
        ws = wb.create_sheet("Tables")
        row = 2
        for i, t in enumerate(tables, start=1):
            start = row
            row = write_table(_Margin(ws), t, row, i, t.get("display") or display, t.get("pct") or pct, decimals) + 3
            _contents_line(contents, i, t, f"'Tables'!B{start}")
        _fit_columns(ws)
    else:
        for i, t in enumerate(tables, start=1):
            name = _sheet_name(f"T{i} {t.get('title', '')}", used)
            ws = wb.create_sheet(name)
            write_table(_Margin(ws), t, 2, i, t.get("display") or display, t.get("pct") or pct, decimals)
            _fit_columns(ws)
            _contents_line(contents, i, t, f"'{name}'!B2")
    _print_setup(contents)
    contents.page_setup.orientation = "portrait"
    contents.column_dimensions["A"].width = 6
    contents.column_dimensions["B"].width = max([48] + [min(len(t.get("title", "")) + 4, 90) for t in tables])
    contents.column_dimensions["C"].width = max([40] + [min(len(t.get("subtitle", "")) + 4, 70) for t in tables])
    wb.save(target)


class _Margin:
    """A worksheet seen one column to the right, so tables are written from column B and column A
    stays an empty margin. Only cell(), merge_cells() and add_chart() need the shift."""

    def __init__(self, ws, dx: int = 1):
        self._ws, self._dx = ws, dx

    def cell(self, row, column, value=None):
        return self._ws.cell(row, column + self._dx, value)

    def merge_cells(self, start_row, start_column, end_row, end_column):
        self._ws.merge_cells(start_row=start_row, start_column=start_column + self._dx,
                             end_row=end_row, end_column=end_column + self._dx)

    def __getattr__(self, name):
        return getattr(self._ws, name)


def _contents_header(ws, dataset_name, display, pct, mixed=False):
    """The first page: a centred title block over the list of tables."""
    shown = {"both": f"Counts and {PCT_NAMES[pct].lower()}", "n": "Counts",
             "pct": PCT_NAMES[pct]}[display]
    if mixed:
        shown = "As chosen for each table"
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
    if t.get("kind") == "error":
        ws.cell(row, 1, t.get("message", "")).font = Font(color="B91C1C")
        return row
    row += 1
    if t.get("chart") and t.get("export_chart") and not t.get("export_table", True):
        # chart only: the chart where the table would be, then the reading and tests below it
        try:
            row = add_chart(ws, t["chart"], row, 1, t.get("chart_type"))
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
        c = ws.cell(row, 2, t.get("banner", "Total"))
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
    differs = set()
    if t.get("export_tests", True):
        for res in t.get("test_results") or []:
            if res.get("test") == "mr_chi2":
                differs |= {o["label"] for o in res["options"] if o["significant"]}
    for r in t["rows"]:
        is_total = r["type"] == "total"
        label = ws.cell(row, 1, _label_value(r["label"]) if r["label"] not in differs else r["label"] + " *")
        label.font = Font(bold=is_total or r["type"] == "group", color=MUTED if r["type"] in ("missing", "const") else INK,
                          italic=r["type"] == "missing")
        label.alignment = Alignment(horizontal="left", indent=2 if r.get("indent") else 0)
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
                c.font = Font(bold=is_total or (r.get("sig") and col - 2 == len(r["cells"]) - 1), color=INK)
                col += 1
        if is_total:
            for c in range(1, last_col + 1):
                ws.cell(row, c).border = Border(top=THIN, bottom=STRONG)
                ws.cell(row, c).fill = TOTAL_FILL
        row += 1
    if t["rows"] and t["rows"][-1]["type"] != "total":
        for c in range(1, last_col + 1):
            ws.cell(row - 1, c).border = Border(bottom=STRONG)
    table_rows = row - first_header_row

    # notes, reading, tests. With a chart beside the table they wrap within the table's width,
    # so the chart never hides the end of a sentence.
    beside = bool(t.get("chart") and t.get("export_chart", True))
    span = last_col if beside else 0
    for note in t.get("notes", []):
        _text(ws, row, note, Font(color=MUTED, italic=True, size=9), span)
        row += 1
    for w in t.get("warnings", []) if t.get("kind") == "regression" else []:
        _text(ws, row, f"Note: {w}", Font(color="B45309", italic=True, size=9), span)
        row += 1
    row = _reading_and_tests(ws, t, row, span)
    if beside:
        try:
            # level with the table's header, about as tall as the table
            row = max(row, add_chart(ws, t["chart"], first_header_row, last_col + 2, t.get("chart_type"),
                                     fit_rows=table_rows))
        except Exception:  # noqa: BLE001 — never lose the tables over a chart
            pass
    return row - 1


def _reading_and_tests(ws, t: dict, row: int, span: int = 0) -> int:
    if t.get("interpretation") and t.get("export_reading", True):
        row += 1
        ws.cell(row, 1, "What this shows").font = Font(bold=True, color=ACCENT)
        row += 1
        for s in t["interpretation"]:
            _text(ws, row, f"• {s}", Font(color=INK), span)
            row += 1
    for res in (t.get("test_results", []) or []) if t.get("export_tests", True) else []:
        row += 1
        _text(ws, row, res.get("name", "Test"), Font(bold=True, color=ACCENT), span)
        row += 1
        _text(ws, row, test_line(res), Font(color=MUTED), span)
        row += 1
        if res.get("options"):
            row = _option_tests(ws, res, row)
        for s in res.get("interpretation", []):
            _text(ws, row, f"• {s}", Font(color=INK), span)
            row += 1
        for w in res.get("warnings", []):
            _text(ws, row, f"Note: {w}", Font(color="B45309", italic=True, size=9), span)
            row += 1
    return row


def _option_tests(ws, res: dict, row: int) -> int:
    """The per-option results of a multiple response test as a small table: share in each group, χ², adjusted p."""
    heads = ["Option"] + list(res["groups"]) + ["χ²", "Adjusted p"]
    for k, text in enumerate(heads, start=1):
        c = ws.cell(row, k, text)
        c.font = Font(bold=True, color=MUTED, size=9)
        c.alignment = Alignment(horizontal="left" if k == 1 else "right")
        c.border = Border(bottom=THIN)
    row += 1
    for o in res["options"]:
        star = " *" if o["significant"] else ""
        ws.cell(row, 1, o["label"] + star).font = Font(color=INK, size=9, bold=o["significant"])
        for k, v in enumerate(o["pct"], start=2):
            c = ws.cell(row, k, None if v is None else round(v / 100, 6))
            c.number_format, c.font = "0.0%", Font(color=INK, size=9)
        k = len(o["pct"]) + 2
        c = ws.cell(row, k, o["statistic"] if o["statistic"] is not None else ("Fisher" if o["method"] == "fisher" else "–"))
        c.number_format, c.font, c.alignment = "0.00", Font(color=INK, size=9), Alignment(horizontal="right")
        if o["p_adj"] is None:
            c = ws.cell(row, k + 1, o.get("note", "–"))
            c.font = Font(color=MUTED, size=9, italic=True)
        else:
            c = ws.cell(row, k + 1, "< 0.001" if o["p_adj"] < 0.001 else round(o["p_adj"], 3))
            c.number_format, c.font = "0.000", Font(color=INK, size=9, bold=o["significant"])
        c.alignment = Alignment(horizontal="right")
        row += 1
    ws.cell(row, 1, f"* Differs between the groups (adjusted p below {res.get('alpha', 0.05)}). "
                    "Fisher's exact test is used where few people chose an option.").font = Font(color=MUTED, size=9,
                                                                                              italic=True)
    return row + 1


def _text(ws, row: int, text: str, font: Font, span: int = 0):
    """A line of text under a table. With span, it wraps within the table's first `span` columns
    (the row is made tall enough once the column widths are known, in _fit_columns)."""
    c = ws.cell(row, 1, text)
    c.font = font
    if span > 1:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=span)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        sheet = getattr(ws, "_ws", ws)
        if not hasattr(sheet, "_qa_wrap"):
            sheet._qa_wrap = []  # type: ignore[attr-defined]
        sheet._qa_wrap.append((row, c.column, c.column + span - 1, text, font.sz or 11))


PALETTE = ["257DE0", "F47230", "00B894", "F2A600", "EE7FAC", "008A17", "6A4CE2", "EC4647"]


def _rich(size: float = 9, color: str = "4B5563", bold: bool = False):
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Font as DFont, Paragraph, ParagraphProperties

    cp = CharacterProperties(sz=int(size * 100), b=bold, solidFill=color, latin=DFont(typeface="Calibri"))
    return RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])


def _title(text: str):
    from openpyxl.chart.text import RichText, Text
    from openpyxl.chart.title import Title
    from openpyxl.drawing.text import (CharacterProperties, Font as DFont, Paragraph, ParagraphProperties,
                                       RegularTextRun)

    cp = CharacterProperties(sz=1100, b=True, solidFill=INK, latin=DFont(typeface="Calibri"))
    para = Paragraph(pPr=ParagraphProperties(defRPr=cp), r=[RegularTextRun(rPr=cp, t=text)])
    return Title(tx=Text(rich=RichText(p=[para])), overlay=False)


def _line(color: str | None = None, width_pt: float = 0.75):
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties

    ln = LineProperties(noFill=True) if color is None else LineProperties(solidFill=color, w=int(width_pt * 12700))
    return GraphicalProperties(ln=ln)


ROW_CM = 0.53  # an Excel row at the default height


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def chart_size(kind: str, cats: list, series: list, fit_rows: int | None = None) -> tuple[float, float]:
    """Width and height (cm) of an Excel chart: about as tall as the table beside it (a little taller is
    fine, so small tables still get a readable chart), and only as wide as its content needs."""
    n, k = len(cats), len(series)
    longest = min(40, max([len(str(c)) for c in cats] + [6]))
    table = fit_rows * ROW_CM if fit_rows else None
    if kind in ("pie", "donut"):
        h = _clamp((table or 4.2) + 1.6, 5.0, 7.5)
        legend = _clamp(1.3 + 0.2 * min(longest, 32), 3.0, 7.5)
        return round(h - 0.6 + legend, 1), round(h, 1)  # the ring under the title, the legend right beside it
    if kind in ("column", "stacked_col", "line", "hist"):
        h = _clamp((table or 5.0) + 1.4, 5.5, 8.5)
        per = _clamp(0.12 * longest, 1.25, 2.4)  # room for the category names under each column
        if kind == "column" and k > 1:
            per = max(per, 0.75 * k + 0.5)
        w = _clamp(2.2 + n * per, 9.0, 16.0) if kind != "hist" else 14.0
        return round(w, 1), round(h, 1)
    # horizontal bars: one band per bar, plus the legend when there are several series
    w = _clamp(8.5 + 0.13 * longest, 11.0, 16.0)
    bars = n * (k if kind == "bar" and k > 1 else 1)
    legend_lines = 0 if k == 1 else math.ceil(sum(len(str(sr["name"])) + 4 for sr in series) * 0.19 / (w - 1))
    natural = 1.6 + bars * 0.55 + legend_lines * 0.45
    return round(w, 1), round(_clamp(max(natural, (table or 0) + 0.6), 5.0, 16.0), 1)


def _label_ink(fill: str) -> str:
    """White or dark text on a coloured mark, whichever reads better."""
    def lum(h):
        def ch(c):
            c = int(h[c:c + 2], 16) / 255
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(0) + 0.7152 * ch(2) + 0.0722 * ch(4)
    on_white = 1.05 / (lum(fill) + 0.05)
    on_dark = (lum(fill) + 0.05) / (lum(INK) + 0.05)
    return "FFFFFF" if on_white > on_dark else INK


def _label_classes():
    """openpyxl writes a data label's number format without sourceLinked="0", so Excel ignores it and shows
    the cells' format instead (65.2 rather than 65.2%). These two write the flag."""
    global _LABELS
    if _LABELS is None:
        from openpyxl.chart.data_source import NumFmt
        from openpyxl.chart.label import DataLabel, DataLabelList
        from openpyxl.descriptors import Typed

        class Labels(DataLabelList):
            tagname = "dLbls"
            numFmt = Typed(expected_type=NumFmt, allow_none=True)
            __elements__ = DataLabelList.__elements__
            __nested__ = tuple(x for x in DataLabelList.__nested__ if x != "numFmt")
            __attrs__ = ()

        class Label(DataLabel):
            tagname = "dLbl"
            numFmt = Typed(expected_type=NumFmt, allow_none=True)
            __elements__ = DataLabel.__elements__
            __nested__ = tuple(x for x in DataLabel.__nested__ if x != "numFmt")
            __attrs__ = ()

        _LABELS = (Labels, Label, NumFmt)
    return _LABELS


_LABELS = None


def add_chart(ws, spec: dict, top: int, left: int, kind: str | None = None, fit_rows: int | None = None) -> int:
    """A native, editable Excel chart next to the table. It is drawn from a small "Chart data" block
    beside it, so changing those numbers, colours or the chart type in Excel works as usual.
    No border, the house palette, values on the marks, about the table's height (fit_rows).
    Returns the first row below the chart."""
    from openpyxl.chart import BarChart, DoughnutChart, LineChart, PieChart, Reference
    from openpyxl.chart.marker import DataPoint, Marker

    from .charts import view

    Labels, Label, NumFmt = _label_classes()
    spec = view(spec, kind)
    kind = spec["type"]
    cats, series = spec["categories"], spec["series"]
    pct = spec.get("unit") == "%"
    many = len(series) > 1
    width, height = chart_size(kind, cats, series, fit_rows)
    value_fmt = '0.0"%"' if pct else "#,##0.0"

    # the numbers the chart reads (editable), one empty column to the right of the chart
    data_col = left + max(5, int(width / 1.75) + 1)
    ws.cell(top, data_col, "Chart data").font = Font(bold=True, color=MUTED, size=9)
    ws.cell(top + 1, data_col, spec.get("measure", "")).font = Font(color=MUTED, size=9)
    for k, sr in enumerate(series, start=1):
        ws.cell(top + 1, data_col + k, _label_value(sr["name"])).font = Font(color=MUTED, size=9)
    for i, cat in enumerate(cats, start=2):
        ws.cell(top + i, data_col, _label_value(cat)).font = Font(color=MUTED, size=9)
        for k, sr in enumerate(series, start=1):
            v = sr["values"][i - 2]
            c = ws.cell(top + i, data_col + k, None if v is None else round(float(v), 4))
            c.number_format = value_fmt if pct else "#,##0.00"
            c.font = Font(color=MUTED, size=9)
    sheet, dx = getattr(ws, "_ws", ws), getattr(ws, "_dx", 0)  # references use real columns
    data = Reference(sheet, min_col=data_col + 1 + dx, max_col=data_col + len(series) + dx, min_row=top + 1,
                     max_row=top + 1 + len(cats))
    labels = Reference(sheet, min_col=data_col + dx, min_row=top + 2, max_row=top + 1 + len(cats))

    def data_labels(position: str | None = None, ink: str = "374151", bold: bool = False, hide_zero=False,
                    cls=None, **kw):
        dl = (cls or Labels)(**kw)
        dl.showVal, dl.showSerName, dl.showCatName, dl.showLegendKey = True, False, False, False
        dl.showPercent, dl.showBubbleSize = False, False
        dl.showLeaderLines = None if cls is Label else False  # a single label (dLbl) has no leader-lines flag
        dl.numFmt = NumFmt(formatCode=value_fmt + (";;;" if hide_zero else ""), sourceLinked=False)
        if position:
            dl.dLblPos = position
        dl.txPr = _rich(9, ink, bold=bold)
        return dl

    if kind in ("pie", "donut"):
        ch = DoughnutChart(holeSize=56) if kind == "donut" else PieChart()
        ch.add_data(data, titles_from_data=True)
        ch.set_categories(labels)
        sr = ch.series[0]
        for i in range(len(cats)):
            pt = DataPoint(idx=i)
            pt.graphicalProperties.solidFill = PALETTE[i % len(PALETTE)]
            pt.graphicalProperties.line.solidFill = "FFFFFF"
            pt.graphicalProperties.line.width = 19050
            sr.dPt.append(pt)
        # values on the slices, in white or dark ink, whichever reads better on that colour; none on empty slices
        sr.dLbls = data_labels("bestFit" if kind == "pie" else None, hide_zero=True)
        sr.dLbls.dLbl = [data_labels("bestFit" if kind == "pie" else None, _label_ink(PALETTE[i % len(PALETTE)]),
                                     bold=True, hide_zero=True, cls=Label, idx=i) for i in range(len(cats))]
        ch.legend.position = "r"
    elif kind == "line":
        ch = LineChart()
        ch.add_data(data, titles_from_data=True)
        ch.set_categories(labels)
        for k, sr in enumerate(ch.series):
            color = PALETTE[k % len(PALETTE)]
            sr.smooth = False
            sr.graphicalProperties.line.solidFill = color
            sr.graphicalProperties.line.width = 28575
            sr.marker = Marker(symbol="circle", size=6)
            sr.marker.graphicalProperties = _line(color)
            sr.marker.graphicalProperties.solidFill = color
        if not many and len(cats) <= 12:
            ch.dataLabels = data_labels("t")
    else:
        ch = BarChart()
        horizontal = kind in ("bar", "stacked")
        stacked = kind in ("stacked", "stacked_col")
        ch.type = "bar" if horizontal else "col"
        if stacked:
            ch.grouping, ch.overlap = "percentStacked", 100
            ch.gapWidth = 55
        else:
            ch.grouping = "clustered"
            ch.gapWidth = 6 if kind == "hist" else (70 if many else 55)
            if many:
                ch.overlap = -8
        ch.add_data(data, titles_from_data=True)
        ch.set_categories(labels)
        for k, sr in enumerate(ch.series):
            color = PALETTE[k % len(PALETTE)]
            sr.graphicalProperties.solidFill = color
            sr.graphicalProperties.line.solidFill = "FFFFFF" if stacked else color
        if not many and len(cats) <= 24:
            ch.dataLabels = data_labels("outEnd")
        elif stacked and len(cats) <= 8 and len(series) <= 5:
            for k, sr in enumerate(ch.series):  # inside each segment, in ink that reads on its colour
                sr.dLbls = data_labels("ctr", _label_ink(PALETTE[k % len(PALETTE)]), bold=True, hide_zero=True)
        if horizontal:
            ch.x_axis.scaling.orientation = "maxMin"  # first category on top, like the table
            ch.y_axis.crosses = "max"                 # and the value axis along the bottom

    ch.title = _title(spec.get("title", ""))
    ch.style = 2
    ch.roundedCorners = False
    ch.graphical_properties = _line(None)            # no border around the chart
    ch.plot_area.graphicalProperties = _line(None)
    if kind in ("pie", "donut"):
        ch.legend.txPr = _rich(9)
    else:
        ch.x_axis.delete = False
        ch.y_axis.delete = False
        ch.x_axis.title = None
        ch.y_axis.title = None
        ch.x_axis.txPr = _rich(9)
        ch.y_axis.txPr = _rich(9, "6B7280")
        ch.x_axis.majorTickMark = "none"
        ch.y_axis.majorTickMark = "none"
        ch.x_axis.spPr = _line("BFBFBF")
        ch.y_axis.spPr = _line(None)
        ch.y_axis.majorGridlines.spPr = _line("E7E5E4")
        ch.y_axis.number_format = "0%" if kind in ("stacked", "stacked_col") else ('0"%"' if pct else "General")
        if kind not in ("stacked", "stacked_col"):
            ch.y_axis.scaling.min = 0  # bars start at zero, so their lengths compare honestly
        if many:
            ch.legend.position = "b"
            ch.legend.txPr = _rich(9)
        else:
            ch.legend = None
    ch.width, ch.height = width, height
    ws.add_chart(ch, ws.cell(top, left).coordinate)
    return top + math.ceil(height / ROW_CM) + 1


def test_line(res: dict) -> str:
    if res.get("test") == "mr_chi2":
        return (f"{res['n_tested']} options tested   ·   {res['n_sig']} differ   ·   "
                f"smallest adjusted {pval(res.get('p'))}   ·   N = {res.get('n', '')}")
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
    if key == "p":
        return '[<0.001]"< 0.001";0.000'
    if key in ("b", "or"):
        return "#,##0.000"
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
            if c.column == 2 and (text.startswith("•") or text.startswith("Note:") or
                                  text.startswith("Table ") or len(text) > 60):
                continue  # long sentences may run across; don't widen the label column for them
            widths[c.column] = max(widths.get(c.column, 0), min(len(text), 60))
    for col, w in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = max(10, w + 2) if col > 2 else max(18, w + 2)
    ws.column_dimensions["A"].width = 3  # the empty margin
    _wrapped_heights(ws)


_CHAR_PX = {}  # Calibri 11 widths in pixels, by character (others are about 7)
for _px, _chars in ((3.3, "il' |"), (4, "fjI(),-.:;[]`’·"), (5, "rtJ!{}²"), (6, 'csxzL"/\\“”'),
                    (8, "bdhnopquABCKPRVX"), (9, "DGHNU"), (10, "wOQ%&"), (12.5, "mMW@")):
    _CHAR_PX.update(dict.fromkeys(_chars, _px))


def _lines(text: str, width_px: float, size: float = 11) -> int:
    """How many lines Excel needs for `text` wrapped in a cell `width_px` wide (Calibri)."""
    scale = size / 11
    space = 3.3 * scale
    lines, used = 1, 0.0
    for word in str(text).split(" "):
        w = sum(_CHAR_PX.get(ch, 7) for ch in word) * scale
        if used and used + space + w > width_px:
            lines, used = lines + 1, w
        else:
            used += (space if used else 0) + w
    return lines


def _wrapped_heights(ws):
    """Excel doesn't grow a row for wrapped text in merged cells, so give each such row the lines it needs."""
    for row, c1, c2, text, size in getattr(ws, "_qa_wrap", []):
        px = sum((ws.column_dimensions[get_column_letter(col)].width or 8.43) * 7 + 5 for col in range(c1, c2 + 1))
        lines = _lines(text, px * 0.95 - 6, size)  # a little slack: a spare line beats a cut-off sentence
        if lines > 1:
            ws.row_dimensions[row].height = round(lines * size * 1.36 + 1, 1)


def _sheet_name(text: str, used: set) -> str:
    name = re.sub(r"[\[\]\*\?/\\:]", "", text).strip()[:31] or "Table"
    base, k = name, 2
    while name in used:
        suffix = f" ({k})"
        name = base[: 31 - len(suffix)] + suffix
        k += 1
    used.add(name)
    return name
