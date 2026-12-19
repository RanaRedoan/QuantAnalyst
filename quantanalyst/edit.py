"""Changing the data: edit cells, rename, labels, delete, compute and recode, with undo and a log.

Every change is a small dict ("op") such as {"op": "rename", "var": "q1", "to": "age"}. apply() checks
it, makes the change and writes a line in the log in a Stata-like form (`rename q1 age`). A project
keeps the ops, so opening the project makes the same changes to the original file again: the data
file itself is never changed unless the user saves it.

Undo keeps the state before each change. Thanks to pandas copy-on-write a saved state shares its
columns with the current data until one of them changes, so this costs little memory.
"""
from __future__ import annotations

import copy
import math
import re
from datetime import datetime

import numpy as np
import pandas as pd

from . import expr
from .data import (DataError, Dataset, Variable, _is_missing, _label_key, amount_profile, counted_value,
                   detect_kind, format_value, is_numeric, looks_like_multi_select)

MAX_UNDO = 60
NAME_RULE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")


# ---- history -----------------------------------------------------------------------------------
def _history(ds: Dataset) -> dict:
    if not hasattr(ds, "history"):
        ds.history = {"log": [], "undo": [], "redo": [], "opened": datetime.now().isoformat(timespec="seconds"),
                      "start": {"n_rows": ds.n_rows, "n_cols": ds.n_cols}, "version": 0, "saved": 0}
    return ds.history


def _snapshot(ds: Dataset) -> dict:
    return {"df": ds.df.copy(deep=False), "variables": copy.deepcopy(ds.variables),
            "mr_sets": copy.deepcopy(ds.mr_sets), "groupings": copy.deepcopy(ds.groupings),
            "grouped": dict(ds.grouped), "hidden": set(ds.hidden), "weight": ds.weight,
            "label_sets": dict(ds.label_sets)}


def _restore(ds: Dataset, snap: dict):
    ds.df = snap["df"].copy(deep=False)
    ds.variables = copy.deepcopy(snap["variables"])
    ds.mr_sets = copy.deepcopy(snap["mr_sets"])
    ds.groupings = copy.deepcopy(snap["groupings"])
    ds.grouped = dict(snap["grouped"])
    ds.hidden = set(snap["hidden"])
    ds.weight = snap["weight"]
    ds.label_sets = dict(snap["label_sets"])


def mark_saved(ds: Dataset):
    """The changes so far are kept: in a saved data file or in a saved project."""
    h = _history(ds)
    h["saved"] = h["version"]


def unsaved(ds: Dataset) -> bool:
    h = _history(ds)
    return bool(h["log"]) and h["version"] != h["saved"]


def history_info(ds: Dataset) -> dict:
    h = _history(ds)
    return {"n": len(h["log"]), "unsaved": unsaved(ds),
            "undo": h["undo"][-1][1]["summary"] if h["undo"] else None,
            "redo": h["redo"][-1][1]["summary"] if h["redo"] else None}


def log_entries(ds: Dataset) -> list[dict]:
    return [{"time": e["time"], "cmd": e["cmd"], "summary": e["summary"]} for e in _history(ds)["log"]]


def apply(ds: Dataset, op: dict, when: str | None = None) -> dict:
    """Make one change. Returns the log entry plus what changed, for the window."""
    h = _history(ds)
    kind = (op or {}).get("op")
    fn = OPS.get(kind)
    if not fn:
        raise DataError(f"Unknown change “{kind}”.")
    before = _snapshot(ds)
    try:
        result = fn(ds, op) or {}
    except Exception:
        _restore(ds, before)
        raise
    entry = {"time": when or datetime.now().isoformat(timespec="seconds"), "op": op,
             "cmd": result.pop("cmd"), "summary": result.pop("summary")}
    h["log"].append(entry)
    h["undo"].append((before, entry))
    del h["undo"][:-MAX_UNDO]
    h["redo"].clear()
    h["version"] += 1
    return {"entry": {k: entry[k] for k in ("time", "cmd", "summary")}, **result}


def undo(ds: Dataset) -> dict:
    h = _history(ds)
    if not h["undo"]:
        raise DataError("There is nothing to undo.")
    before, entry = h["undo"].pop()
    h["redo"].append((_snapshot(ds), entry))
    _restore(ds, before)
    if h["log"] and h["log"][-1] is entry:
        h["log"].pop()
    h["version"] += 1
    return {"summary": entry["summary"]}


