"""Frequency tables, crosstabs (side by side or nested), and summaries of numeric variables.

Every function returns a plain dict that the window shows as a table and that export.py writes
to Excel. Count cells carry every percentage at once (column, row and total), so switching
between them in the window is instant:

    {"n": 12, "c": 40.0, "r": 25.0, "t": 10.0}

Summary cells carry one number: {"value": 34.2}.
"""
from __future__ import annotations

import itertools
import math

import numpy as np
import pandas as pd

from . import charts, interpret, stats
from .data import Dataset, DataError

MAX_COLUMNS = 400  # nested columns multiply quickly; stop before a table becomes unreadable
MAX_ROWS = 2000


def build(ds: Dataset, rows: list[str], cols: list[str] | None = None, nested: bool = False,
          show_missing: bool = False) -> list[dict]:
    """One table for each row variable, using the same column variables for all of them."""
    cols = [c for c in (cols or []) if c]
    if not rows:
        raise DataError("Choose at least one variable for the rows.")
    for name in list(rows) + cols:
        ds.title_of(name)
    mr_cols = [c for c in cols if ds.is_mr(c)]
    if mr_cols:
        raise DataError(f"“{ds.title_of(mr_cols[0])}” is a multiple-response question. "
                        "Put it in Rows; columns need single-answer questions.")
    shown_cols = [ds.view_name(c) for c in cols]  # grouped variables use their ranges
    out = []
    for r in rows:
        try:
            if ds.is_mr(r):
                out.append(mr_table(ds, r, shown_cols, nested))
            else:
                rr = ds.view_name(r)
                t = table(ds, rr, [sc for c, sc in zip(cols, shown_cols) if c != r], nested, show_missing)
                if rr != r:  # a grouped variable: the table is about the variable itself
                    t["row_var"], t["grouped"] = r, True
                    t["subtitle"] = (t["subtitle"] + ", grouped").replace("Frequency table, grouped", "Grouped into ranges")
                    outside = ds.outside_groups(r)
                    if outside:
                        t["notes"].insert(0, f"{outside:,} answer{'s' if outside != 1 else ''} outside the ranges "
                                             "not counted.")
                out.append(t)
            for c, sc in zip(cols, shown_cols):
                if c != sc:
                    out[-1]["notes"].append(f"{ds.var(c).title} is grouped into ranges.")
        except DataError as e:
            out.append(error_card(ds, r, str(e)))
            continue
        _total_last(out[-1])
        try:
            out[-1]["chart"] = charts.recommend(out[-1], ds)
        except Exception:  # noqa: BLE001 — a chart is a bonus; never lose the table over it
            out[-1]["chart"] = None
    return out


def _total_last(t: dict) -> None:
    """Show the Total column after the groups (Jashore, Narsingdi, …, Total), like a report table.
    Tables are built with Total first; this moves it, in the header, the cells and the groups."""
    groups = t.get("groups") or []
    if len(groups) < 2 or groups[0] != 0 or 0 in groups[1:]:
        return
    t["groups"] = groups[1:] + groups[:1]
    for r in t.get("rows", []):
        if len(r.get("cells", [])) == len(groups):
            r["cells"] = r["cells"][1:] + r["cells"][:1]
    for level in t.get("header", []):
        if len(level) > 2 and level[1].get("total"):
            level[:] = [level[0]] + level[2:] + [level[1]]


def error_card(ds: Dataset, row: str, message: str) -> dict:
    return {"kind": "error", "title": ds.title_of(row), "row_var": row, "message": message}


