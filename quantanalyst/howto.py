"""How a test was worked out: the steps of the calculation with this table's own numbers.

Each test result gets a "how" entry: what the test asks, then numbered steps. A step has a
heading, a sentence in plain words, optional formula lines filled in with the real numbers and an
optional small table (observed counts, group means, …). The app shows it behind the (i) button
next to the test, so anyone can follow where the p-value came from.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import stats as st

ALPHA = 0.05
MAX_CELLS = 12  # rows or columns shown in a step's table; bigger tables are cut with "…"


def num(x, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "–"
    x = float(x)
    if abs(x - round(x)) < 1e-9 and abs(x) < 1e12:
        return f"{int(round(x)):,}"
    if abs(x) < 0.01:
        return f"{x:.4f}"
    return f"{x:,.{digits}f}"


def pv(p) -> str:
    if p is None:
        return "–"
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def step(h: str, text: str, formula: list[str] | None = None, table: dict | None = None) -> dict:
    out = {"h": h, "text": text}
    if formula:
        out["formula"] = formula
    if table:
        out["table"] = table
    return out


def _cut(rows: list[list], cols: int | None = None) -> list[list]:
    """At most MAX_CELLS rows (and columns), with a … row/column where something was left out."""
    if cols is not None and cols > MAX_CELLS + 1:
        rows = [r[:MAX_CELLS + 1] + ["…"] for r in rows]
    if len(rows) > MAX_CELLS:
        rows = rows[:MAX_CELLS] + [["…"] + [""] * (len(rows[0]) - 1)]
    return rows


def grid(head: list[str], rows: list[list], note: str = "") -> dict:
    width = len(head)
    head = _cut([head], width)[0] if width > MAX_CELLS + 1 else head
    out = {"head": head, "rows": _cut(rows, width)}
    if note:
        out["note"] = note
    return out


def decision(p: float | None, alpha: float = ALPHA) -> dict:
    if p is None:
        return step("Decide", "No p-value could be worked out.")
    if p < alpha:
        text = (f"p = {pv(p)} is below {alpha}, so the result is called statistically significant: a "
                f"pattern this strong would turn up by chance less than {alpha:.0%} of the time if "
                "there were really no difference.")
    else:
        text = (f"p = {pv(p)} is not below {alpha}, so the result is not statistically significant: a "
                "pattern like this could easily turn up by chance alone.")
    return step("Decide", text, [f"p = {pv(p)}  {'<' if p < alpha else '≥'}  {alpha}"])


# ---- categories × categories ---------------------------------------------------------------
def chi2_independence(table: np.ndarray, rl: list[str], cl: list[str], chi2: float, df: int, p: float,
                      v: float | None, row: str, col: str) -> dict:
    n = table.sum()
    rt, ct = table.sum(1), table.sum(0)
    exp = np.outer(rt, ct) / n
    contrib = (table - exp) ** 2 / exp
    i, j = np.unravel_index(int(np.argmax(contrib)), contrib.shape)
    k = min(table.shape) - 1
    observed = grid([""] + cl + ["Total"],
                    [[r] + [num(x) for x in table[a]] + [num(rt[a])] for a, r in enumerate(rl)]
                    + [["Total"] + [num(x) for x in ct] + [num(n)]])
    expected = grid([""] + cl, [[r] + [num(x, 1) for x in exp[a]] for a, r in enumerate(rl)])
    steps = [
        step("Count the answers", f"The test uses the {num(n)} people who answered both questions, "
             f"cross-counted in a {table.shape[0]} × {table.shape[1]} table (these are the observed counts, O).",
             table=observed),
        step("Work out the counts expected if there were no relationship",
             "If the two questions were unrelated, every group would answer in the same proportions. "
             "The expected count (E) of each cell is its row total times its column total, divided by the "
             "number of people.",
             ["E = row total × column total ÷ N",
              f"e.g. “{rl[i]}” in “{cl[j]}”: E = {num(rt[i])} × {num(ct[j])} ÷ {num(n)} = {num(exp[i, j], 2)}"],
             expected),
        step("Add up how far each cell is from its expected count",
             f"For each of the {table.size} cells, square the gap between observed and expected and divide "
             "by the expected count. The sum is chi-square (χ²): the bigger it is, the further the table is "
             "from “no relationship”.",
             ["χ² = Σ (O − E)² ÷ E",
              f"largest part: “{rl[i]}” in “{cl[j]}”: ({num(table[i, j])} − {num(exp[i, j], 2)})² ÷ "
              f"{num(exp[i, j], 2)} = {num(contrib[i, j], 2)}",
              f"sum over all cells: χ² = {num(chi2, 2)}"]),
        step("Degrees of freedom", "How many cells can vary freely once the totals are fixed.",
             [f"df = (rows − 1) × (columns − 1) = ({table.shape[0]} − 1) × ({table.shape[1]} − 1) = {df}"]),
        step("Find the p-value", f"The p-value is the chance of a χ² of {num(chi2, 2)} or more with {df} "
             "degrees of freedom if the questions were really unrelated (from the chi-square distribution).",
             [f"p = P(χ²({df}) ≥ {num(chi2, 2)}) = {pv(p)}"]),
        decision(p),
    ]
    if v is not None:
        steps.append(step("How strong is it", "Cramér's V puts the strength on a 0 to 1 scale (0 = no "
                          "relationship, 1 = perfect), whatever the size of the table.",
                          ["V = √( χ² ÷ (N × (smaller of rows, columns − 1)) )",
                           f"V = √( {num(chi2, 2)} ÷ ({num(n)} × {k}) ) = {v:.2f}"]))
    return {"question": f"Is {row} related to {col}?", "steps": steps}


def fisher(table: np.ndarray, rl: list[str], cl: list[str], p: float, v: float | None, row: str,
           col: str, forced: bool) -> dict:
    n = table.sum()
    (a, b), (c, d) = table.astype(int)
    observed = grid([""] + cl + ["Total"],
                    [[rl[0], num(a), num(b), num(a + b)], [rl[1], num(c), num(d), num(c + d)],
                     ["Total", num(a + c), num(b + d), num(n)]])
    why = ("You chose this test." if forced else
           "Some expected counts are below 5, where chi-square is not reliable, so the exact test is used.")
    steps = [
        step("Count the answers", f"A 2 × 2 table of the {num(n)} people who answered both questions. {why}",
             table=observed),
        step("List every table with the same totals",
             "Keep the row and column totals fixed and imagine every other way the people could have been "
             "spread over the four cells. Each such table has an exact probability if the questions are "
             "unrelated (the hypergeometric distribution).",
             ["P(table) = (a+b)! (c+d)! (a+c)! (b+d)! ÷ ( N! a! b! c! d! )",
              f"this table: a = {a}, b = {b}, c = {c}, d = {d}, N = {num(n)}"]),
        step("Find the p-value", "Add up the probabilities of all tables that are as unusual as this one or "
             "more (both directions). No approximation is used, so it works for small counts.",
             [f"p = {pv(p)}"]),
        decision(p),
    ]
    if v is not None:
        steps.append(step("How strong is it", "Cramér's V (for a 2 × 2 table the same as the phi coefficient) "
                          "puts the strength on a 0 to 1 scale.", [f"V = {v:.2f}"]))
    return {"question": f"Is {row} related to {col}?", "steps": steps}


def goodness_of_fit(counts: np.ndarray, labels: list[str], chi2: float, p: float, row: str) -> dict:
    n, k = counts.sum(), len(counts)
    e = n / k
    rows = [[lab, num(o), num(e, 2), num((o - e) ** 2 / e, 2)] for lab, o in zip(labels, counts)]
    return {"question": f"Are all answers to {row} equally common?", "steps": [
        step("Count each answer", f"{num(n)} people answered, spread over {k} answers (observed counts, O).",
             table=grid(["Answer", "O", "E", "(O − E)² ÷ E"], rows)),
        step("Expected count if all answers were equally common", "Share the people out evenly.",
             [f"E = N ÷ number of answers = {num(n)} ÷ {k} = {num(e, 2)}"]),
        step("Add up the gaps", "For each answer, square the gap between observed and expected and divide "
             "by expected; the sum is chi-square (χ²).",
             ["χ² = Σ (O − E)² ÷ E", f"χ² = {num(chi2, 2)}"]),
        step("Degrees of freedom", "", [f"df = answers − 1 = {k} − 1 = {k - 1}"]),
        step("Find the p-value", "The chance of a χ² this large or larger if all answers were really "
             "equally common.", [f"p = P(χ²({k - 1}) ≥ {num(chi2, 2)}) = {pv(p)}"]),
        decision(p),
    ]}


# ---- a number compared across groups ---------------------------------------------------------
def _group_table(samples: list[np.ndarray], names: list[str], extra: str | None = None, ranks=None) -> dict:
    head = ["Group", "N", "Mean", "SD", "Median"] + ([extra] if extra else [])
    rows = []
    for i, (s, name) in enumerate(zip(samples, names)):
        row = [name, num(len(s)), num(np.mean(s)), num(np.std(s, ddof=1)) if len(s) > 1 else "–",
               num(np.median(s))]
        if extra:
            row.append(num(ranks[i], 2))
        rows.append(row)
    return grid(head, rows)


def ttest(samples, names, t, df, p, d, numt, grpt) -> dict:
    a, b = samples
    n1, n2 = len(a), len(b)
    m1, m2 = np.mean(a), np.mean(b)
    v1, v2 = np.var(a, ddof=1), np.var(b, ddof=1)
    se = math.sqrt(v1 / n1 + v2 / n2)
    sp = math.sqrt(((n1 - 1) * v1 + (n2 - 1) * v2) / (n1 + n2 - 2))
    steps = [
        step("Describe each group", f"The average {numt} in each group of {grpt}.",
             table=_group_table(samples, names)),
        step("How much the gap between the means could wobble by chance",
             "The standard error (SE) of the difference combines the spread and size of both groups "
             "(Welch's version, which does not assume the groups spread equally).",
             ["SE = √( SD₁² ÷ n₁ + SD₂² ÷ n₂ )",
              f"SE = √( {num(math.sqrt(v1))}² ÷ {n1} + {num(math.sqrt(v2))}² ÷ {n2} ) = {num(se, 3)}"]),
        step("The t statistic", "The gap between the means, counted in standard errors.",
             ["t = (mean₁ − mean₂) ÷ SE", f"t = ({num(m1)} − {num(m2)}) ÷ {num(se, 3)} = {num(t, 2)}"]),
        step("Degrees of freedom", "Welch's formula, worked out from the two groups' variances and sizes.",
             ["df = (SD₁²/n₁ + SD₂²/n₂)² ÷ [ (SD₁²/n₁)²/(n₁−1) + (SD₂²/n₂)²/(n₂−1) ]", f"df = {num(df, 2)}"]),
        step("Find the p-value", "The chance of a t this far from 0 (either direction) if the two groups "
             "really had the same average.", [f"p = 2 × P(t({num(df, 2)}) ≥ |{num(t, 2)}|) = {pv(p)}"]),
        decision(p),
    ]
    if d is not None:
        steps.append(step("How big is the gap", "Cohen's d is the gap between the means in units of the "
                          "groups' pooled standard deviation (0.2 small, 0.5 medium, 0.8 large).",
                          ["pooled SD = √( ((n₁−1)SD₁² + (n₂−1)SD₂²) ÷ (n₁+n₂−2) ) = " + num(sp, 3),
                           f"d = ({num(m1)} − {num(m2)}) ÷ {num(sp, 3)} = {num(d, 2)}"]))
    return {"question": f"Is the average {numt} different between the two groups of {grpt}?", "steps": steps}


def anova(samples, names, f, p, eta, numt, grpt) -> dict:
    allx = np.concatenate(samples)
    n, k, gm = len(allx), len(samples), allx.mean()
    ssb = sum(len(s) * (np.mean(s) - gm) ** 2 for s in samples)
    ssw = sum(((s - np.mean(s)) ** 2).sum() for s in samples)
    df1, df2 = k - 1, n - k
    msb, msw = ssb / df1, ssw / df2 if df2 else float("nan")
    steps = [
        step("Describe each group", f"The average {numt} in each of the {k} groups of {grpt}. "
             f"The mean of everyone together (grand mean) is {num(gm)}.", table=_group_table(samples, names)),
        step("Spread between the groups", "How far each group's mean is from the grand mean, weighted by "
             "the group's size.", ["SS between = Σ nᵢ × (meanᵢ − grand mean)²", f"SS between = {num(ssb)}"]),
        step("Spread within the groups", "How far each person is from their own group's mean.",
             ["SS within = Σ (x − mean of its group)²", f"SS within = {num(ssw)}"]),
        step("The F statistic", "Average spread between groups divided by average spread within them. "
             "Near 1 means the groups differ no more than people within a group do.",
             [f"df between = groups − 1 = {df1};  df within = N − groups = {n} − {k} = {df2}",
              f"F = (SS between ÷ {df1}) ÷ (SS within ÷ {df2}) = {num(msb)} ÷ {num(msw)} = {num(f, 2)}"]),
        step("Find the p-value", "The chance of an F this large or larger if all groups really had the "
             "same average.", [f"p = P(F({df1}, {df2}) ≥ {num(f, 2)}) = {pv(p)}"]),
        decision(p),
    ]
    if eta is not None:
        steps.append(step("How big is the difference", "Eta squared (η²) is the share of all the spread "
                          "that lies between the groups (0.01 small, 0.06 medium, 0.14 large).",
                          ["η² = SS between ÷ (SS between + SS within)",
                           f"η² = {num(ssb)} ÷ {num(ssb + ssw)} = {num(eta, 3)}"]))
    return {"question": f"Is the average {numt} different across the groups of {grpt}?", "steps": steps}


def mann_whitney(samples, names, u, p, r, numt, grpt) -> dict:
    a, b = samples
    n1, n2 = len(a), len(b)
    ranks = st.rankdata(np.concatenate([a, b]))
    r1, r2 = ranks[:n1].sum(), ranks[n1:].sum()
    steps = [
        step("Describe each group", f"{numt} in the two groups of {grpt}; the last column is the average rank.",
             table=_group_table(samples, names, "Mean rank", [r1 / n1, r2 / n2])),
        step("Rank everyone together", f"Put all {n1 + n2} values in order and number them 1, 2, 3 …; tied "
             "values share the average of their ranks. Only the order matters, so outliers and skew do "
             "little harm.", [f"rank sum of “{names[0]}” R₁ = {num(r1, 1)};  of “{names[1]}” R₂ = {num(r2, 1)}"]),
        step("The U statistic", "How often a value from the first group beats one from the second.",
             ["U = R₁ − n₁(n₁ + 1) ÷ 2", f"U = {num(r1, 1)} − {n1} × {n1 + 1} ÷ 2 = {num(u, 1)}",
              f"if the groups were alike, U would be near n₁ × n₂ ÷ 2 = {num(n1 * n2 / 2, 1)}"]),
        step("Find the p-value", "The chance of a U this far from its middle value if both groups came "
             "from the same spread of values.", [f"p = {pv(p)}"]),
        decision(p),
    ]
    if r is not None:
        steps.append(step("How big is the difference", "The rank-biserial correlation runs from −1 to 1.",
                          ["r = 1 − 2U ÷ (n₁ × n₂)", f"r = 1 − 2 × {num(u, 1)} ÷ ({n1} × {n2}) = {num(r, 2)}"]))
    return {"question": f"Do the two groups of {grpt} differ in {numt}?", "steps": steps}


def kruskal(samples, names, h, p, eps, numt, grpt) -> dict:
    allx = np.concatenate(samples)
    n, k = len(allx), len(samples)
    ranks = st.rankdata(allx)
    sums, pos = [], 0
    for s in samples:
        sums.append(ranks[pos:pos + len(s)].sum())
        pos += len(s)
    raw = 12 / (n * (n + 1)) * sum(rs ** 2 / len(s) for rs, s in zip(sums, samples)) - 3 * (n + 1)
    steps = [
        step("Describe each group", f"{numt} in the {k} groups of {grpt}; the last column is the average rank.",
             table=_group_table(samples, names, "Mean rank", [rs / len(s) for rs, s in zip(sums, samples)])),
        step("Rank everyone together", f"Put all {n} values in order and number them 1, 2, 3 …; tied values "
             "share the average of their ranks. If the groups were alike, each group's average rank would be "
             f"near the middle, ({n} + 1) ÷ 2 = {num((n + 1) / 2, 1)}."),
        step("The H statistic", "How far the groups' rank sums are from what equal groups would give.",
             ["H = 12 ÷ (N(N + 1)) × Σ Rᵢ² ÷ nᵢ − 3(N + 1)",
              f"Σ Rᵢ² ÷ nᵢ = {num(sum(rs ** 2 / len(s) for rs, s in zip(sums, samples)), 1)}",
              f"H = 12 ÷ ({n} × {n + 1}) × {num(sum(rs ** 2 / len(s) for rs, s in zip(sums, samples)), 1)} "
              f"− 3 × {n + 1} = {num(raw, 2)}"]
             + ([f"corrected for tied values: H = {num(h, 2)}"] if abs(raw - h) > 0.005 else [])),
        step("Find the p-value", "H follows a chi-square distribution with groups − 1 degrees of freedom.",
             [f"p = P(χ²({k - 1}) ≥ {num(h, 2)}) = {pv(p)}"]),
        decision(p),
    ]
    if eps is not None:
        steps.append(step("How big is the difference", "Epsilon squared (ε²) is the share of the rank spread "
                          "that lies between the groups.", [f"ε² = H ÷ (N − 1) = {num(h, 2)} ÷ {n - 1} = {num(eps, 3)}"]))
    return {"question": f"Do the groups of {grpt} differ in {numt}?", "steps": steps}


# ---- two numbers --------------------------------------------------------------------------
def correlation(x, y, r, p, rho, p_s, xt, yt) -> dict:
    n = len(x)
    mx, my = x.mean(), y.mean()
    sxy = ((x - mx) * (y - my)).sum()
    sxx, syy = ((x - mx) ** 2).sum(), ((y - my) ** 2).sum()
    t = r * math.sqrt((n - 2) / (1 - r ** 2)) if abs(r) < 1 else float("inf")
    return {"question": f"Does {xt} rise or fall with {yt}?", "steps": [
        step("The pairs", f"{num(n)} people have both values. Mean of {xt} = {num(mx)}, mean of {yt} = {num(my)}."),
        step("Pearson's r", "Do people above the mean on one tend to be above (or below) the mean on the "
             "other? r runs from −1 (one falls as the other rises) through 0 (no straight-line link) to 1.",
             ["r = Σ (x − x̄)(y − ȳ) ÷ √( Σ (x − x̄)² × Σ (y − ȳ)² )",
              f"r = {num(sxy)} ÷ √( {num(sxx)} × {num(syy)} ) = {r:.3f}"]),
        step("Find the p-value", "Turn r into a t statistic with n − 2 degrees of freedom.",
             ["t = r × √( (n − 2) ÷ (1 − r²) )", f"t = {r:.3f} × √( {n - 2} ÷ (1 − {r * r:.4f}) ) = {num(t, 2)}",
              f"p = 2 × P(t({n - 2}) ≥ |{num(t, 2)}|) = {pv(p)}"]),
        decision(p),
        step("Spearman's ρ", "The same calculation on the ranks of the values instead of the values. It "
             "catches any steady rise or fall, not only a straight line, and is not thrown by outliers.",
             [f"ρ = {rho:.3f}, p = {pv(p_s)}"]),
    ]}


# ---- multiple response ----------------------------------------------------------------------
def cochran(x: np.ndarray, labels: list[str], q: float, p: float) -> dict:
    n, k = x.shape
    c, r = x.sum(axis=0), x.sum(axis=1)
    total = x.sum()
    rows = [[lab, num(cj), f"{100 * cj / n:.1f}%"] for lab, cj in zip(labels, c)]
    return {"question": "Are all options chosen equally often?", "steps": [
        step("Count how often each option was chosen", f"Among the {num(n)} people who chose at least one "
             f"of the {k} options (Cⱼ = times option j was chosen).",
             table=grid(["Option", "Chosen (Cⱼ)", "% of people"], rows)),
        step("Count how many options each person chose", f"Rᵢ = options chosen by person i. In total "
             f"T = {num(total)} choices were made.", [f"Σ Rᵢ² = {num((r ** 2).sum())}"]),
        step("The Q statistic", "Compares how unequal the option totals are with how much people's choices "
             "vary. Each person is compared with themselves, so it fits yes/no answers from the same people.",
             ["Q = (k − 1) × (k × Σ Cⱼ² − T²) ÷ (k × T − Σ Rᵢ²)",
              f"Q = ({k} − 1) × ({k} × {num((c ** 2).sum())} − {num(total)}²) ÷ ({k} × {num(total)} − "
              f"{num((r ** 2).sum())}) = {num(q, 2)}"]),
        step("Find the p-value", "Q follows a chi-square distribution with options − 1 degrees of freedom.",
             [f"p = P(χ²({k - 1}) ≥ {num(q, 2)}) = {pv(p)}"]),
        decision(p),
    ]}


def mr_chi2(res: dict, col: str) -> dict:
    tested = sorted((o for o in res["options"] if o["p"] is not None), key=lambda o: o["p"])
    m = len(tested)
    rows = []
    running = 0.0
    for rank, o in enumerate(tested):
        running = max(running, min(1.0, (m - rank) * o["p"]))
        rows.append([o["label"], "Fisher" if o["method"] == "fisher" else f"χ² = {num(o['statistic'], 2)}",
                     pv(o["p"]), f"× {m - rank}", pv(o["p_adj"]), "yes" if o["significant"] else "no"])
    first = tested[0]
    return {"question": f"Does each option get chosen equally often by the groups of {col}?", "steps": [
        step("One small table per option", f"For each option, count who chose it and who did not in each "
             f"group of {col}, among the {num(res['n'])} people who answered the question and have a group. "
             "That gives one table of 2 rows × groups per option."),
        step("Test each option", "Each table gets a chi-square test of independence (Σ (O − E)² ÷ E, with "
             "E = row total × column total ÷ N). A 2 × 2 table with an expected count below 5 gets Fisher's "
             f"exact test instead. Smallest raw p: “{first['label']}”, p = {pv(first['p'])}."),
        step("Adjust for testing many options (Holm)",
             f"With {m} tests, some would look significant by luck. Holm's method sorts the p-values from "
             f"smallest to largest and multiplies the smallest by {m}, the next by {m - 1}, and so on; an "
             "adjusted p never drops below the one before it, and is capped at 1.",
             ["adjusted p (rank i) = max( adjusted p (rank i − 1), (m − i + 1) × p )"],
             grid(["Option", "Test", "p", "Holm", "Adjusted p", f"Below {ALPHA}?"], rows)),
        step("Decide", f"Options whose adjusted p is below {ALPHA} differ between the groups; they are "
             f"marked * in the table. Here {res['n_sig']} of {m} options do."),
    ]}
