"""Choosing and running statistical tests.

suggest() looks at the kind of variables in a table and offers the right test(s), each with a
one-line reason a non-statistician can follow. run() performs one test and returns its numbers
plus a plain-language reading (written by interpret.py).
"""
from __future__ import annotations

import numpy as np
from scipy import stats as st

from . import howto, interpret
from .data import Dataset, DataError

ALPHA = 0.05

TESTS = {
    "gof": "Chi-square goodness-of-fit test",
    "chi2": "Chi-square test of independence",
    "fisher": "Fisher's exact test",
    "ttest": "Independent samples t-test",
    "anova": "One-way ANOVA",
    "mannwhitney": "Mann-Whitney U test",
    "kruskal": "Kruskal-Wallis test",
    "correlation": "Correlation test (Pearson and Spearman)",
    "cochran": "Cochran's Q test",
    "mr_chi2": "Chi-square test for each option",
}


def suggest_mr(ds: Dataset, name: str, cols: list[str]) -> list[dict]:
    """Tests for a multiple response question: are the options equally popular (alone), and do the groups
    of a column variable choose them differently (one test per option) or choose more of them."""
    out = []

    def add(test, col, why, primary=True):
        out.append({"test": test, "name": TESTS[test], "row": name, "col": col, "why": why, "primary": primary})

    if not cols:
        add("cochran", None, "Checks whether all options are chosen equally often.", primary=False)
        return out
    labels, chosen = ds.mr_matrix(name)
    valid = chosen.any(axis=1)
    from .tables import category_index

    for c in cols:
        if ds.var(c).kind == "numeric":
            continue
        ct = ds.var(c).title
        k = len(np.unique(category_index(ds, c)[valid & (category_index(ds, c) >= 0)]))
        if k < 2:
            continue
        add("mr_chi2", c, f"Checks option by option whether the groups of {ct} choose it equally often.")
        add("ttest" if k == 2 else "anova", c, f"Compares how many answers people chose across the groups of {ct}.",
            primary=False)
    return out


def suggest(ds: Dataset, row: str, cols: list[str], nested: bool = False) -> list[dict]:
    rv = ds.var(row)
    out = []

    def add(test, col, why, primary=True):
        out.append({"test": test, "name": TESTS[test], "row": row, "col": col, "why": why,
                    "primary": primary})

    if not cols:
        if rv.kind != "numeric" and len(ds.categories(row)) >= 2:
            add("gof", None, "Checks whether all answers are equally common.", primary=False)
        return out
    for c in cols:
        cv = ds.var(c)
        if rv.kind != "numeric" and cv.kind != "numeric":
            add("chi2", c, f"Both are categories: checks whether {rv.title} is related to {cv.title}.")
        elif rv.kind == "numeric" and cv.kind == "numeric":
            add("correlation", c, f"Both are numbers: checks whether {rv.title} rises or falls "
                                  f"with {cv.title}.")
        else:
            num, grp = (row, c) if rv.kind == "numeric" else (c, row)
            k = _groups_with_data(ds, num, grp)
            nt, gt = ds.var(num).title, ds.var(grp).title
            if k == 2:
                add("ttest", c, f"Compares the average {nt} between the two groups of {gt}.")
                add("mannwhitney", c, "Same question without assuming a bell-shaped spread; "
                                      "better for skewed data or outliers.", primary=False)
            elif k >= 3:
                add("anova", c, f"Compares the average {nt} across the {k} groups of {gt}.")
                add("kruskal", c, "Same question without assuming a bell-shaped spread; "
                                  "better for skewed data or outliers.", primary=False)
    return out


def _groups_with_data(ds: Dataset, num: str, grp: str) -> int:
    from .tables import category_index

    x = ds.numbers(num).to_numpy()
    g = category_index(ds, grp)
    ok = ~np.isnan(x) & (g >= 0)
    return len(np.unique(g[ok]))


