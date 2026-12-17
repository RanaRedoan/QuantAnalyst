"""Plain-language readings of tables and test results.

Every sentence is built from a template, so it works offline and says only what the numbers
show. Readings are written for people who don't work with statistics every day.
"""
from __future__ import annotations

import math


def pct(x) -> str:
    return "–" if x is None else f"{x:.1f}%"


def num(x, digits=2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e12:
        return f"{int(round(x)):,}"
    return f"{x:,.{digits}f}"


def pval(p) -> str:
    if p is None:
        return "p = –"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}"


def q(text: str) -> str:
    return f"“{text}”"


# ---- tables ------------------------------------------------------------------------------
def table(result: dict, ds=None) -> list[str]:
    kind = result["kind"]
    try:
        if kind == "frequency":
            return _frequency(result)
        if kind == "crosstab":
            return _crosstab(result)
        if kind == "summary":
            return _summary(result)
        if kind == "summary_by":
            return _summary_by(result)
        if kind == "correlation":
            return _correlation(result)
        if kind == "mr":
            return _mr(result)
    except (ValueError, ZeroDivisionError, IndexError, TypeError):
        return []
    return []


def _cat_rows(result):
    return [r for r in result["rows"] if r["type"] == "cat"]


def _frequency(result) -> list[str]:
    rows = _cat_rows(result)
    total = next(r for r in result["rows"] if r["type"] == "total")["cells"][0]["n"]
    if not total:
        return ["There are no answers to count."]
    ranked = sorted(rows, key=lambda r: r["cells"][0]["n"], reverse=True)
    out = []
    word = "weighted responses" if result.get("weighted") else "responses"
    top = ranked[0]
    s = (f"Based on {num(total)} {word}, the most common answer is {q(top['label'])} "
         f"({pct(top['cells'][0]['c'])})")
    if len(ranked) > 1 and ranked[1]["cells"][0]["n"]:
        s += f", followed by {q(ranked[1]['label'])} ({pct(ranked[1]['cells'][0]['c'])})"
    out.append(s + ".")
    top_share = top["cells"][0]["c"] or 0
    if top_share > 50:
        out.append(f"More than half chose {q(top['label'])}.")
    elif len(ranked) >= 3:
        two = (ranked[0]["cells"][0]["c"] or 0) + (ranked[1]["cells"][0]["c"] or 0)
        if two >= 75:
            out.append(f"Together, the top two answers cover {pct(two)} of responses.")
    if len(ranked) >= 3:
        low = ranked[-1]
        if low["cells"][0]["n"] == 0:
            out.append(f"Nobody chose {q(low['label'])}.")
        else:
            out.append(f"The least common answer is {q(low['label'])} ({pct(low['cells'][0]['c'])}).")
    return out


def _mr(result) -> list[str]:
    rows = _cat_rows(result)
    base = result.get("n_valid") or 0
    if not base:
        return ["Nobody chose any of these answers."]
    if result["value_type"] == "stats":  # Freq. | % of responses | % of cases
        n_of = lambda r: r["cells"][0]["value"] or 0  # noqa: E731
        case_pct = lambda r: r["cells"][2]["value"]  # noqa: E731
    else:
        n_of = lambda r: r["cells"][0]["n"] or 0  # noqa: E731
        case_pct = lambda r: r["cells"][0]["c"]  # noqa: E731
    ranked = sorted(rows, key=n_of, reverse=True)
    out = [f"Of {num(base)} people who answered, {pct(case_pct(ranked[0]))} chose {q(ranked[0]['label'])}, "
           f"the most common answer"
           + (f"; {q(ranked[1]['label'])} comes next ({pct(case_pct(ranked[1]))})." if len(ranked) > 1 and n_of(ranked[1]) else ".")]
    if len(ranked) >= 3:
        low = ranked[-1]
        out.append(f"The least chosen answer is {q(low['label'])} ({pct(case_pct(low))} of cases).")
    total_choices = sum(n_of(r) for r in rows)
    if total_choices:
        out.append(f"On average each person chose {total_choices / base:.1f} answers.")
    groups = result["groups"]
    if result["value_type"] == "counts" and len(set(groups)) > 1:
        labels = _leaf_labels(result)
        header_top = [c for c in result["header"][0] if c.get("var")]
        for gi in sorted(set(groups) - {0}):
            cols = [j for j, g in enumerate(groups) if g == gi]
            best = None
            for r in rows:
                vals = [(r["cells"][j]["c"], j) for j in cols if r["cells"][j]["c"] is not None]
                if len(vals) >= 2:
                    hi, lo = max(vals), min(vals)
                    if best is None or hi[0] - lo[0] > best[0]:
                        best = (hi[0] - lo[0], r["label"], hi, lo)
            if best and best[0] >= 5:
                by = header_top[gi - 1]["text"] if gi - 1 < len(header_top) else "group"
                out.append(f"The biggest difference across {by} is in {q(best[1])}: {pct(best[2][0])} "
                           f"among {labels[best[2][1]]} compared with {pct(best[3][0])} among "
                           f"{labels[best[3][1]]}.")
    return out