def redo(ds: Dataset) -> dict:
    h = _history(ds)
    if not h["redo"]:
        raise DataError("There is nothing to redo.")
    after, entry = h["redo"].pop()
    h["undo"].append((_snapshot(ds), entry))
    _restore(ds, after)
    h["log"].append(entry)
    h["version"] += 1
    return {"summary": entry["summary"]}


def replay(ds: Dataset, edits: list[dict]) -> list[str]:
    """Make a project's saved changes again on the freshly opened data. Returns what failed."""
    warnings = []
    for e in edits or []:
        try:
            apply(ds, e.get("op") or {}, when=e.get("time"))
        except DataError as err:
            warnings.append(f"A saved change could not be made again ({e.get('cmd', '')}): {err}")
    # opening a project should not offer to undo the changes one by one from before it was saved
    h = _history(ds)
    h["undo"].clear()
    h["redo"].clear()
    mark_saved(ds)  # the project holds them
    return warnings


def log_text(ds: Dataset, app_version: str = "") -> str:
    h = _history(ds)
    start = h["start"]
    lines = [f"QuantAnalyst{(' ' + app_version) if app_version else ''} log of changes",
             f"Data:    {ds.name}",
             f"Opened:  {h['opened'].replace('T', ' ')}  ({start['n_rows']:,} rows, {start['n_cols']:,} variables)",
             f"Now:     {ds.n_rows:,} rows, {ds.n_cols:,} variables",
             f"Written: {datetime.now().isoformat(timespec='seconds').replace('T', ' ')}",
             ""]
    if not h["log"]:
        lines.append("No changes were made to the data.")
    for e in h["log"]:
        t = e["time"].replace("T", " ")
        cmd = e["cmd"].split("\n")
        lines.append(f"[{t}]  {cmd[0]}")
        lines.extend(f"{' ' * 23}{c}" for c in cmd[1:])
    return "\n".join(lines) + "\n"


# ---- describing a column again after it changed ----------------------------------------------------
def refresh(ds: Dataset, name: str, keep_kind: bool = True):
    v = ds.variables[name]
    s = ds.df[name]
    detected = detect_kind(s, v.value_labels)
    v.detected_kind = detected
    if not keep_kind or (v.kind == "numeric" and not is_numeric(s)) or \
            (v.kind == "date" and detected != "date") or (detected == "date" and v.kind != "date"):
        v.kind = detected
    v.dtype = str(s.dtype)
    v.n_missing = int(s.isna().sum())
    v.n_unique = int(s.nunique(dropna=True))
    v.counted = counted_value(s, v.value_labels)
    v.code_list = looks_like_multi_select(s)
    v.amounts, v.special_codes = amount_profile(s, v.value_labels, v.kind)
    if name in ds.grouped:
        if is_numeric(s):
            ds._make_grouped(name)
        else:
            ds._drop_grouped(name)
            ds.groupings.pop(name, None)


def _refresh_all(ds: Dataset):
    for name in list(ds.variables):
        if name not in ds.hidden:
            refresh(ds, name)


def _check_new_name(ds: Dataset, name: str, allow: str | None = None) -> str:
    name = (name or "").strip()
    if not name:
        raise DataError("Enter a name for the variable.")
    if not NAME_RULE.match(name):
        raise DataError(f"“{name}” can't be a variable name. Use letters, digits and _ only "
                        "(at most 32, starting with a letter), e.g. age_group.")
    if name.lower() in ("_n", "_N".lower()) or name.lower() in expr.FUNCTIONS:
        raise DataError(f"“{name}” is a reserved word. Choose another name.")
    clash = [c for c in ds.df.columns if c.lower() == name.lower() and c != allow]
    if clash:
        raise DataError(f"There is already a variable called “{clash[0]}”.")
    return name


def _var(ds: Dataset, name: str) -> Variable:
    if name in ds.hidden:
        raise DataError(f"There is no variable called “{name}”.")
    return ds.var(name)


def _q(text: str) -> str:
    return '"' + str(text).replace('"', "'") + '"'


def _name_ref(name: str) -> str:
    return name if NAME_RULE.match(name) else f"`{name}`"


def _put_column(ds: Dataset, name: str, values: pd.Series, after: str | None = None):
    """Add a new column, right after another variable if given, else at the end (before helper copies)."""
    cols = [c for c in ds.df.columns]
    ds.df[name] = values.to_numpy() if isinstance(values, pd.Series) else values
    visible = [c for c in cols if c not in ds.hidden]
    pos = (visible.index(after) + 1) if after in visible else len(visible)
    order = visible[:pos] + [name] + visible[pos:] + [c for c in cols if c in ds.hidden]
    ds.df = ds.df[order]
    old = ds.variables
    var = Variable(name=name)
    ds.variables = {c: (old[c] if c in old else var) for c in order}