def table(ds: Dataset, row: str, cols: list[str], nested: bool, show_missing: bool) -> dict:
    rv = ds.var(row)
    numeric_cols = [c for c in cols if ds.var(c).kind == "numeric"]
    cat_cols = [c for c in cols if ds.var(c).kind != "numeric"]
    if rv.kind == "numeric":
        if numeric_cols and not cat_cols:
            return correlation(ds, row, numeric_cols)
        if numeric_cols:
            raise DataError("Numeric variables can't be columns together with categories. "
                            "Put them in Rows instead.")
        return summary(ds, row, cat_cols, nested)
    if numeric_cols:
        if len(cols) == 1:
            return summary_by_rows(ds, numeric_cols[0], row)
        raise DataError("A numeric variable can't be split into columns. Put it in Rows to see "
                        "its average for each group, or change its type to Categories.")
    return crosstab(ds, row, cat_cols, nested, show_missing)


# ---- column layout ---------------------------------------------------------------------
def _leaves(ds: Dataset, cols: list[str], nested: bool):
    """Column leaves: (group index, label path, boolean mask). Group 0 is the Total column."""
    n = ds.n_rows
    leaves = [(0, ("Total",), np.ones(n, dtype=bool))]
    groups = [{"title": "Total", "vars": []}]
    if not cols:
        return leaves, groups
    codes = {c: category_index(ds, c) for c in cols}
    cats = {c: ds.categories(c) for c in cols}
    if nested:
        groups.append({"title": " › ".join(ds.var(c).title for c in cols), "vars": cols})
        # only the combinations that occur in the data (an upazila under its own district, not under every
        # district), in category order
        stacked = np.column_stack([codes[c] for c in cols])
        seen = stacked[(stacked >= 0).all(axis=1)]
        combos = [tuple(int(x) for x in row) for row in np.unique(seen, axis=0)] if len(seen) else []
        if not combos:
            raise DataError("No one has answers to all of these column variables together.")
        if len(combos) > MAX_COLUMNS:
            raise DataError(f"Nesting these variables makes {len(combos):,} columns. "
                            "Use fewer variables or put them side by side.")
        for combo in combos:
            mask = np.ones(n, dtype=bool)
            for c, i in zip(cols, combo):
                mask &= codes[c] == i
            path = tuple(cats[c][i][1] for c, i in zip(cols, combo))
            leaves.append((1, path, mask))
    else:
        total = sum(len(cats[c]) for c in cols)
        if total > MAX_COLUMNS:
            raise DataError(f"These variables make {total:,} columns, too many for one table.")
        for gi, c in enumerate(cols, start=1):
            groups.append({"title": ds.var(c).title, "vars": [c]})
            for i, (_, text) in enumerate(cats[c]):
                leaves.append((gi, (text,), codes[c] == i))
    return leaves, groups


def _header(ds: Dataset, cols: list[str], nested: bool, leaves, total_text: str = "") -> list[list[dict]]:
    """Header rows from top to bottom; each cell is {"text", "span"}. Rows whose cells are all
    empty are not shown."""
    if not cols:
        return [[{"text": "", "span": 1}, {"text": total_text, "span": 1, "total": True}]]
    depth = len(cols) if nested else 1
    stub = {"text": "", "span": 1}
    rows: list[list[dict]] = []
    # top row: variable titles (the Total column has none)
    top = [dict(stub), {"text": "", "span": 1, "total": True}]
    if nested:
        top.append({"text": " › ".join(ds.var(c).title for c in cols), "span": len(leaves) - 1,
                    "var": True})
    else:
        for gi, c in enumerate(cols, start=1):
            top.append({"text": ds.var(c).title, "span": sum(1 for g, _, _ in leaves if g == gi),
                        "var": True})
    rows.append(top)
    for level in range(depth):
        row = [dict(stub), {"text": "Total" if level == depth - 1 else "", "span": 1, "total": True}]
        prev, span = None, 0
        for g, path, _ in leaves[1:]:
            key = (g, path[: level + 1])
            if key == prev:
                span += 1
                continue
            if prev is not None:
                row.append({"text": prev[1][-1], "span": span})
            prev, span = key, 1
        if prev is not None:
            row.append({"text": prev[1][-1], "span": span})
        rows.append(row)
    return rows


