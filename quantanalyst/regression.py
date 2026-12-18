"""Regression made approachable: pick an outcome and the things that may explain it.

The outcome decides the model. A number gives a linear regression; a yes/no answer (or one answer
of a question against all the others) gives a logistic regression; a multiple response question
gives a linear regression of how many answers each person chose. Categories become 0/1 terms
compared with a reference group. The result is shaped like a table, so the window and the
Excel export show it like any other, with a plain-English reading.
"""
from __future__ import annotations

import re

import numpy as np
from scipy import stats as st

from .data import Dataset, DataError
from .interpret import pval

ALPHA = 0.05
MAX_PREDICTORS = 20
YES = re.compile(r"^(yes|y|true|selected|chosen|checked|1(\.0+)?|হ্যাঁ)$", re.I)


def outcome_info(ds: Dataset, name: str) -> dict:
    """What kind of model an outcome gets, and for a category its answers (to pick the one that counts)."""
    if ds.is_mr(name):
        return {"name": name, "model": "linear", "what": "Number of answers chosen", "answers": []}
    v = ds.var(name)
    if v.kind == "numeric":
        return {"name": name, "model": "linear", "what": v.title, "answers": []}
    from .tables import category_index

    idx = category_index(ds, name)
    cats = [label for i, (_, label) in enumerate(ds.categories(name)) if (idx == i).any()]
    if len(cats) < 2:
        raise DataError(f"“{v.title}” has fewer than two answers with data, so there is nothing to explain.")
    return {"name": name, "model": "logistic", "what": v.title, "answers": cats, "event": default_event(cats)}


def default_event(answers: list[str]) -> str:
    """The answer that counts as "it happened": Yes / 1 if there is one, otherwise the last of two answers,
    otherwise the first."""
    for a in answers:
        if YES.match(str(a).strip()):
            return a
    return answers[-1] if len(answers) == 2 else answers[0]


# ---- the design matrix -------------------------------------------------------------------
def _outcome(ds: Dataset, name: str, event: str | None):
    """y (with NaN where missing), the model, and words describing the outcome."""
    info = outcome_info(ds, name)
    if ds.is_mr(name):
        _, chosen = ds.mr_matrix(name)
        y = chosen.sum(axis=1).astype(float)
        y[~chosen.any(axis=1)] = np.nan  # like the tables: people who chose nothing were not asked / skipped
        return y, info, f"number of answers chosen for {ds.title_of(name)}"
    if info["model"] == "linear":
        return ds.numbers(name).to_numpy().astype(float), info, ds.var(name).title
    from .tables import category_index

    event = event if event in info["answers"] else info["event"]
    info["event"] = event
    idx = category_index(ds, name)
    pos = [i for i, (_, label) in enumerate(ds.categories(name)) if label == event][0]
    y = np.where(idx < 0, np.nan, (idx == pos).astype(float))
    title = ds.var(name).title
    if sorted(map(str, info["answers"])) == ["0", "1"]:  # a 0/1 option of a select-all question
        return y, info, f"{title} = {event} ({'yes' if str(event) == '1' else 'no'})"
    return y, info, f"{title} = “{event}”"


def _terms(ds: Dataset, name: str, references: dict):
    """Columns for one predictor: a number as it is, a category as 0/1 columns against a reference."""
    if ds.is_mr(name):
        raise DataError(f"“{ds.title_of(name)}” is a multiple response question. Use its options "
                        "(its 1/0 or Yes/No variables, one per answer) to explain the outcome.")
    v = ds.var(name)
    if v.kind == "numeric":
        return [{"var": name, "title": v.title, "label": v.title, "kind": "number"}], \
            ds.numbers(name).to_numpy().astype(float)[:, None]
    from .tables import category_index

    idx = category_index(ds, name)
    cats = [(i, label) for i, (_, label) in enumerate(ds.categories(name)) if (idx == i).any()]
    if len(cats) < 2:
        raise DataError(f"“{v.title}” has only one answer with data, so it can't explain anything.")
    if len(cats) > 30:
        raise DataError(f"“{v.title}” has {len(cats)} different answers. Group it into fewer categories first, "
                        "or set its type to Number if it is an amount.")
    ref = references.get(name)
    ref_i = next((i for i, label in cats if label == ref), cats[0][0])
    ref_label = next(label for i, label in cats if i == ref_i)
    cols, terms = [], []
    for i, label in cats:
        if i == ref_i:
            continue
        cols.append(np.where(idx < 0, np.nan, (idx == i).astype(float)))
        terms.append({"var": name, "title": v.title, "label": label, "kind": "category", "ref": ref_label})
    return terms, np.column_stack(cols)


def _design(ds, predictors, references):
    terms, blocks = [], []
    for p in predictors:
        t, x = _terms(ds, p, references)
        terms += t
        blocks.append(x)
    return terms, np.column_stack(blocks)