# ---- one cell -------------------------------------------------------------------------------------
def parse_value(ds: Dataset, name: str, text) -> object:
    """What the user typed into a cell, as a value for that column. Labels may be typed instead of codes."""
    v = ds.var(name)
    s = ds.df[name]
    if text is None or (isinstance(text, float) and math.isnan(text)):
        return np.nan
    raw = str(text).strip()
    if raw in ("", "."):
        return pd.NaT if pd.api.types.is_datetime64_any_dtype(s) else np.nan
    if pd.api.types.is_bool_dtype(s):
        low = raw.lower()
        if low in ("1", "true", "yes"):
            return True
        if low in ("0", "false", "no"):
            return False
        raise DataError(f"{v.name} holds Yes/No values: type Yes or No.")
    if pd.api.types.is_datetime64_any_dtype(s):
        try:
            return pd.Timestamp(raw)
        except ValueError:
            raise DataError(f"“{raw}” is not a date. Type it like 2024-01-31.") from None
    if is_numeric(s):
        for code, label in v.value_labels.items():
            if str(label).strip().lower() == raw.lower():
                return float(code)
        try:
            return float(raw.replace(",", ""))
        except ValueError:
            pass
        hint = ""
        if v.value_labels:
            hint = " Codes: " + ", ".join(f"{format_value(k)} = {t}" for k, t in list(v.value_labels.items())[:6])
        raise DataError(f"{v.name} holds numbers, so “{raw}” can't go there.{hint}")
    return raw


def op_set_cell(ds: Dataset, op: dict) -> dict:
    name = op.get("var", "")
    v = _var(ds, name)
    try:
        row = int(op.get("row"))
    except (TypeError, ValueError):
        raise DataError("Row number is missing.") from None
    if not 0 <= row < ds.n_rows:
        raise DataError(f"There is no row {row + 1}.")
    value = parse_value(ds, name, op.get("value"))
    s = ds.df[name]
    old = s.iloc[row]
    if isinstance(value, float) and pd.api.types.is_integer_dtype(s):
        if math.isnan(value) or not value.is_integer():
            ds.df[name] = s.astype(float)
        else:
            value = int(value)
    elif isinstance(value, float) and math.isnan(value) and pd.api.types.is_bool_dtype(s):
        ds.df[name] = s.astype(object)
    col = ds.df.columns.get_loc(name)
    ds.df.iloc[row, col] = value
    refresh(ds, name)
    shown = "." if _is_missing(value) or value is pd.NaT else (
        _q(value) if isinstance(value, str) else format_value(value))
    was = "." if _is_missing(old) else format_value(old)
    return {"cmd": f"replace {_name_ref(name)} = {shown} in {row + 1}",
            "summary": f"{v.name}, row {row + 1}: {was} → {shown.strip(chr(34))}", "changed": [name]}


# ---- names and labels -------------------------------------------------------------------------------
def op_rename(ds: Dataset, op: dict) -> dict:
    old = op.get("var", "")
    _var(ds, old)
    new = _check_new_name(ds, op.get("to", ""), allow=old)
    if new == old:
        raise DataError("The new name is the same as the old one.")
    ds.df = ds.df.rename(columns={old: new})
    ds.variables = {(new if k == old else k): v for k, v in ds.variables.items()}
    ds.variables[new].name = new
    for st in ds.mr_sets.values():
        st["members"] = [new if m == old else m for m in st["members"]]
        if st.get("parent") == old:
            st["parent"] = new
        if st.get("source") == old:
            st["source"] = new
    if old in ds.groupings:
        ds.groupings[new] = ds.groupings.pop(old)
    if old in ds.grouped:
        ds.grouped[new] = ds.grouped.pop(old)
    if ds.weight == old:
        ds.weight = new
    if old in ds.label_sets:
        ds.label_sets[new] = ds.label_sets.pop(old)
    return {"cmd": f"rename {_name_ref(old)} {new}", "summary": f"Renamed {old} to {new}",
            "renamed": {old: new}}


def op_label(ds: Dataset, op: dict) -> dict:
    name = op.get("var", "")
    v = _var(ds, name)
    label = str(op.get("label") or "").strip()
    if len(label) > 2000:
        raise DataError("The label is too long.")
    v.label = label
    return {"cmd": f"label variable {_name_ref(name)} {_q(label)}",
            "summary": f"Label of {name}: {label or '(none)'}", "changed": [name]}