# ---- category tables ---------------------------------------------------------------------
def category_index(ds: Dataset, name: str) -> np.ndarray:
    """For each row, the position of its value in ds.categories(name), or -1 if missing."""
    cats = ds.categories(name)
    s = ds.df[name]
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        lookup = {float(k): i for i, (k, _) in enumerate(cats)}
        idx = s.astype(float).map(lookup)
    else:
        lookup = {k: i for i, (k, _) in enumerate(_keyed(cats))}
        idx = ds.keys(name).map(lookup)
    return idx.fillna(-1).astype(int).to_numpy()


def _keyed(cats):
    from .data import _label_key

    return [(_label_key(k), t) for k, t in cats]


def crosstab(ds: Dataset, row: str, cols: list[str], nested: bool, show_missing: bool) -> dict:
    rv = ds.var(row)
    cats = ds.categories(row)
    if len(cats) > MAX_ROWS:
        raise DataError(f"“{rv.title}” has {len(cats):,} different values, too many for a table. "
                        "It looks like an ID or open-ended text.")
    ridx = category_index(ds, row)
    w = ds.weights().to_numpy()
    leaves, groups = _leaves(ds, cols, nested)
    k = len(cats) + (1 if show_missing else 0)
    # counts[i, j]: weighted count of row category i in leaf j (last row = missing if shown)
    counts = np.zeros((k, len(leaves)))
    for j, (_, _, mask) in enumerate(leaves):
        sel = mask & (ridx >= 0)
        counts[: len(cats), j] = np.bincount(ridx[sel], weights=w[sel], minlength=len(cats))
        if show_missing:
            counts[-1, j] = w[mask & (ridx < 0)].sum()
    col_tot = counts.sum(axis=0)
    group_of = np.array([g for g, _, _ in leaves])
    row_in_group = np.zeros_like(counts)
    group_tot = np.zeros(len(leaves))
    for g in set(group_of):
        m = group_of == g
        row_in_group[:, m] = counts[:, m].sum(axis=1, keepdims=True)
        group_tot[m] = counts[:, m].sum()

    def cell(n, ct, rt, gt):
        return {"n": _num(n), "c": _pct(n, ct), "r": _pct(n, rt), "t": _pct(n, gt)}

    labels = [t for _, t in cats] + (["Missing"] if show_missing else [])
    out_rows = []
    for i, label in enumerate(labels):
        out_rows.append({
            "label": label,
            "type": "missing" if show_missing and i == k - 1 else "cat",
            "cells": [cell(counts[i, j], col_tot[j], row_in_group[i, j], group_tot[j])
                      for j in range(len(leaves))],
        })
    out_rows.append({
        "label": "Total", "type": "total",
        "cells": [cell(col_tot[j], col_tot[j], group_tot[j], group_tot[j]) for j in range(len(leaves))],
    })

    n_missing_row = float(w[ridx < 0].sum())
    notes = []
    if n_missing_row and not show_missing:
        notes.append(f"{_fmt_n(n_missing_row)} missing {'(weighted) ' if ds.weight else ''}"
                     f"answer{'s' if n_missing_row != 1 else ''} not shown.")
    if ds.weight:
        notes.append(f"Weighted by {ds.var(ds.weight).title}.")

    result = {
        "kind": "frequency" if not cols else "crosstab",
        "title": rv.title,
        "subtitle": _subtitle(ds, row, cols, nested),
        "row_var": row, "col_vars": cols, "nested": nested,
        "stub": rv.title,
        "header": _header(ds, cols, nested, leaves),
        "groups": [g for g, _, _ in leaves],
        "rows": out_rows,
        "value_type": "counts",
        "weighted": bool(ds.weight),
        "notes": notes,
    }
    result["interpretation"] = interpret.table(result, ds)
    result["tests"] = stats.suggest(ds, row, cols, nested)
    return result