# ---- fitting -----------------------------------------------------------------------------
def _ols(y, X):
    n, k = X.shape
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    rss = float(resid @ resid)
    df = n - k
    if df <= 0:
        raise DataError("There are more terms in the model than people with complete answers.")
    sigma2 = rss / df
    cov = sigma2 * np.linalg.inv(X.T @ X)
    se = np.sqrt(np.diag(cov))
    tval = beta / se
    p = 2 * st.t.sf(np.abs(tval), df)
    crit = st.t.ppf(0.975, df)
    tss = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - rss / tss if tss > 0 else 0.0
    adj = 1 - (1 - r2) * (n - 1) / df if df > 0 else None
    f = ((tss - rss) / (k - 1)) / sigma2 if k > 1 and sigma2 > 0 else None
    fp = float(st.f.sf(f, k - 1, df)) if f is not None else None
    return {"beta": beta, "se": se, "stat": tval, "p": p, "lo": beta - crit * se, "hi": beta + crit * se,
            "r2": r2, "adj_r2": adj, "F": f, "F_p": fp, "df": (k - 1, df), "stat_label": "t"}


def _logit(y, X):
    n, k = X.shape
    beta = np.zeros(k)
    ybar = y.mean()
    beta[0] = np.log(ybar / (1 - ybar))
    converged = False
    for _ in range(100):
        eta = np.clip(X @ beta, -30, 30)
        mu = 1 / (1 + np.exp(-eta))
        w = np.maximum(mu * (1 - mu), 1e-10)
        H = X.T @ (X * w[:, None])
        step = np.linalg.solve(H, X.T @ (y - mu))
        beta = beta + step
        if np.max(np.abs(step)) < 1e-8:
            converged = True
            break
    eta = np.clip(X @ beta, -30, 30)
    mu = 1 / (1 + np.exp(-eta))
    w = np.maximum(mu * (1 - mu), 1e-10)
    cov = np.linalg.inv(X.T @ (X * w[:, None]))
    se = np.sqrt(np.diag(cov))
    z = beta / se
    p = 2 * st.norm.sf(np.abs(z))
    eps = 1e-12
    ll = float(np.sum(y * np.log(np.maximum(mu, eps)) + (1 - y) * np.log(np.maximum(1 - mu, eps))))
    ll0 = float(n * (ybar * np.log(ybar) + (1 - ybar) * np.log(1 - ybar)))
    lr = 2 * (ll - ll0)
    correct = float(((mu >= 0.5) == (y == 1)).mean())
    return {"beta": beta, "se": se, "stat": z, "p": p, "lo": beta - 1.959964 * se, "hi": beta + 1.959964 * se,
            "pseudo_r2": 1 - ll / ll0 if ll0 < 0 else None, "LR": lr, "LR_p": float(st.chi2.sf(lr, k - 1)),
            "df": k - 1, "converged": converged, "separated": bool(np.any(np.abs(beta[1:]) > 12)),
            "correct": correct, "stat_label": "z"}


def fit(ds: Dataset, outcome: str, predictors: list[str], event: str | None = None,
        references: dict | None = None) -> dict:
    predictors = [p for p in dict.fromkeys(predictors or []) if p and p != outcome]
    if not outcome:
        raise DataError("Choose the outcome: the thing you want to explain.")
    if not predictors:
        raise DataError("Choose at least one variable that may explain the outcome.")
    if len(predictors) > MAX_PREDICTORS:
        raise DataError(f"Use at most {MAX_PREDICTORS} explaining variables at a time.")
    y, info, outcome_words = _outcome(ds, outcome, event)
    terms, X = _design(ds, predictors, references or {})
    ok = ~np.isnan(y) & ~np.isnan(X).any(axis=1)
    n_dropped = int((~ok).sum())
    y, X = y[ok], X[ok]
    warnings = []
    # a category that has no one left once incomplete answers are set aside can't be estimated
    keep = [j for j in range(X.shape[1]) if X[:, j].std() > 0]
    gone = [terms[j] for j in range(X.shape[1]) if j not in keep]
    if gone:
        warnings.append("Left out (no variation among the people in the model): " +
                        ", ".join(_term_name(t) for t in gone) + ".")
    terms, X = [terms[j] for j in keep], X[:, keep]
    X = np.column_stack([np.ones(len(y)), X])
    n, k = X.shape
    if n < k + 5:
        raise DataError(f"Only {n} people have answers to all of these variables: too few for this model. "
                        "Use fewer variables, or ones with fewer missing answers.")
    if np.linalg.matrix_rank(X) < k:
        aliased = _aliased(X)
        warnings.append("Left out (carries the same information as other variables): " +
                        ", ".join(_term_name(terms[j - 1]) for j in aliased) + ".")
        keep = [j for j in range(k) if j not in aliased]
        X = X[:, keep]
        terms = [terms[j - 1] for j in keep[1:]]
        k = X.shape[1]
    logistic = info["model"] == "logistic"
    if logistic:
        events = int(y.sum())
        if events == 0 or events == n:
            raise DataError("Everyone in the model has the same outcome, so there is nothing to explain.")
        m = _logit(y, X)
        fewer = min(events, n - events)
        if fewer / max(1, k - 1) < 10:
            warnings.append(f"Only {fewer} people have the less common outcome for {k - 1} terms; with fewer "
                            "than 10 per term the results can be unstable. Use fewer variables if you can.")
        if m["separated"] or not m["converged"]:
            warnings.append("Some groups have (almost) only one outcome, so their odds ratios are extreme and "
                            "unreliable. Combining small groups helps.")
    else:
        m = _ols(y, X)
        if n / max(1, k - 1) < 10:
            warnings.append("Fewer than 10 people per term: the results can be unstable.")
    extra = []
    if n_dropped:
        extra.append(f"{n_dropped:,} people with a missing answer in any of these variables are left out.")
    if ds.weight:
        extra.append("The model uses the unweighted data.")
    result = _result(ds, outcome, predictors, info, outcome_words, terms, m, n, y, logistic, warnings)
    result["notes"][1:1] = extra
    return result