def _leaf_labels(result) -> list[str]:
    """Readable label of each leaf column, from the bottom header rows."""
    header = result["header"]
    depth = len(header) - 1
    n = len(result["groups"])
    labels = [[] for _ in range(n)]
    for level in range(1, depth + 1):
        pos = 0
        for cell in header[level][1:]:  # the first cell sits above the row labels
            for _ in range(cell["span"]):
                if pos < n and cell["text"] and not cell.get("total"):
                    labels[pos].append(cell["text"])
                pos += 1
    return [" · ".join(x) if x else "Total" for x in labels]


def _crosstab(result) -> list[str]:
    rows = _cat_rows(result)
    groups = result["groups"]
    labels = _leaf_labels(result)
    total_row = next(r for r in result["rows"] if r["type"] == "total")
    out = []
    overall = sorted(rows, key=lambda r: r["cells"][0]["n"], reverse=True)
    if overall and total_row["cells"][0]["n"]:
        out.append(f"Overall, the most common answer is {q(overall[0]['label'])} "
                   f"({pct(overall[0]['cells'][0]['c'])}).")
    header_top = [c for c in result["header"][0] if c.get("var")]
    for gi in sorted(set(groups) - {0}):
        cols = [j for j, g in enumerate(groups) if g == gi and total_row["cells"][j]["n"]]
        if len(cols) < 2:
            continue
        best = None
        for r in rows:
            vals = [(r["cells"][j]["c"], j) for j in cols if r["cells"][j]["c"] is not None]
            if len(vals) < 2:
                continue
            hi, lo = max(vals), min(vals)
            spread = hi[0] - lo[0]
            if best is None or spread > best[0]:
                best = (spread, r["label"], hi, lo)
        if not best:
            continue
        spread, label, hi, lo = best
        by = header_top[gi - 1]["text"] if gi - 1 < len(header_top) else "group"
        if spread < 5:
            out.append(f"Answers look similar across {by}: no share differs by more than "
                       f"{spread:.1f} percentage points.")
        else:
            out.append(f"The biggest difference across {by} is in {q(label)}: "
                       f"{pct(hi[0])} among {labels[hi[1]]} compared with {pct(lo[0])} among "
                       f"{labels[lo[1]]} ({spread:.1f} percentage points).")
    return out


def _stat(result, key):
    return next(r for r in result["rows"] if r.get("stat") == key)["cells"]


def _summary(result) -> list[str]:
    title = result["title"]
    mean, med = _stat(result, "mean"), _stat(result, "median")
    lo, hi, sd = _stat(result, "min"), _stat(result, "max"), _stat(result, "sd")
    if mean[0]["value"] is None:
        return ["There are no values to summarise."]
    out = [f"The average {title} is {num(mean[0]['value'])} (median {num(med[0]['value'])}), "
           f"ranging from {num(lo[0]['value'])} to {num(hi[0]['value'])}."]
    m, s, md = mean[0]["value"], sd[0]["value"], med[0]["value"]
    if s:
        out.append(f"Most values fall between {num(m - s)} and {num(m + s)} "
                   "(average ± one standard deviation).")
        if abs(m - md) > 0.25 * s:
            side = "a few high values pull the average up" if m > md else "a few low values pull the average down"
            out.append(f"The average and the median differ noticeably: {side}, so the median "
                       "may describe a typical case better.")
    groups = result["groups"]
    labels = _leaf_labels(result)
    header_top = [c for c in result["header"][0] if c.get("var")]
    for gi in sorted(set(groups) - {0}):
        cols = [j for j, g in enumerate(groups) if g == gi and mean[j]["value"] is not None]
        if len(cols) < 2:
            continue
        hi_j = max(cols, key=lambda j: mean[j]["value"])
        lo_j = min(cols, key=lambda j: mean[j]["value"])
        by = header_top[gi - 1]["text"] if gi - 1 < len(header_top) else "group"
        out.append(f"By {by}, the average is highest among {labels[hi_j]} "
                   f"({num(mean[hi_j]['value'])}) and lowest among {labels[lo_j]} "
                   f"({num(mean[lo_j]['value'])}).")
    return out


def _summary_by(result) -> list[str]:
    cols = result["stat_columns"]
    mi = cols.index("mean")
    rows = [r for r in _cat_rows(result) if r["cells"][mi]["value"] is not None]
    if len(rows) < 2:
        return []
    hi = max(rows, key=lambda r: r["cells"][mi]["value"])
    lo = min(rows, key=lambda r: r["cells"][mi]["value"])
    return [f"The average {result['title']} is highest for {q(hi['label'])} "
            f"({num(hi['cells'][mi]['value'])}) and lowest for {q(lo['label'])} "
            f"({num(lo['cells'][mi]['value'])})."]