def _clean_labels(ds: Dataset, name: str, pairs) -> dict:
    out = {}
    for i, pair in enumerate(pairs or [], start=1):
        if isinstance(pair, dict):
            code, label = pair.get("code"), pair.get("label")
        else:
            code, label = pair[0], pair[1]
        code_t, label = str(code if code is not None else "").strip(), str(label or "").strip()
        if not code_t and not label:
            continue
        if not label:
            raise DataError(f"Line {i}: write a label for code {code_t}.")
        try:
            f = float(code_t)
        except ValueError:
            raise DataError(f"Line {i}: value labels are for numbers; “{code_t}” is not a number.") from None
        if math.isnan(f):
            raise DataError(f"Line {i}: a code must be a number.")
        key = _label_key(f)
        if key in out:
            raise DataError(f"Code {code_t} has two labels.")
        out[key] = label
    return out


def op_value_labels(ds: Dataset, op: dict) -> dict:
    name = op.get("var", "")
    v = _var(ds, name)
    if not is_numeric(ds.df[name]):
        raise DataError(f"{name} holds text, and value labels are only for number codes. "
                        "Recode it into numbers first.")
    labels = _clean_labels(ds, name, op.get("labels"))
    v.value_labels = labels
    if name not in ds.label_sets and labels:
        ds.label_sets[name] = name
    if v.kind == "numeric" and labels and v.detected_kind != "numeric":
        v.kind = "categorical"
    refresh(ds, name, keep_kind=not labels or v.kind != "numeric")
    pairs = " ".join(f"{format_value(k)} {_q(t)}" for k, t in labels.items())
    lname = ds.label_sets.get(name, name)
    cmd = (f"label define {lname} {pairs}, replace\nlabel values {_name_ref(name)} {lname}" if labels
           else f"label values {_name_ref(name)} .")
    return {"cmd": cmd, "summary": f"Value labels of {name} ({len(labels)})", "changed": [name]}


# ---- deleting ---------------------------------------------------------------------------------------
def op_drop_vars(ds: Dataset, op: dict) -> dict:
    names = [n for n in dict.fromkeys(op.get("vars") or [])]
    if not names:
        raise DataError("Choose the variables to delete.")
    for n in names:
        _var(ds, n)
    if len(names) >= ds.n_cols:
        raise DataError("At least one variable must stay.")
    for n in names:
        ds._drop_grouped(n)
        ds.groupings.pop(n, None)
        ds.label_sets.pop(n, None)
        if ds.weight == n:
            ds.weight = None
    ds.df = ds.df.drop(columns=names)
    for n in names:
        ds.variables.pop(n, None)
    gone = set(names)
    for key in list(ds.mr_sets):
        st = ds.mr_sets[key]
        if st.get("source") in gone:
            del ds.mr_sets[key]
            continue
        st["members"] = [m for m in st["members"] if m not in gone]
        if st.get("parent") in gone:
            st["parent"] = None
        if st["kind"] == "dummies" and len(st["members"]) < 2:
            del ds.mr_sets[key]
    shown = " ".join(_name_ref(n) for n in names)
    return {"cmd": f"drop {shown}", "summary": f"Deleted {names[0]}" if len(names) == 1
            else f"Deleted {len(names)} variables", "dropped": names}


def _ranges(rows: list[int]) -> str:
    rows = sorted(set(rows))
    parts, i = [], 0
    while i < len(rows):
        j = i
        while j + 1 < len(rows) and rows[j + 1] == rows[j] + 1:
            j += 1
        parts.append(str(rows[i]) if i == j else f"{rows[i]}/{rows[j]}")
        i = j + 1
    return " ".join(parts)


def op_drop_rows(ds: Dataset, op: dict) -> dict:
    cond = (op.get("if") or "").strip()
    if cond:
        mask = expr.condition(ds, cond).to_numpy()
        cmd = f"drop if {cond}"
    else:
        rows = op.get("rows") or []
        try:
            rows = sorted({int(r) for r in rows})
        except (TypeError, ValueError):
            raise DataError("Row numbers are not valid.") from None
        if not rows:
            raise DataError("Choose the rows to delete.")
        if rows[0] < 0 or rows[-1] >= ds.n_rows:
            raise DataError("Some of these rows don't exist.")
        mask = np.zeros(ds.n_rows, dtype=bool)
        mask[rows] = True
        cmd = f"drop in {_ranges([r + 1 for r in rows])}"
    n = int(mask.sum())
    if n == 0:
        raise DataError("No rows match, so nothing was deleted.")
    if n == ds.n_rows:
        raise DataError("That would delete every row. At least one row must stay.")
    ds.df = ds.df.loc[~mask].reset_index(drop=True)
    _refresh_all(ds)
    return {"cmd": cmd, "summary": f"Deleted {n:,} row{'s' if n != 1 else ''}", "rows_deleted": n}