def _aliased(X):
    """Columns that add nothing new (checked left to right), never the constant."""
    out, kept = [], [0]
    for j in range(1, X.shape[1]):
        if np.linalg.matrix_rank(X[:, kept + [j]]) == len(kept) + 1:
            kept.append(j)
        else:
            out.append(j)
    return out


def _term_name(t):
    return t["title"] if t["kind"] == "number" else f"{t['title']}: {t['label']}"


# ---- the result, shaped like a table ---------------------------------------------------------
def _result(ds, outcome, predictors, info, outcome_words, terms, m, n, y, logistic, warnings):
    effect = "Odds ratio" if logistic else "Coefficient"
    rows, readings_terms = [], []
    seen = set()
    for j, t in enumerate(terms, start=1):
        b, lo, hi, p = (float(m[key][j]) for key in ("beta", "lo", "hi", "p"))
        val, lo_v, hi_v = (np.exp(b), np.exp(lo), np.exp(hi)) if logistic else (b, lo, hi)
        if t["kind"] == "category" and t["var"] not in seen:
            seen.add(t["var"])
            rows.append({"label": f"{t['title']} (compared with {t['ref']})", "type": "group",
                         "cells": [{"value": None}] * 5})
        label = t["label"] if t["kind"] == "category" else t["title"]
        rows.append({"label": label, "type": "cat", "indent": t["kind"] == "category",
                     "sig": bool(p < ALPHA),
                     "cells": [{"value": _r(val)}, {"value": _r(lo_v)}, {"value": _r(hi_v)},
                               {"value": _r(float(m["stat"][j]))}, {"value": _r(p, 6)}]})
        readings_terms.append({**t, "value": val, "lo": lo_v, "hi": hi_v, "p": p})
    b0, lo0, hi0, p0 = (float(m[key][0]) for key in ("beta", "lo", "hi", "p"))
    const = (np.exp(b0), np.exp(lo0), np.exp(hi0)) if logistic else (b0, lo0, hi0)
    rows.append({"label": "Constant", "type": "const",
                 "cells": [{"value": _r(c)} for c in const] + [{"value": _r(float(m["stat"][0]))}, {"value": _r(p0, 6)}]})

    if logistic:
        fit_line = (f"N = {n:,}   ·   LR χ² = {m['LR']:.2f}, df = {m['df']}, {pval(m['LR_p'])}   ·   "
                    f"pseudo R² = {m['pseudo_r2']:.3f}   ·   correctly classified = {m['correct']:.1%}")
        events = int(y.sum())
        notes = [f"Outcome: {outcome_words} ({events:,} of {n:,} people, {events / n:.1%}). "
                 "Odds ratios above 1 mean higher odds of this outcome, below 1 lower odds."]
        overall_p = m["LR_p"]
    else:
        fit_line = (f"N = {n:,}   ·   R² = {m['r2']:.3f}   ·   adjusted R² = {m['adj_r2']:.3f}   ·   "
                    f"F({m['df'][0]}, {m['df'][1]}) = {m['F']:.2f}, {pval(m['F_p'])}")
        notes = [f"Outcome: {outcome_words} (average {float(y.mean()):,.2f})."]
        overall_p = m["F_p"]
    notes.append(fit_line)
    notes.append("95% CI: the range the true value is likely to be in. p below 0.05: a clear link, "
                 "with the other variables held the same.")
    title = (f"What goes with {outcome_words}" if logistic else f"What explains {outcome_words}")
    model = "Logistic regression" if logistic else "Linear regression"
    result = {
        "kind": "regression", "model": info["model"], "title": title, "row_var": f"~{outcome}:{'+'.join(predictors)}",
        "subtitle": f"{model} · {len(predictors)} explaining variable{'s' if len(predictors) != 1 else ''}",
        "col_vars": [], "nested": False, "stub": "Explaining variable",
        "banner": model,
        "header": [[{"text": "", "span": 1}, {"text": effect, "span": 1}, {"text": "95% CI from", "span": 1},
                    {"text": "95% CI to", "span": 1}, {"text": m["stat_label"], "span": 1},
                    {"text": "p", "span": 1}]],
        "groups": [1, 1, 1, 1, 1], "rows": rows, "value_type": "stats",
        "stat_columns": ["or" if logistic else "b", "or" if logistic else "b", "or" if logistic else "b",
                         "z", "p"],
        "notes": notes, "warnings": warnings, "tests": [], "weighted": False,
        "spec": {"outcome": outcome, "predictors": predictors, "event": info.get("event"),
                 "references": {t["var"]: t["ref"] for t in terms if t["kind"] == "category"}},
        "n": n, "overall_p": overall_p,
        "fit": {k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in m.items()
                if k in ("r2", "adj_r2", "F", "F_p", "pseudo_r2", "LR", "LR_p", "correct")},
    }
    result["interpretation"] = _reading(result, readings_terms, outcome_words, logistic, m, n, info)
    return result