def mr_table(ds: Dataset, name: str, cols: list[str], nested: bool) -> dict:
    """A select-all-that-apply question, laid out like Stata's mrtab.

    Valid cases are people who chose at least one option. "% of responses" shares out all the
    choices made; "% of cases" is the share of valid cases who chose the option (these add up to
    more than 100% because people could choose several)."""
    st_ = ds.mr_sets[name]
    if any(ds.var(c).kind == "numeric" for c in cols):
        raise DataError("A numeric variable can't be split into columns. Change its type to "
                        "Categories, or leave it out of Columns.")
    labels, chosen = ds.mr_matrix(name)
    if not labels:
        raise DataError("This question has no options with answers.")
    valid = chosen.any(axis=1)
    w = ds.weights().to_numpy()
    n_valid = float(w[valid].sum())
    n_missing = float(w[~valid].sum())
    notes = [f"Valid cases: {_fmt_n(n_valid)}   ·   Missing cases: {_fmt_n(n_missing)} "
             "(no option chosen, or not asked)."]
    if ds.weight:
        notes.append(f"Weighted by {ds.var(ds.weight).title}.")
    base_result = {
        "kind": "mr", "title": st_["title"], "row_var": name, "col_vars": cols, "nested": nested,
        "stub": "Answer", "weighted": bool(ds.weight), "tests": stats.suggest_mr(ds, name, cols),
        "n_valid": _num(n_valid),
        "n_missing": _num(n_missing),
    }

    if not cols:  # the mrtab layout: Freq. | % of responses | % of cases
        freq = (chosen[valid] * w[valid, None]).sum(axis=0)
        total = float(freq.sum())
        rows = [{"label": lab, "type": "cat",
                 "cells": [{"value": _num(f)}, {"value": _pct(f, total)}, {"value": _pct(f, n_valid)}]}
                for lab, f in zip(labels, freq)]
        rows.append({"label": "Total", "type": "total",
                     "cells": [{"value": _num(total)}, {"value": 100.0 if total else None},
                               {"value": _pct(total, n_valid)}]})
        result = {**base_result,
                  "subtitle": "Multiple response",
                  "header": [[{"text": "", "span": 1}, {"text": "Freq.", "span": 1},
                              {"text": "% of responses", "span": 1}, {"text": "% of cases", "span": 1}]],
                  "groups": [1, 1, 1], "rows": rows, "value_type": "stats",
                  "stat_columns": ["n", "pct", "pct"], "notes": notes}
        result["interpretation"] = interpret.table(result, ds)
        return result

    leaves, groups = _leaves(ds, cols, nested)
    k = len(labels)
    counts = np.zeros((k, len(leaves)))
    base = np.zeros(len(leaves))
    for j, (_, _, mask) in enumerate(leaves):
        m = mask & valid
        base[j] = w[m].sum()
        counts[:, j] = (chosen[m] * w[m, None]).sum(axis=0)
    group_of = np.array([g for g, _, _ in leaves])
    row_in_group = np.zeros_like(counts)
    group_base = np.zeros(len(leaves))
    for g in set(group_of):
        gm = group_of == g
        row_in_group[:, gm] = counts[:, gm].sum(axis=1, keepdims=True)
        group_base[gm] = base[gm].sum()
    out_rows = [{"label": lab, "type": "cat",
                 "cells": [{"n": _num(counts[i, j]), "c": _pct(counts[i, j], base[j]),
                            "r": _pct(counts[i, j], row_in_group[i, j]),
                            "t": _pct(counts[i, j], group_base[j])} for j in range(len(leaves))]}
                for i, lab in enumerate(labels)]
    out_rows.append({"label": "Valid cases", "type": "total",
                     "cells": [{"n": _num(base[j]), "c": 100.0 if base[j] else None,
                                "r": _pct(base[j], group_base[j]), "t": _pct(base[j], group_base[j])}
                               for j in range(len(leaves))]})
    notes.insert(0, "Column percentages are % of cases: the share of valid cases in each column who "
                    "chose the option. They add up to more than 100% because people could choose "
                    "several answers.")
    result = {**base_result,
              "subtitle": "Multiple response, " + _subtitle(ds, name, cols, nested).lower(),
              "header": _header(ds, cols, nested, leaves), "groups": [g for g, _, _ in leaves],
              "rows": out_rows, "value_type": "counts", "notes": notes}
    result["interpretation"] = interpret.table(result, ds)
    return result


