"""The chart that best shows each table, as a small spec the window draws and Excel export copies.

    {"type": "bar", "options": ["bar", "column", "donut", "pie"],
     "title": "...", "categories": [...], "series": [{"name": ..., "values": [...]}],
     "unit": "%" or "", "measure": "Column %", "note": "...", "transpose": [...]}

Types:
    bar          horizontal bars; several series sit side by side
    column       vertical columns; several series sit side by side
    stacked      100% stacked horizontal bars (one bar per column of a crosstab)
    stacked_col  100% stacked vertical columns
    pie, donut   shares of one whole (first series only)
    line         values along ordered categories (ages, years, ranges)
    hist         histogram of a numeric variable

"type" is the one recommended for the data; "options" are the other types that suit it, so the
user can switch. "transpose" lists the types that read the data the other way round: a crosstab
is stored for stacked bars (categories = table columns, series = answers); for side-by-side bars
the answers become the categories and the table columns the series (see view()).
A chart never has more than eight colours; tables that would need more get a simpler chart.
"""
from __future__ import annotations

import re

import numpy as np

MAX_SERIES = 8
MAX_BARS = 30
MAX_ORDERED = 80  # e.g. ages 18 to 90, read as columns or a line
MAX_PIE = 6

TYPE_NAMES = {"bar": "Bar", "column": "Column", "stacked": "Stacked bar (100%)",
              "stacked_col": "Stacked column (100%)", "pie": "Pie", "donut": "Donut",
              "line": "Line", "hist": "Histogram"}


def recommend(t: dict, ds=None) -> dict | None:
    kind = t.get("kind")
    if kind == "frequency":
        return _frequency(t)
    if kind == "crosstab":
        return _crosstab(t)
    if kind == "mr":
        return _mr(t)
    if kind == "summary":
        return _summary(t, ds)
    if kind == "summary_by":
        return _summary_by(t)
    return None


def view(spec: dict, kind: str | None = None) -> dict:
    """The spec drawn as `kind` (one of its options): transposed when that type reads the data the
    other way round, and with only the first series for pies and donuts."""
    kind = kind if kind in (spec.get("options") or [spec["type"]]) else spec["type"]
    out = dict(spec, type=kind)
    if kind in (spec.get("transpose") or []):
        cats, series = spec["categories"], spec["series"]
        out["categories"] = [s["name"] for s in series]
        out["series"] = [{"name": c, "values": [s["values"][i] for s in series]} for i, c in enumerate(cats)]
        out["note"] = ""
    if kind in ("pie", "donut"):
        out["series"] = out["series"][:1]
    return out


# ---- helpers -------------------------------------------------------------------------------
def _cats(t):
    return [r for r in t["rows"] if r["type"] in ("cat", "missing")]


def _total_index(t) -> int:
    groups = t.get("groups") or [0]
    return groups.index(0) if 0 in groups else 0


def _leaf_labels(t) -> list[str]:
    """One label per table column, joining nested levels with " · "."""
    header = t["header"]
    n = len(t["rows"][0]["cells"]) if t["rows"] else 0
    labels = [""] * n
    for row in header[1:] if len(header) > 1 else header:
        pos = 0
        for cell in row[1:]:
            for k in range(cell.get("span", 1)):
                if pos + k < n and cell["text"]:
                    labels[pos + k] = (labels[pos + k] + " · " + cell["text"]).strip(" ·")
            pos += cell.get("span", 1)
    return labels


_NUM = re.compile(r"-?\d+(\.\d+)?")
_RANGE = re.compile(r"-?\d[\d.,]*\s*(to|–|-)\s*-?\d[\d.,]*.*")


def _ordered(labels: list[str], t: dict | None = None) -> bool:
    """Categories with a natural order along a scale: numbers (ages, counts) or ranges (20 to 29)."""
    if t is not None and t.get("grouped"):
        return True
    labels = [str(x).strip() for x in labels]
    return len(labels) >= 3 and all(_NUM.fullmatch(x) or _RANGE.fullmatch(x) for x in labels)


def _one_series_options(n: int, ordered: bool, whole: bool) -> tuple[str, list[str]]:
    """Recommended type and options for one series of n categories. `whole`: the values are
    shares of one whole (they add up to 100%), so a pie or donut can show them."""
    pie = ["donut", "pie"] if whole and 2 <= n <= MAX_PIE else []
    if ordered:
        options = ["column", "line", "bar"] + pie
        return ("line" if n > 24 else "column"), options
    if pie and n <= 4:
        return "donut", pie + ["bar", "column"]
    return ("column" if n <= 6 else "bar"), ["bar", "column"] + pie


# ---- one chart per kind of table ---------------------------------------------------------
def _frequency(t, col: int = 0):
    rows = [r for r in _cats(t) if r["type"] == "cat"] or _cats(t)
    labels = [r["label"] for r in rows]
    ordered = _ordered(labels, t)
    if not rows or len(rows) > (MAX_ORDERED if ordered else MAX_BARS):
        return None
    kind, options = _one_series_options(len(rows), ordered, whole=True)
    return {"type": kind, "options": options, "title": t["title"], "categories": labels,
            "series": [{"name": "Percent", "values": [r["cells"][col]["c"] for r in rows]}],
            "unit": "%", "measure": "Percent of answers"}