# ---- new variables: formulas, if / else, recode ---------------------------------------------------------
def _target(ds: Dataset, op: dict) -> tuple[str, bool]:
    """The variable to write to, and whether it exists already (replace) or is new (generate)."""
    name = (op.get("name") or "").strip()
    exists = name in ds.df.columns and name not in ds.hidden
    if op.get("replace"):
        if not exists:
            raise DataError(f"There is no variable called “{name}” to replace.")
        return name, True
    if exists:
        raise DataError(f"There is already a variable called “{name}”. Choose another name, "
                        "or tick “Replace the values of an existing variable”.")
    return _check_new_name(ds, name), False


def _fit(ds: Dataset, name: str, values: pd.Series, exists: bool) -> pd.Series:
    """New values in the form of the existing column, so a text result can't land in a number column."""
    if not exists:
        return values
    s = ds.df[name]
    k = expr.result_kind(values)
    if values.notna().any():
        if is_numeric(s) and k != "numeric":
            raise DataError(f"{name} holds numbers, but this gives {'text' if k == 'text' else 'dates'}.")
        if pd.api.types.is_datetime64_any_dtype(s) and k != "date":
            raise DataError(f"{name} holds dates, but this gives something else.")
        if not is_numeric(s) and not pd.api.types.is_datetime64_any_dtype(s) and k == "numeric":
            values = values.map(lambda x: None if _is_missing(x) else format_value(x)).astype(object)
    return values


def plan_compute(ds: Dataset, op: dict) -> dict:
    """Work out a formula or if/else change without making it (also used for the live preview)."""
    name, exists = _target(ds, op) if op.get("name") else ("", False)
    cases = op.get("cases")
    used: list[str] = []
    labels = {}
    if cases is not None:
        values = None
        done = pd.Series(False, index=ds.df.index)
        for i, c in enumerate(cases, start=1):
            cond = (c.get("if") or "").strip()
            if not cond:
                raise DataError(f"Condition {i} is empty.")
            val_text = str(c.get("value") if c.get("value") is not None else "").strip()
            if not val_text:
                raise DataError(f"Condition {i}: enter the value to give.")
            try:
                mask = expr.condition(ds, cond)
                val, u = expr.compute(ds, val_text)
            except expr.FormulaError as e:
                raise DataError(f"Condition {i}: {e}") from None
            for x in u + _used(ds, cond):
                if x not in used:
                    used.append(x)
            if values is None:
                values = pd.Series(np.nan, index=ds.df.index, dtype=object if expr.result_kind(val) == "text"
                                   else "datetime64[ns]" if expr.result_kind(val) == "date" else float)
            elif expr.result_kind(val) != expr.result_kind(values) and values.notna().any() and val.notna().any():
                raise DataError(f"Condition {i}: all values must be numbers, or all text.")
            take = (mask & ~done).to_numpy()
            if values.dtype != object and expr.result_kind(val) == "text":
                values = values.astype(object)
            values[take] = val[take].to_numpy()
            done |= mask
            if (c.get("label") or "").strip():
                try:
                    labels[_label_key(float(val_text))] = c["label"].strip()
                except ValueError:
                    raise DataError(f"Condition {i}: labels are for number values; "
                                    f"“{val_text}” is not a number.") from None
        other = op.get("else")
        rest = ~done.to_numpy()
        if other is not None and str(other.get("value", "")).strip() not in ("", "."):
            try:
                val, u = expr.compute(ds, str(other["value"]))
            except expr.FormulaError as e:
                raise DataError(f"Otherwise: {e}") from None
            if values.dtype != object and expr.result_kind(val) == "text":
                values = values.astype(object)
            values[rest] = val[rest].to_numpy()
            if (other.get("label") or "").strip():
                try:
                    labels[_label_key(float(str(other["value"])))] = other["label"].strip()
                except ValueError:
                    raise DataError("Otherwise: labels are for number values.") from None
            matched = np.ones(len(values), dtype=bool)
        else:
            matched = done.to_numpy()
        if values is None:
            raise DataError("Add at least one condition.")
        values = expr.as_storage(values)
    else:
        text = (op.get("expr") or "").strip()
        try:
            values, used = expr.compute(ds, text)
            values = expr.as_storage(values)
            cond = (op.get("if") or "").strip()
            if cond:
                mask = expr.condition(ds, cond).to_numpy()
                used += [u for u in _used(ds, cond) if u not in used]
            else:
                mask = np.ones(ds.n_rows, dtype=bool)
        except expr.FormulaError:
            raise
        matched = mask
        values = values.copy()
        if values.dtype == object:
            values[~mask] = np.nan
        else:
            values = values.where(mask)
    if name and exists:
        values = _fit(ds, name, values, True)
        old = ds.df[name]
        # rows not covered keep their old values (Stata's replace … if …)
        new = old.copy()
        if is_numeric(old) and pd.api.types.is_integer_dtype(old):
            new = new.astype(float)
        if not is_numeric(old) and not pd.api.types.is_datetime64_any_dtype(old):
            new = new.astype(object)
        new[matched] = values[matched].to_numpy()
        values = new
        changed = int((~(_same(old, new))).sum())
    else:
        changed = int(pd.Series(values).notna().sum())
    return {"name": name, "exists": exists, "values": values, "used": used, "labels": labels,
            "matched": int(np.asarray(matched).sum()), "changed": changed}