def run(ds: Dataset, test: str, row: str, col: str | None) -> dict:
    if test not in TESTS:
        raise DataError("Unknown test.")
    cv = ds.var(col) if col else None
    if ds.is_mr(row):
        res = _mr_test(ds, test, row, col)
        row_title = ds.title_of(row)
    else:
        res = _one_test(ds, test, row, col)
        row_title = ds.var(row).title
    res.setdefault("test", test)
    res.setdefault("name", TESTS[res["test"]])
    res["row"], res["col"] = row, col
    res["row_title"] = row_title
    res["col_title"] = cv.title if cv else None
    res["significant"] = res.get("p") is not None and res["p"] < ALPHA
    res["alpha"] = ALPHA
    if ds.weight:
        res.setdefault("warnings", []).append(
            "Tests use the unweighted data, as most simple tests assume one row per person.")
    res["interpretation"] = interpret.test(res)
    if res.get("how") is None:
        res.pop("how", None)
    return res


def _how(make, *args):
    """The worked steps behind the (i) button; an explanation must never cost the test itself."""
    try:
        return make(*args)
    except Exception:  # noqa: BLE001
        return None


def _one_test(ds: Dataset, test: str, row: str, col: str | None) -> dict:
    rv = ds.var(row)
    if test == "gof":
        res = _gof(ds, row)
    elif test in ("chi2", "fisher"):
        res = _chi2(ds, row, col, force_fisher=test == "fisher")
    elif test == "correlation":
        res = _correlation(ds, row, col)
    elif test in ("ttest", "anova", "mannwhitney", "kruskal"):
        num, grp = (row, col) if rv.kind == "numeric" else (col, row)
        res = _groups(ds, test, num, grp)
    else:
        raise DataError("This test is for multiple response questions.")
    return res


# ---- multiple response -------------------------------------------------------------------
def holm(ps: list[float]) -> list[float]:
    """Holm-adjusted p-values: testing many options at once without letting chance findings pile up."""
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, running = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * ps[i]))
        adj[i] = running
    return adj


def _mr_test(ds: Dataset, test: str, name: str, col: str | None) -> dict:
    from .tables import category_index

    labels, chosen = ds.mr_matrix(name)
    valid = chosen.any(axis=1)
    if test == "cochran":
        return _cochran(labels, chosen[valid])
    if not col:
        raise DataError("Put a variable in Columns to compare groups.")
    if ds.var(col).kind == "numeric":
        raise DataError("The groups must be categories, not numbers.")
    g = category_index(ds, col)
    ok = valid & (g >= 0)
    if test == "mr_chi2":
        res = _mr_chi2(labels, chosen[ok], g[ok], ds.categories(col))
        res["how"] = _how(howto.mr_chi2, res, ds.var(col).title)
        return res
    if test in ("ttest", "anova", "mannwhitney", "kruskal"):
        count = chosen.sum(axis=1).astype(float)
        return _groups_arrays(test, count[ok], g[ok], ds.categories(col), "Number of answers chosen",
                              ds.var(col).title)
    raise DataError("This test does not fit a multiple response question.")


def _cochran(labels: list[str], x: np.ndarray) -> dict:
    """Cochran's Q: among people who answered, are all options chosen equally often?"""
    n, k = x.shape
    if k < 2 or n < 2:
        raise DataError("The test needs at least two options and two people who answered.")
    x = x.astype(float)
    c, r = x.sum(axis=0), x.sum(axis=1)
    total = x.sum()
    denom = k * total - (r ** 2).sum()
    if denom <= 0:
        raise DataError("Everyone chose the same options, so there is nothing to compare.")
    q = float((k - 1) * (k * (c ** 2).sum() - total ** 2) / denom)
    p = float(st.chi2.sf(q, k - 1))
    order = np.argsort(-c)
    return {"test": "cochran", "statistic": q, "statistic_label": "Q", "df": k - 1, "p": p, "n": int(n),
            "top": labels[int(order[0])], "bottom": labels[int(order[-1])], "warnings": [],
            "how": _how(howto.cochran, x, labels, q, p)}