def _crosstab(t):
    rows = [r for r in _cats(t) if r["type"] == "cat"] or _cats(t)
    if not rows:
        return None
    labels = _leaf_labels(t)
    groups = t["groups"]
    ti = _total_index(t)
    leaves = [j for j, g in enumerate(groups) if g != 0]
    if len(rows) <= MAX_SERIES and 0 < len(leaves) <= MAX_BARS:
        cols = leaves + [ti]
        side_by_side = len(cols) <= MAX_SERIES and len(rows) <= MAX_BARS
        kind = "stacked"
        if len(rows) > 5 and side_by_side and len(cols) <= 4:
            kind = "bar"  # many answers, few columns: answers down the side, columns side by side
        return {"type": kind,
                "options": ["stacked", "stacked_col"] + (["bar", "column"] if side_by_side else []),
                "transpose": ["bar", "column", "line"],
                "title": t["title"],
                "categories": ["Total" if j == ti else labels[j] for j in cols],
                "series": [{"name": r["label"], "values": [r["cells"][j]["c"] for j in cols]} for r in rows],
                "unit": "%", "measure": "Column %",
                "note": "Each bar adds up to 100%: how answers split within that column."}
    return _frequency({**t, "grouped": t.get("grouped")}, col=ti)


def _mr(t):
    rows = [r for r in t["rows"] if r["type"] == "cat"]
    if not rows or len(rows) > MAX_BARS:
        return None
    labels = [r["label"] for r in rows]
    if t["value_type"] == "stats":
        return {"type": "bar" if len(rows) > 5 else "column", "options": ["bar", "column"],
                "title": t["title"], "categories": labels,
                "series": [{"name": "% of cases", "values": [r["cells"][2]["value"] for r in rows]}],
                "unit": "%", "measure": "% of cases",
                "note": "Bars add up to more than 100% because people could choose several answers."}
    leaf_labels = _leaf_labels(t)
    ti = _total_index(t)
    leaves = [j for j, g in enumerate(t["groups"]) if g != 0]
    cols = leaves if 0 < len(leaves) <= MAX_SERIES else [ti]
    note = "" if cols != [ti] else (f"The table has {len(leaves)} columns, too many to draw side by side, "
                                    "so the chart shows the total.")
    return {"type": "bar", "options": ["bar", "column"], "title": t["title"], "categories": labels,
            "series": [{"name": "Total" if j == ti else leaf_labels[j], "values": [r["cells"][j]["c"] for r in rows]}
                       for j in cols],
            "unit": "%", "measure": "% of cases", "note": note}


def _summary(t, ds):
    labels = _leaf_labels(t)
    mean = next((r for r in t["rows"] if r.get("stat") == "mean"), None)
    if mean is None:
        return None
    if len(labels) > 1:
        ti = _total_index(t)
        cols = [j for j in range(len(labels)) if j != ti][:MAX_BARS] + [ti]
        cats = ["Total" if j == ti else labels[j] for j in cols]
        kind, options = _one_series_options(len(cols), _ordered(cats[:-1]), whole=False)
        return {"type": kind, "options": options, "title": t["title"], "categories": cats,
                "series": [{"name": "Mean", "values": [mean["cells"][j]["value"] for j in cols]}],
                "unit": "", "measure": "Mean"}
    if ds is None:
        return None
    x = ds.numbers(t["row_var"]).to_numpy()
    w = ds.weights().to_numpy()
    ok = ~np.isnan(x) & (w > 0)
    if ok.sum() < 2 or np.nanmin(x[ok]) == np.nanmax(x[ok]):
        return None
    counts, edges = np.histogram(x[ok], bins=_bins(x[ok]), weights=w[ok])
    total = counts.sum() or 1
    cats = [f"{_short(edges[i])}–{_short(edges[i + 1])}" for i in range(len(counts))]
    return {"type": "hist", "options": ["hist", "line"], "title": t["title"], "categories": cats,
            "series": [{"name": "Percent", "values": [round(100 * c / total, 4) for c in counts]}],
            "unit": "%", "measure": "Percent of values"}


def _summary_by(t):
    rows = [r for r in t["rows"] if r["type"] == "cat"]
    if not rows or len(rows) > MAX_BARS:
        return None
    labels = [r["label"] for r in rows]
    kind, options = _one_series_options(len(rows), _ordered(labels, t), whole=False)
    return {"type": kind, "options": options, "title": t["title"], "categories": labels,
            "series": [{"name": "Mean", "values": [r["cells"][1]["value"] for r in rows]}],
            "unit": "", "measure": f"Mean of {t['title']}"}


def _bins(x: np.ndarray) -> int:
    n = len(x)
    k = int(np.ceil(np.log2(n) + 1)) if n else 1  # Sturges
    uniq = len(np.unique(x))
    return max(2, min(k, 20, uniq))


def _short(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}"
    return f"{v:,.3g}" if abs(v) < 1000 else f"{v:,.0f}"