def _used(ds, cond: str) -> list[str]:
    ctx = expr.Context(ds)
    try:
        expr.evaluate(expr.parse(cond), ctx)
    except DataError:
        return []
    return ctx.used


def _same(a: pd.Series, b: pd.Series) -> pd.Series:
    both_na = a.isna().to_numpy() & b.isna().to_numpy()
    eq = np.array([x == y for x, y in zip(a.tolist(), b.tolist())], dtype=bool)
    return pd.Series(both_na | eq, index=a.index)


def op_compute(ds: Dataset, op: dict) -> dict:
    p = plan_compute(ds, op)
    name, exists = p["name"], p["exists"]
    if not name:
        raise DataError("Enter a name for the variable.")
    label = (op.get("label") or "").strip()
    if exists:
        ds.df[name] = p["values"].to_numpy()
        v = ds.variables[name]
        if p["labels"]:
            v.value_labels.update(p["labels"])
        if label:
            v.label = label
        refresh(ds, name)
        verb = "replace"
    else:
        after = op.get("after") if op.get("after") in ds.df.columns else None
        _put_column(ds, name, p["values"], after=after)
        v = ds.variables[name]
        v.label = label
        v.value_labels = dict(p["labels"])
        refresh(ds, name, keep_kind=False)
        verb = "generate"
    lines = []
    if op.get("cases") is not None:
        for i, c in enumerate(op["cases"]):
            w = verb if i == 0 and not exists else "replace"
            before = " | ".join(f"({x['if']})" for x in op["cases"][:i])
            lines.append(f"{w} {name} = {c['value']} if " + (f"({c['if']}) & !({before})" if before else c["if"]))
        other = op.get("else")
        if other is not None and str(other.get("value", "")).strip() not in ("", "."):
            conds = " | ".join(f"({c['if']})" for c in op["cases"])
            lines.append(f"replace {name} = {other['value']} if !({conds})")
    else:
        cond = (op.get("if") or "").strip()
        lines.append(f"{verb} {name} = {op['expr']}" + (f" if {cond}" if cond else ""))
    if label:
        lines.append(f"label variable {name} {_q(label)}")
    if p["labels"]:
        pairs = " ".join(f"{format_value(k)} {_q(t)}" for k, t in v.value_labels.items())
        lines.append(f"label define {name} {pairs}, replace")
        lines.append(f"label values {name} {name}")
    if not exists and v.value_labels:
        ds.label_sets[name] = name
    what = "Changed" if exists else "New variable"
    return {"cmd": "\n".join(lines), "summary": f"{what} {name}", "changed": [name],
            "new": None if exists else name}


# recode: rules such as 18/24 = 1 "18 to 24", missing = 9, else = copy
RANGE = re.compile(r"^(min|lowest|lo|-?\d+(?:\.\d+)?)/(max|highest|hi|-?\d+(?:\.\d+)?)$", re.I)