def _corr_words(r: float) -> str:
    a = abs(r)
    strength = "very weak" if a < 0.1 else "weak" if a < 0.3 else "moderate" if a < 0.5 else "strong"
    return f"{strength} {'positive' if r > 0 else 'negative'}"


def _correlation(result) -> list[str]:
    out = []
    for r in result["rows"]:
        val = r["cells"][1]["value"]
        if val is None:
            continue
        direction = "higher" if val > 0 else "lower"
        out.append(f"{result['title']} and {r['label']}: {_corr_words(val)} relationship "
                   f"(r = {val:.2f}). When {result['title']} is higher, {r['label']} tends to be "
                   f"{direction}.")
    return out


# ---- tests -------------------------------------------------------------------------------
def test(res: dict) -> list[str]:
    t, sig, p = res["test"], res["significant"], res.get("p")
    a = res["alpha"]
    out = []
    if sig:
        out.append(f"The result is statistically significant ({pval(p)}, below {a}).")
    else:
        out.append(f"The result is not statistically significant ({pval(p)}, not below {a}).")
    row, col = res.get("row_title"), res.get("col_title")
    eff = res.get("effect_words")
    if t in ("chi2", "fisher"):
        if sig:
            out.append(f"{row} and {col} are related: the differences you see in the table are "
                       "unlikely to be due to chance alone.")
            if eff and res.get("effect") is not None:
                out.append(f"The strength of the relationship is {eff} "
                           f"({res['effect_label']} = {res['effect']:.2f}).")
            out.append("A relationship does not by itself show that one causes the other.")
        else:
            out.append(f"There is no clear evidence that {row} is related to {col}; the differences "
                       "in the table could be due to chance.")
    elif t == "cochran":
        if sig:
            out.append(f"The options are not chosen equally often: {q(res['top'])} is chosen most and "
                       f"{q(res['bottom'])} least.")
        else:
            out.append("The options are chosen about equally often.")
    elif t == "mr_chi2":
        m, k = res["n_sig"], res["n_tested"]
        if sig:
            diff = sorted((o for o in res["options"] if o["significant"]), key=lambda o: o["p_adj"])
            out[0] = (f"{m} of {k} options differ clearly between the groups of {col} "
                      f"(smallest adjusted {pval(res['p'])}).")
            for o in diff[:3]:
                hi = o["pct"][res["groups"].index(o["high"])]
                lo = o["pct"][res["groups"].index(o["low"])]
                out.append(f"{q(o['label'])} is chosen more by {q(o['high'])} ({pct(hi)}) than by "
                           f"{q(o['low'])} ({pct(lo)}).")
            if m > 3:
                out.append(f"{m - 3} more option{'s' if m - 3 > 1 else ''} differ; they are marked * in the table.")
        else:
            out[0] = (f"None of the {k} options differs clearly between the groups of {col} "
                      f"(smallest adjusted {pval(res['p'])}).")
            out.append("The differences you see in the table could be due to chance.")
        out.append(f"The p-values are adjusted (Holm) because {k} options were tested at once, "
                   "so a chance difference is not mistaken for a real one.")
    elif t == "gof":
        if sig:
            out.append(f"The answers are not equally common; {q(res['top'])} is chosen most often.")
        else:
            out.append("The answers are chosen about equally often.")
    elif t in ("ttest", "mannwhitney", "anova", "kruskal"):
        g = sorted(res["groups"], key=lambda x: x["mean"], reverse=True)
        nt, gt = res["numeric_title"], res["group_title"]
        center = "median" if t in ("mannwhitney", "kruskal") else "average"
        key = "median" if center == "median" else "mean"
        g = sorted(res["groups"], key=lambda x: x[key], reverse=True)
        if sig:
            if len(g) == 2:
                out.append(f"{nt} differs between the groups: it is higher for {q(g[0]['label'])} "
                           f"({center} {num(g[0][key])}) than for {q(g[1]['label'])} "
                           f"({center} {num(g[1][key])}).")
            else:
                out.append(f"{nt} is not the same in all groups of {gt}. It is highest for "
                           f"{q(g[0]['label'])} ({center} {num(g[0][key])}) and lowest for "
                           f"{q(g[-1]['label'])} ({center} {num(g[-1][key])}).")
            if eff and res.get("effect") is not None:
                out.append(f"The size of the difference is {eff} "
                           f"({res['effect_label']} = {abs(res['effect']):.2f}).")
        else:
            out.append(f"There is no clear difference in {nt} between the groups of {gt}; "
                       "the gaps you see could be due to chance.")
    elif t == "correlation":
        r = res["effect"]
        if sig:
            direction = "higher" if r > 0 else "lower"
            out.append(f"There is a {_corr_words(r)} relationship between {row} and {col} "
                       f"(r = {r:.2f}): when {row} is higher, {col} tends to be {direction}.")
            out.append("A relationship does not by itself show that one causes the other.")
        else:
            out.append(f"There is no clear straight-line relationship between {row} and {col}.")
    return out