def _subtitle(ds, row, cols, nested):
    if not cols:
        return "Frequency table"
    # same order as the Columns box, outermost first (the header shows them top to bottom)
    joiner = " › " if nested else ", "
    return "By " + joiner.join(ds.var(c).title for c in cols)


# ---- numeric summaries -------------------------------------------------------------------
STATS = [("N", "n"), ("Mean", "mean"), ("Std. deviation", "sd"), ("Median", "median"),
         ("Mode", "mode"), ("Minimum", "min"), ("Maximum", "max")]


def describe(x: np.ndarray, w: np.ndarray) -> dict:
    ok = ~np.isnan(x) & (w > 0)
    x, w = x[ok], w[ok]
    if not len(x):
        return {"n": 0, "mean": None, "sd": None, "median": None, "mode": None, "min": None, "max": None}
    total = w.sum()
    mean = float(np.average(x, weights=w))
    sd = math.sqrt(float(np.sum(w * (x - mean) ** 2) / (total - 1))) if total > 1 else None
    values, inverse = np.unique(x, return_inverse=True)
    mode = float(values[np.argmax(np.bincount(inverse, weights=w))])  # most common value (smallest on ties)
    return {"n": _num(total), "mean": mean, "sd": sd, "median": weighted_quantile(x, w, 0.5),
            "mode": mode, "min": float(x.min()), "max": float(x.max())}


def weighted_quantile(x: np.ndarray, w: np.ndarray, q: float) -> float:
    if np.all(w == w[0]):
        return float(np.quantile(x, q))
    order = np.argsort(x)
    x, w = x[order], w[order]
    cum = np.cumsum(w) - 0.5 * w
    return float(np.interp(q * w.sum(), cum, x))


def special_codes_note(ds: Dataset, name: str) -> str:
    """Codes such as -99 "Don't know" in an amount are not numbers: say that they were left out."""
    v = ds.var(name)
    if not v.special_codes:
        return ""
    raw = pd.to_numeric(ds.df[name], errors="coerce")
    found = [f"{k} “{lab}”" for k, lab in v.special_codes.items() if (raw == float(k)).any()]
    return f"Answers coded {', '.join(found)} are not amounts, so they are left out." if found else ""


def summary(ds: Dataset, row: str, cols: list[str], nested: bool) -> dict:
    rv = ds.var(row)
    x = ds.numbers(row).to_numpy()
    w = ds.weights().to_numpy()
    leaves, groups = _leaves(ds, cols, nested)
    described = [describe(x[mask], w[mask]) for _, _, mask in leaves]
    out_rows = [{"label": label, "type": "stat", "stat": key,
                 "cells": [{"value": d[key]} for d in described]} for label, key in STATS]
    n_missing = int(pd.to_numeric(ds.df[row], errors="coerce").isna().sum())
    notes = []
    if n_missing:
        notes.append(f"{n_missing:,} missing value{'s' if n_missing != 1 else ''} left out.")
    special = special_codes_note(ds, row)
    if special:
        notes.append(special)
    if ds.weight:
        notes.append(f"Weighted by {ds.var(ds.weight).title}.")
    result = {
        "kind": "summary",
        "title": rv.title,
        "subtitle": "Summary" if not cols else _subtitle(ds, row, cols, nested).replace("By", "Summary by", 1),
        "row_var": row, "col_vars": cols, "nested": nested,
        "stub": "Statistic",
        "header": _header(ds, cols, nested, leaves, total_text="Value"),
        "groups": [g for g, _, _ in leaves],
        "rows": out_rows,
        "value_type": "stats",
        "weighted": bool(ds.weight),
        "notes": notes,
    }
    result["interpretation"] = interpret.table(result, ds)
    result["tests"] = stats.suggest(ds, row, cols, nested)
    return result