def _parse_old(spec: str, numeric: bool) -> list:
    """Old values of a recode rule: 1 · 1 2 3 · 18/24 · 18 to 24 · min/17 · 60/max · missing (numbers);
    Dhaka, Khulna (text, separated by commas)."""
    spec = (spec or "").strip()
    if not spec:
        raise DataError("Write the old value(s) for each rule.")
    out = []
    if not numeric:
        for p in spec.split(","):
            p = p.strip().strip('"').strip("'").strip("“”")
            if p.lower() in ("missing", "."):
                out.append(("missing",))
            elif p:
                out.append(("text", p))
    else:
        norm = re.sub(r"\s*/\s*", "/", re.sub(r"\s+(to|thru)\s+", "/", spec, flags=re.I))
        for p in re.split(r"[,;\s]+", norm):
            if not p:
                continue
            if p.lower() in ("missing", ".", "sysmis"):
                out.append(("missing",))
                continue
            m = RANGE.match(p)
            if m:
                a, b = m.group(1).lower(), m.group(2).lower()
                lo = -math.inf if a in ("min", "lowest", "lo") else float(a)
                hi = math.inf if b in ("max", "highest", "hi") else float(b)
                if lo > hi:
                    raise DataError(f"In “{p}” the first number is bigger than the second.")
                out.append(("range", lo, hi))
            else:
                out.append(("value", _num(p)))
    if not out:
        raise DataError("Write the old value(s) for each rule.")
    return out


def _num(text: str) -> float:
    try:
        return float(text.strip())
    except ValueError:
        raise DataError(f"“{text.strip()}” is not a number. Use numbers, ranges like 18/24, min/17, "
                        "60/max, or the word missing.") from None


def plan_recode(ds: Dataset, op: dict) -> dict:
    src = op.get("var", "")
    v = _var(ds, src)
    s = ds.df[src]
    numeric = is_numeric(s)
    into = (op.get("into") or "").strip()
    if into:
        into = _check_new_name(ds, into)
    rules = []
    for i, r in enumerate(op.get("rules") or [], start=1):
        old_t, new_t = str(r.get("old") or "").strip(), str(r.get("new") if r.get("new") is not None else "").strip()
        if not old_t and not new_t:
            continue
        try:
            olds = _parse_old(old_t, numeric)
        except DataError as e:
            raise DataError(f"Rule {i}: {e}") from None
        if new_t in ("", "."):
            new = None
        else:
            try:
                new = float(new_t)
            except ValueError:
                new = new_t.strip('"').strip("'")
        rules.append({"olds": olds, "new": new, "label": (r.get("label") or "").strip(), "old": old_t, "new_t": new_t})
    if not rules:
        raise DataError("Add at least one rule, such as 1 → 0.")
    new_text = any(isinstance(r["new"], str) for r in rules)
    new_num = any(isinstance(r["new"], float) for r in rules)
    if new_text and new_num:
        raise DataError("New values must all be numbers or all be text.")
    other = op.get("else") or "copy"
    if not into and numeric and new_text:
        raise DataError(f"{src} holds numbers, so it can't get text values. Recode into a new variable.")
    if other == "copy" and new_num and not numeric and into:
        raise DataError("The old values are text and the new ones numbers, so “all other values” can't "
                        "be copied. Choose “become missing”, or add a rule for every value.")
    out = pd.Series(np.nan, index=s.index, dtype=object)
    done = np.zeros(len(s), dtype=bool)
    nums = pd.to_numeric(s, errors="coerce") if numeric else None
    texts = None if numeric else s.map(lambda x: None if _is_missing(x) else format_value(x).strip().lower())
    miss = s.isna().to_numpy()
    counts = []
    for r in rules:
        m = np.zeros(len(s), dtype=bool)
        for o in r["olds"]:
            if o[0] == "missing":
                m |= miss
            elif o[0] == "value":
                m |= (nums == o[1]).fillna(False).to_numpy()
            elif o[0] == "range":
                m |= ((nums >= o[1]) & (nums <= o[2])).fillna(False).to_numpy()
            else:
                m |= (texts == o[1].lower()).fillna(False).to_numpy()
        take = m & ~done
        out[take] = r["new"]
        done |= m
        counts.append(int(take.sum()))
    rest = ~done
    if other == "copy":
        out[rest & ~miss] = s[rest & ~miss].to_numpy()
    if new_text or (not numeric and other == "copy"):
        values = out.map(lambda x: None if _is_missing(x) else (x if isinstance(x, str) else format_value(x)))
        values = values.astype(object).where(values.notna(), np.nan)
    else:
        values = pd.to_numeric(out, errors="coerce").astype(float)
    labels = {}
    for r in rules:
        if r["label"]:
            if not isinstance(r["new"], float):
                raise DataError(f"“{r['label']}”: labels are for number values.")
            labels[_label_key(r["new"])] = r["label"]
    return {"src": src, "into": into, "values": values, "labels": labels, "rules": rules, "counts": counts,
            "rest": int((rest & ~miss).sum()), "other": other, "label": v.label}