def _mr_chi2(labels: list[str], x: np.ndarray, g: np.ndarray, cats: list) -> dict:
    """One chi-square test per option (chose it or not × the groups), with Holm-adjusted p-values."""
    present = [i for i in range(len(cats)) if (g == i).any()]
    if len(present) < 2:
        raise DataError("The test needs at least two groups with answers.")
    names = [cats[i][1] for i in present]
    sizes = np.array([(g == i).sum() for i in present], dtype=float)
    options, tested, unreliable = [], [], []
    for j, label in enumerate(labels):
        yes = np.array([(x[:, j] & (g == i)).sum() for i in present], dtype=float)
        table = np.vstack([yes, sizes - yes])
        shares = [float(100 * a / b) if b else None for a, b in zip(yes, sizes)]
        o = {"label": label, "pct": shares, "statistic": None, "df": None, "p": None, "p_adj": None,
             "method": None, "significant": False}
        if yes.sum() == 0 or (sizes - yes).sum() == 0:
            o["note"] = "nobody chose it" if yes.sum() == 0 else "everyone chose it"
            options.append(o)
            continue
        expected = st.contingency.expected_freq(table)
        if table.shape == (2, 2) and (expected < 5).any():
            o["p"], o["method"] = float(st.fisher_exact(table)[1]), "fisher"
        else:
            chi2, p, dof, _ = st.chi2_contingency(table, correction=False)
            o.update(statistic=float(chi2), df=int(dof), p=float(p), method="chi2")
            if (expected < 5).mean() > 0.2:
                unreliable.append(label)
        hi, lo = int(np.nanargmax(shares)), int(np.nanargmin(shares))
        o["high"], o["low"] = names[hi], names[lo]
        options.append(o)
        tested.append(o)
    if not tested:
        raise DataError("No option has both people who chose it and people who didn't.")
    for o, padj in zip(tested, holm([o["p"] for o in tested])):
        o["p_adj"] = padj
        o["significant"] = padj < ALPHA
    warnings = []
    if unreliable:
        warnings.append("Few people chose " + ", ".join(f"“{u}”" for u in unreliable[:3]) +
                        (" and others" if len(unreliable) > 3 else "") + ", so those results may be unreliable.")
    return {"test": "mr_chi2", "statistic": None, "statistic_label": None, "df": None,
            "p": float(min(o["p_adj"] for o in tested)), "n": int(len(g)), "options": options, "groups": names,
            "n_tested": len(tested), "n_sig": sum(o["significant"] for o in tested), "warnings": warnings}


# ---- category tests ----------------------------------------------------------------------
def _counts(ds: Dataset, row: str, col: str) -> tuple[np.ndarray, list[str], list[str]]:
    from .tables import category_index

    r, c = category_index(ds, row), category_index(ds, col)
    rcats, ccats = ds.categories(row), ds.categories(col)
    ok = (r >= 0) & (c >= 0)
    table = np.zeros((len(rcats), len(ccats)))
    np.add.at(table, (r[ok], c[ok]), 1)
    keep_r, keep_c = table.sum(1) > 0, table.sum(0) > 0
    table = table[keep_r][:, keep_c]
    rl = [t for (_, t), k in zip(rcats, keep_r) if k]
    cl = [t for (_, t), k in zip(ccats, keep_c) if k]
    return table, rl, cl


def _chi2(ds: Dataset, row: str, col: str, force_fisher=False) -> dict:
    table, rl, cl = _counts(ds, row, col)
    n = int(table.sum())
    if table.shape[0] < 2 or table.shape[1] < 2:
        raise DataError("The test needs at least two answers in each variable that have data.")
    expected = st.contingency.expected_freq(table)
    small = float((expected < 5).mean())
    warnings = []
    if table.shape == (2, 2) and (force_fisher or (expected < 5).any()):
        odds, p = st.fisher_exact(table)
        res = {"test": "fisher", "statistic": None, "statistic_label": None, "df": None, "p": float(p),
               "n": n}
        if not force_fisher:
            warnings.append("Some expected counts are below 5, so Fisher's exact test was used "
                            "instead of chi-square.")
    else:
        chi2, p, dof, _ = st.chi2_contingency(table, correction=False)
        res = {"test": "chi2", "statistic": float(chi2), "statistic_label": "χ²", "df": int(dof),
               "p": float(p), "n": n}
        if small > 0.2:
            warnings.append(f"{small:.0%} of cells have expected counts below 5, so the result may "
                            "be unreliable. Combining small categories can help.")
    k = min(table.shape) - 1
    chi2_for_v = st.chi2_contingency(table, correction=False)[0]
    v = float(np.sqrt(chi2_for_v / (n * k))) if n and k else None
    res.update({"effect": v, "effect_label": "Cramér's V", "effect_words": _words_v(v),
                "warnings": warnings})
    rt, ct = ds.var(row).title, ds.var(col).title
    if res["test"] == "fisher":
        res["how"] = _how(howto.fisher, table, rl, cl, res["p"], v, rt, ct, force_fisher)
    else:
        res["how"] = _how(howto.chi2_independence, table, rl, cl, res["statistic"], res["df"], res["p"], v, rt, ct)
    return res