def _r(v, digits=4):
    if v is None or not np.isfinite(v):
        return None
    return round(float(v), digits)


def _num(x):
    return f"{x:,.2f}" if abs(x) < 1000 else f"{x:,.0f}"


def _reading(result, terms, outcome_words, logistic, m, n, info):
    out = []
    if logistic:
        if m["LR_p"] < ALPHA:
            out.append(f"Together these variables clearly help predict {outcome_words} ({pval(m['LR_p'])}). "
                       f"Pseudo R² is {m['pseudo_r2']:.2f}: {_fit_words(m['pseudo_r2'], logistic)}.")
        else:
            out.append(f"Together these variables do not clearly predict {outcome_words} ({pval(m['LR_p'])}).")
    else:
        share = m["r2"]
        if m["F_p"] is not None and m["F_p"] < ALPHA:
            out.append(f"These variables explain {share:.0%} of the differences in “{outcome_words}” "
                       f"(R² = {share:.2f}, {pval(m['F_p'])}): {_fit_words(share, logistic)}.")
        else:
            out.append(f"Together these variables do not clearly explain “{outcome_words}” "
                       f"({pval(m['F_p'])}).")
    sig = sorted((t for t in terms if t["p"] < ALPHA), key=lambda t: t["p"])
    for t in sig[:6]:
        out.append(_term_words(t, outcome_words, logistic, info))
    if len(sig) > 6:
        out.append(f"{len(sig) - 6} more terms have a clear link; see the table.")
    unclear = list(dict.fromkeys(t["title"] for t in terms if t["p"] >= ALPHA
                                 and not any(s["var"] == t["var"] for s in sig)))
    if unclear:
        out.append("No clear link once the others are taken into account: " + ", ".join(unclear) + ".")
    out.append("A link in a survey does not by itself show that one thing causes the other.")
    return out


def _fit_words(v, logistic):
    if v is None:
        return "fit unknown"
    cuts = [0.02, 0.1, 0.2] if logistic else [0.02, 0.13, 0.26]
    if v < cuts[0]:
        return "they explain almost none of it"
    if v < cuts[1]:
        return "a small part is explained"
    if v < cuts[2]:
        return "a fair part is explained"
    return "a large part is explained"


def _term_words(t, outcome_words, logistic, info):
    """One clear link in a sentence. The outcome was named in the first sentence, so it is "the outcome" here."""
    p = pval(t["p"])
    if logistic:
        orr = t["value"]
        change = f"{(orr - 1):.0%} higher" if orr >= 1 else f"{(1 - orr):.0%} lower"
        if t["kind"] == "number":
            return f"Each 1 more of {t['title']} goes with {change} odds of the outcome (odds ratio {orr:.2f}, {p})."
        if orr >= 2:
            return (f"Compared with “{t['ref']}”, “{t['label']}” has {orr:.1f} times the odds of the outcome "
                    f"(odds ratio {orr:.2f}, {p}).")
        return (f"Compared with “{t['ref']}”, “{t['label']}” has {change} odds of the outcome "
                f"(odds ratio {orr:.2f}, {p}).")
    b = t["value"]
    word = "higher" if b > 0 else "lower"
    if t["kind"] == "number":
        return f"Each 1 more of {t['title']} goes with a {_num(abs(b))} {word} outcome on average ({p})."
    return f"Compared with “{t['ref']}”, “{t['label']}” is {_num(abs(b))} {word} on average ({p})."