def op_recode(ds: Dataset, op: dict) -> dict:
    p = plan_recode(ds, op)
    src, into = p["src"], p["into"]
    v = ds.variables[src]
    if into:
        _put_column(ds, into, p["values"], after=src)
        nv = ds.variables[into]
        nv.label = (op.get("label") or "").strip() or v.label
        keep = {k: t for k, t in v.value_labels.items()} if p["other"] == "copy" and is_numeric(ds.df[src]) else {}
        nv.value_labels = {**{k: t for k, t in keep.items() if k not in _new_codes(p)}, **p["labels"]}
        if nv.value_labels:
            ds.label_sets[into] = into
        refresh(ds, into, keep_kind=False)
        target = into
    else:
        old = ds.df[src]
        ds.df[src] = p["values"].to_numpy()
        if p["labels"] or any(r["new"] is not None for r in p["rules"]):
            # codes that were recoded away lose their labels, new codes get theirs
            gone = {_label_key(o[1]) for r in p["rules"] for o in r["olds"] if o[0] == "value"}
            kept = {k: t for k, t in v.value_labels.items() if k not in gone or k in _new_codes(p)}
            v.value_labels = {**kept, **p["labels"]}
        refresh(ds, src)
        del old
        target = src
    parts = []
    for r in p["rules"]:
        new = "." if r["new"] is None else (_q(r["new"]) if isinstance(r["new"], str) else format_value(r["new"]))
        lab = f" {_q(r['label'])}" if r["label"] else ""
        parts.append(f"({r['old']} = {new}{lab})")
    parts.append("(else = copy)" if p["other"] == "copy" else "(else = .)")
    cmd = f"recode {_name_ref(src)} {' '.join(parts)}" + (f", generate({into})" if into else "")
    if into and (op.get("label") or "").strip():
        cmd += f"\nlabel variable {into} {_q(op['label'].strip())}"
    return {"cmd": cmd, "summary": f"Recoded {src}" + (f" into {into}" if into else ""),
            "changed": [target], "new": into or None}


def _new_codes(p) -> set:
    return {_label_key(r["new"]) for r in p["rules"] if isinstance(r["new"], float)}


OPS = {
    "set_cell": op_set_cell,
    "rename": op_rename,
    "label": op_label,
    "value_labels": op_value_labels,
    "drop_vars": op_drop_vars,
    "drop_rows": op_drop_rows,
    "compute": op_compute,
    "recode": op_recode,
}


# ---- previews for the dialogs -----------------------------------------------------------------------
def describe(ds: Dataset, values: pd.Series, labels: dict | None = None) -> dict:
    """A short description of a column of results: how many answered, and its range or top values."""
    n = len(values)
    valid = int(values.notna().sum())
    out = {"n": n, "valid": valid, "missing": n - valid, "kind": expr.result_kind(values)}
    if not valid:
        return out
    if out["kind"] == "numeric":
        x = pd.to_numeric(values, errors="coerce").dropna()
        uniq = pd.unique(x)
        out.update(min=float(x.min()), max=float(x.max()), mean=float(x.mean()), n_unique=int(len(uniq)))
        if len(uniq) <= 12:
            counts = x.value_counts().sort_index()
            out["top"] = [{"value": format_value(k), "label": (labels or {}).get(_label_key(k), ""),
                           "n": int(c)} for k, c in counts.items()]
    else:
        t = values.dropna().map(format_value)
        counts = t.value_counts()
        out["n_unique"] = int(len(counts))
        out["top"] = [{"value": k, "label": "", "n": int(c)} for k, c in counts.head(10).items()]
    return out


def preview_rows(ds: Dataset, values: pd.Series, used: list[str], k: int = 8, where=None) -> dict:
    cols = [c for c in used if c in ds.df.columns][:4]
    idx = np.flatnonzero(where) if where is not None else np.arange(len(values))
    idx = idx[:k]
    rows = []
    for i in idx:
        rows.append({"row": int(i) + 1, "inputs": [ds.value_text(c, ds.df[c].iloc[i]) for c in cols],
                     "value": format_value(values.iloc[i])})
    return {"columns": cols, "rows": rows}