def summary_by_rows(ds: Dataset, numeric: str, by: str) -> dict:
    """Average of a numeric variable for each category of another: categories down the side."""
    nv, bv = ds.var(numeric), ds.var(by)
    x = ds.numbers(numeric).to_numpy()
    w = ds.weights().to_numpy()
    idx = category_index(ds, by)
    cats = ds.categories(by)
    out_rows = []
    for i, (_, label) in enumerate(cats):
        d = describe(x[idx == i], w[idx == i])
        out_rows.append({"label": label, "type": "cat", "cells": [{"value": d[k]} for _, k in STATS]})
    d = describe(x[idx >= 0], w[idx >= 0])
    out_rows.append({"label": "Total", "type": "total", "cells": [{"value": d[k]} for _, k in STATS]})
    header = [[{"text": "", "span": 1}, {"text": nv.title, "span": len(STATS), "var": True}],
              [{"text": "", "span": 1}] + [{"text": label, "span": 1} for label, _ in STATS]]
    notes = [f"Weighted by {ds.var(ds.weight).title}."] if ds.weight else []
    result = {
        "kind": "summary_by",
        "title": nv.title,
        "subtitle": f"Summary by {bv.title}",
        "row_var": by, "col_vars": [numeric], "nested": False,
        "numeric_var": numeric,
        "stub": bv.title,
        "header": header,
        "groups": [1] * len(STATS),
        "rows": out_rows,
        "value_type": "stats",
        "stat_columns": [k for _, k in STATS],
        "weighted": bool(ds.weight),
        "notes": notes,
    }
    result["interpretation"] = interpret.table(result, ds)
    result["tests"] = stats.suggest(ds, by, [numeric], False)
    return result


def correlation(ds: Dataset, row: str, cols: list[str]) -> dict:
    rv = ds.var(row)
    x = ds.numbers(row).to_numpy()
    out_rows = []
    for c in cols:
        y = ds.numbers(c).to_numpy()
        ok = ~np.isnan(x) & ~np.isnan(y)
        n = int(ok.sum())
        pr = sr = None
        if n >= 3 and np.std(x[ok]) > 0 and np.std(y[ok]) > 0:
            pr = float(np.corrcoef(x[ok], y[ok])[0, 1])
            sr = float(pd.Series(x[ok]).corr(pd.Series(y[ok]), method="spearman"))
        out_rows.append({"label": ds.var(c).title, "type": "cat",
                         "cells": [{"value": n}, {"value": pr}, {"value": sr}]})
    header = [[{"text": "", "span": 1}, {"text": f"Correlation with {rv.title}", "span": 3, "var": True}],
              [{"text": "", "span": 1}, {"text": "N", "span": 1}, {"text": "Pearson r", "span": 1},
               {"text": "Spearman ρ", "span": 1}]]
    result = {
        "kind": "correlation",
        "title": rv.title,
        "subtitle": "Correlation with " + ", ".join(ds.var(c).title for c in cols),
        "row_var": row, "col_vars": cols, "nested": False,
        "stub": "Variable",
        "header": header,
        "groups": [1, 1, 1],
        "rows": out_rows,
        "value_type": "stats",
        "stat_columns": ["n", "r", "rho"],
        "weighted": False,
        "notes": ["Correlations use unweighted data."] if ds.weight else [],
    }
    result["interpretation"] = interpret.table(result, ds)
    result["tests"] = stats.suggest(ds, row, cols, False)
    return result


# ---- helpers -----------------------------------------------------------------------------
def _num(n) -> float | int:
    f = float(n)
    return int(round(f)) if abs(f - round(f)) < 1e-9 else round(f, 4)


def _pct(n, base) -> float | None:
    return None if not base else round(100.0 * float(n) / float(base), 6)


def _fmt_n(n: float) -> str:
    return f"{int(round(n)):,}" if abs(n - round(n)) < 1e-9 else f"{n:,.1f}"