def _gof(ds: Dataset, row: str) -> dict:
    from .tables import category_index

    idx = category_index(ds, row)
    k = len(ds.categories(row))
    counts = np.bincount(idx[idx >= 0], minlength=k)
    if k < 2 or counts.sum() == 0:
        raise DataError("The test needs at least two answers with data.")
    chi2, p = st.chisquare(counts)
    top = int(np.argmax(counts))
    labels = [label for _, label in ds.categories(row)]
    return {"statistic": float(chi2), "statistic_label": "χ²", "df": k - 1, "p": float(p),
            "n": int(counts.sum()), "top": ds.categories(row)[top][1], "warnings": [],
            "how": _how(howto.goodness_of_fit, counts, labels, float(chi2), float(p), ds.var(row).title)}


# ---- comparing groups --------------------------------------------------------------------
def _groups(ds: Dataset, test: str, num: str, grp: str) -> dict:
    from .tables import category_index

    return _groups_arrays(test, ds.numbers(num).to_numpy(), category_index(ds, grp), ds.categories(grp),
                          ds.var(num).title, ds.var(grp).title)


def _groups_arrays(test: str, x: np.ndarray, g: np.ndarray, cats: list, num_title: str, grp_title: str) -> dict:
    ok = ~np.isnan(x) & (g >= 0)
    samples, names = [], []
    for i, (_, label) in enumerate(cats):
        s = x[ok & (g == i)]
        if len(s):
            samples.append(s)
            names.append(label)
    if len(samples) < 2:
        raise DataError("The test needs at least two groups with data.")
    if test in ("ttest", "mannwhitney") and len(samples) != 2:
        test = "anova" if test == "ttest" else "kruskal"
    if test in ("anova", "kruskal") and len(samples) == 2:
        test = "ttest" if test == "anova" else "mannwhitney"
    groups = [{"label": n, "n": int(len(s)), "mean": float(np.mean(s)),
               "median": float(np.median(s)),
               "sd": float(np.std(s, ddof=1)) if len(s) > 1 else None}
              for n, s in zip(names, samples)]
    warnings = []
    if any(len(s) < 2 for s in samples):
        raise DataError("Each group needs at least two values for this test.")
    if test == "ttest":
        t, p = st.ttest_ind(samples[0], samples[1], equal_var=False)
        n1, n2 = len(samples[0]), len(samples[1])
        sp = np.sqrt(((n1 - 1) * np.var(samples[0], ddof=1) + (n2 - 1) * np.var(samples[1], ddof=1))
                     / (n1 + n2 - 2))
        d = float((np.mean(samples[0]) - np.mean(samples[1])) / sp) if sp > 0 else None
        res = {"statistic": float(t), "statistic_label": "t", "df": _welch_df(*samples), "p": float(p),
               "effect": d, "effect_label": "Cohen's d", "effect_words": _words_d(d)}
    elif test == "anova":
        f, p = st.f_oneway(*samples)
        allx = np.concatenate(samples)
        ss_between = sum(len(s) * (np.mean(s) - allx.mean()) ** 2 for s in samples)
        ss_total = ((allx - allx.mean()) ** 2).sum()
        eta = float(ss_between / ss_total) if ss_total > 0 else None
        res = {"statistic": float(f), "statistic_label": "F",
               "df": f"{len(samples) - 1}, {len(allx) - len(samples)}", "p": float(p),
               "effect": eta, "effect_label": "Eta squared (η²)", "effect_words": _words_eta(eta)}
        if min(len(s) for s in samples) < 5:
            warnings.append("Some groups have fewer than 5 values; the result may be unreliable.")
    elif test == "mannwhitney":
        u, p = st.mannwhitneyu(samples[0], samples[1], alternative="two-sided")
        n1, n2 = len(samples[0]), len(samples[1])
        r = float(1 - 2 * u / (n1 * n2))  # rank-biserial correlation
        res = {"statistic": float(u), "statistic_label": "U", "df": None, "p": float(p),
               "effect": r, "effect_label": "Rank-biserial r", "effect_words": _words_r(r)}
    else:
        h, p = st.kruskal(*samples)
        n = sum(len(s) for s in samples)
        eps = float(h / (n - 1)) if n > 1 else None
        res = {"statistic": float(h), "statistic_label": "H", "df": len(samples) - 1, "p": float(p),
               "effect": eps, "effect_label": "Epsilon squared (ε²)", "effect_words": _words_eta(eps)}
    res.update({"test": test, "n": int(sum(len(s) for s in samples)), "groups": groups,
                "numeric_title": num_title, "group_title": grp_title, "warnings": warnings})
    if test == "ttest":
        res["how"] = _how(howto.ttest, samples, names, res["statistic"], res["df"], res["p"], res["effect"],
                          num_title, grp_title)
    elif test == "anova":
        res["how"] = _how(howto.anova, samples, names, res["statistic"], res["p"], res["effect"], num_title, grp_title)
    elif test == "mannwhitney":
        res["how"] = _how(howto.mann_whitney, samples, names, res["statistic"], res["p"], res["effect"],
                          num_title, grp_title)
    else:
        res["how"] = _how(howto.kruskal, samples, names, res["statistic"], res["p"], res["effect"], num_title, grp_title)
    return res


def _welch_df(a, b) -> float:
    va, vb = np.var(a, ddof=1) / len(a), np.var(b, ddof=1) / len(b)
    denom = va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1)
    return round(float((va + vb) ** 2 / denom), 2) if denom > 0 else float(len(a) + len(b) - 2)


# ---- two numbers -------------------------------------------------------------------------
def _correlation(ds: Dataset, row: str, col: str) -> dict:
    x, y = ds.numbers(row).to_numpy(), ds.numbers(col).to_numpy()
    ok = ~np.isnan(x) & ~np.isnan(y)
    x, y = x[ok], y[ok]
    if len(x) < 3 or np.std(x) == 0 or np.std(y) == 0:
        raise DataError("A correlation needs at least three pairs of values that vary.")
    r, p = st.pearsonr(x, y)
    rho, p_s = st.spearmanr(x, y)
    return {"statistic": float(r), "statistic_label": "Pearson r", "df": len(x) - 2, "p": float(p),
            "effect": float(r), "effect_label": "Pearson r", "effect_words": _words_r(r),
            "spearman": float(rho), "spearman_p": float(p_s), "n": int(len(x)), "warnings": [],
            "how": _how(howto.correlation, x, y, float(r), float(p), float(rho), float(p_s),
                        ds.var(row).title, ds.var(col).title)}


# ---- effect size words -------------------------------------------------------------------
def _band(value, cuts, words):
    if value is None or np.isnan(value):
        return None
    a = abs(value)
    for cut, word in zip(cuts, words):
        if a < cut:
            return word
    return words[-1]


def _words_v(v):
    return _band(v, [0.1, 0.3, 0.5], ["negligible", "weak", "moderate", "strong"])


def _words_r(r):
    return _band(r, [0.1, 0.3, 0.5], ["negligible", "weak", "moderate", "strong"])


def _words_d(d):
    return _band(d, [0.2, 0.5, 0.8], ["negligible", "small", "medium", "large"])


def _words_eta(e):
    return _band(e, [0.01, 0.06, 0.14], ["negligible", "small", "medium", "large"])
