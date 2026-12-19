"""Reading data files and describing their variables.

A Dataset keeps the values exactly as stored in the file (codes such as 1, 2) and, next to
them, what each variable is called and what its codes mean (value labels such as 1 = Male).
"""
from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

# Extensions the app can open, grouped for the "Open file" dialog and the welcome screen.
FORMATS = {
    "Excel": [".xlsx", ".xlsm", ".xls"],
    "CSV / text": [".csv", ".tsv", ".txt"],
    "Stata": [".dta"],
    "SPSS": [".sav", ".zsav", ".por"],
    "SAS": [".sas7bdat", ".xpt"],
    "OpenDocument": [".ods"],
    "JSON": [".json"],
}
EXTENSIONS = [ext for group in FORMATS.values() for ext in group]
EXCEL_LIKE = {".xlsx", ".xlsm", ".xls", ".ods"}

KINDS = ("categorical", "numeric", "text", "date")
KIND_NAMES = {"categorical": "Categories", "numeric": "Numbers", "text": "Text", "date": "Date"}

# A numeric variable with at most this many different whole-number values is treated as
# categories (e.g. 1-5 ratings, 0/1 answers) unless the user says otherwise.
MAX_CODES_AS_CATEGORIES = 12
# A text variable with more different answers than this is open-ended text, not categories.
MAX_TEXT_CATEGORIES = 60


class DataError(Exception):
    """A problem with the file that the user can understand and fix."""


@dataclass
class Variable:
    name: str
    label: str = ""
    kind: str = "categorical"
    detected_kind: str = "categorical"
    value_labels: dict = field(default_factory=dict)
    dtype: str = ""
    n_missing: int = 0
    n_unique: int = 0
    counted: object = None  # for yes/no style variables: the value that means "selected"
    code_list: bool = False  # answers look like "1 3 5": can be split into a multiple-response set
    amounts: bool = False  # numbers that are amounts (age, income …), not codes such as 1 = Male
    special_codes: dict = field(default_factory=dict)  # labelled codes such as -99 "Don't know", left out of sums

    @property
    def title(self) -> str:
        return self.label or self.name

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "label": self.label,
            "title": self.title,
            "kind": self.kind,
            "detected_kind": self.detected_kind,
            "kind_name": KIND_NAMES[self.kind],
            "has_value_labels": bool(self.value_labels),
            "n_missing": self.n_missing,
            "n_unique": self.n_unique,
            "binary": self.counted is not None,
            "code_list": self.code_list,
            "dtype": self.dtype,
            "amounts": self.amounts,
            "special_codes": [{"value": k, "label": v} for k, v in self.special_codes.items()],
        }


class Dataset:
    def __init__(self, df: pd.DataFrame, name: str, path: str = "",
                 variable_labels: dict | None = None, value_labels: dict | None = None,
                 file_label: str = "", label_sets: dict | None = None):
        df = _numbers_as_numbers(df.copy())
        df.columns = _unique_names([str(c) for c in df.columns])
        df = df.reset_index(drop=True)
        self.df = df
        self.name = name
        self.path = path
        self.file_label = file_label
        self.label_sets = {str(k): str(v) for k, v in (label_sets or {}).items() if v}
        self.weight: str | None = None
        variable_labels = variable_labels or {}
        value_labels = value_labels or {}
        self.variables: dict[str, Variable] = {}
        for col in df.columns:
            s = df[col]
            labels = _clean_value_labels(value_labels.get(col) or {}, s)
            kind = detect_kind(s, labels)
            amounts, special = amount_profile(s, labels, kind)
            self.variables[col] = Variable(
                name=col,
                label=str(variable_labels.get(col) or "").strip(),
                kind=kind,
                detected_kind=kind,
                value_labels=labels,
                dtype=str(s.dtype),
                n_missing=int(s.isna().sum()),
                n_unique=int(s.nunique(dropna=True)),
            )
            self.variables[col].counted = counted_value(s, labels)
            self.variables[col].code_list = looks_like_multi_select(s)
            self.variables[col].amounts = amounts
            self.variables[col].special_codes = special
        # Multiple response sets are only made when the user asks for one: guessing from names
        # such as Q8_1, Q8_2 groups variables that are not one question.
        self.mr_sets: dict[str, dict] = {}
        self.sheet: str | None = None
        # numeric variables shown as ranges ("1 to 4 members"): name -> [{min, max, label}]
        self.groupings: dict[str, list[dict]] = {}
        self.grouped: dict[str, str] = {}  # name -> its hidden grouped copy, while groups are in use
        self.hidden: set[str] = set()

    # ---- facts -------------------------------------------------------------------------
    @property
    def n_rows(self) -> int:
        return len(self.df)

    @property
    def n_cols(self) -> int:
        return self.df.shape[1] - len(self.hidden)

    @property
    def columns(self) -> list[str]:
        """The file's own variables, without helper copies made for grouped tables."""
        return [c for c in self.df.columns if c not in self.hidden]

    def var(self, name: str) -> Variable:
        try:
            return self.variables[name]
        except KeyError:
            raise DataError(f"There is no variable called “{name}”.") from None

    def info(self) -> dict:
        return {
            "name": self.name,
            "path": self.path,
            "file_label": self.file_label,
            "n_rows": self.n_rows,
            "n_cols": self.n_cols,
            "weight": self.weight,
            "variables": [self._var_info(v) for n, v in self.variables.items() if n not in self.hidden],
            "mr_sets": [self.mr_info(k) for k in self.mr_sets],
            "history": self._history_info(),
        }

    def _history_info(self) -> dict:
        from . import edit, save  # edit and save import this module

        folder = str(Path(self.path).parent) if self.path else ""
        if Path(folder).name.startswith("quantanalyst-"):
            folder = ""  # a dropped file's temporary copy: not a folder the user knows
        return {**edit.history_info(self), "format": save.original_format(self), "folder": folder}

    def _var_info(self, v: Variable) -> dict:
        d = v.as_dict()
        d["numeric_storage"] = is_numeric(self.df[v.name])
        d["view"] = "groups" if v.name in self.grouped else ("summary" if v.kind == "numeric" else "table")
        d["groups"] = self.groupings.get(v.name)
        return d

    # ---- start page: what is in the file, and one variable's codebook ---------------------
    def overview(self) -> dict:
        """Facts about the file for the start page. Every number is counted from the data."""
        cols = self.columns
        n = self.n_rows
        kinds = {k: 0 for k in KIND_NAMES}
        for c in cols:
            kinds[self.variables[c].kind] += 1
        missing = [(c, self.variables[c].n_missing) for c in cols]
        cells = n * len(cols)
        empty = [c for c, m in missing if n and m == n]
        constant = [c for c in cols if self.variables[c].n_unique == 1 and self.variables[c].n_missing == 0]
        most = sorted([(c, m) for c, m in missing if 0 < m < n], key=lambda t: (-t[1], cols.index(t[0])))[:5]
        return {
            "kinds": kinds,
            "with_label": sum(1 for c in cols if self.variables[c].label),
            "with_value_labels": sum(1 for c in cols if self.variables[c].value_labels),
            "complete_vars": sum(1 for _, m in missing if m == 0),
            "answered_pct": (100.0 * (cells - sum(m for _, m in missing)) / cells) if cells else None,
            "empty": empty[:20], "n_empty": len(empty),
            "constant": constant[:20], "n_constant": len(constant),
            "most_missing": [{"name": c, "title": self.variables[c].title, "n_missing": m,
                              "pct": 100.0 * m / n} for c, m in most],
        }

    def codebook(self, name: str, limit: int = 60) -> dict:
        """One variable described like Stata's codebook: type, label set, valid/missing, and its
        codes with how many rows have each (not weighted: this describes the file itself)."""
        v = self.var(name)
        s = self.df[name]
        n = self.n_rows
        valid = int(s.notna().sum())
        out = {"name": v.name, "label": v.label, "title": v.title, "kind": v.kind,
               "kind_name": KIND_NAMES[v.kind], "dtype": str(s.dtype), "n": n,
               "valid": valid, "missing": n - valid, "n_unique": v.n_unique,
               "label_set": self.label_sets.get(name, ""), "n_value_labels": len(v.value_labels),
               "binary": v.counted is not None, "amounts": v.amounts,
               "storage": _storage_words(s, v.kind)}
        if v.kind == "numeric":
            x = self.numbers(name).dropna()
            if len(x):
                out["stats"] = {"mean": float(x.mean()), "sd": float(x.std()) if len(x) > 1 else None,
                                "min": float(x.min()), "median": float(x.median()), "max": float(x.max())}
            if v.special_codes:
                raw = pd.to_numeric(s, errors="coerce")
                out["special"] = [{"code": format_value(k), "label": t, "n": int((raw == float(k)).sum())}
                                  for k, t in v.special_codes.items()]
            return out
        if v.kind == "date":
            d = pd.to_datetime(s, errors="coerce").dropna()
            if len(d):
                out["first"], out["last"] = format_value(d.min()), format_value(d.max())
        keys = self.keys(name)
        counts = keys.value_counts()
        cats = self.categories(name)
        if v.kind == "text" or len(cats) > limit:
            if valid and v.n_unique == valid:
                out["all_unique"] = True  # an ID or free text: listing values tells nothing
                return out
            top = counts.head(10)
            labels = dict((_label_key(x), t) for x, t in cats)
            out["top"] = [{"code": "", "label": labels.get(k, format_value(k)), "n": int(c),
                           "pct": 100.0 * c / valid if valid else None} for k, c in top.items()]
            out["codes_shown"] = len(top)
            return out
        out["codes"] = []
        for x, text in cats:
            k = _label_key(x)
            c = int(counts.get(k, 0))
            code = format_value(x)
            labelled = bool(v.value_labels) and k in v.value_labels
            out["codes"].append({"code": code, "label": text if labelled else "", "n": c,
                                 "pct": 100.0 * c / valid if valid else None})
        return out

    # ---- showing a numeric variable as a full table, a summary, or ranges -----------------
    def set_view(self, name: str, mode: str):
        """table: one row per value · summary: mean, median, … · groups: the ranges set by the user."""
        v = self.var(name)
        if mode == "groups":
            if not self.groupings.get(name):
                raise DataError("Set the ranges first.")
            self._make_grouped(name)
            return
        self._drop_grouped(name)
        if mode == "summary":
            self.set_kind(name, "numeric")
        elif mode == "table":
            self.set_kind(name, "categorical" if v.kind == "numeric" else v.kind)
        else:
            raise DataError(f"Unknown view “{mode}”.")

    def set_groups(self, name: str, groups: list[dict]):
        """Ranges such as 1–4 "1 to 4 members", 5–6 "5 to 6 members" (both ends included)."""
        v = self.var(name)
        if not is_numeric(self.df[name]):
            raise DataError(f"“{v.title}” is not numeric, so it can't be grouped into ranges.")
        clean = []
        for i, g in enumerate(groups or [], start=1):
            try:
                lo, hi = float(g.get("min")), float(g.get("max"))
            except (TypeError, ValueError):
                raise DataError(f"Range {i}: enter a number for both From and To.") from None
            if math.isnan(lo) or math.isnan(hi):
                raise DataError(f"Range {i}: enter a number for both From and To.")
            if lo > hi:
                raise DataError(f"Range {i}: From ({format_value(lo)}) is bigger than To ({format_value(hi)}).")
            label = str(g.get("label") or "").strip() or f"{format_value(lo)} to {format_value(hi)}"
            clean.append({"min": _label_key(lo), "max": _label_key(hi), "label": label})
        if not clean:
            raise DataError("Add at least one range.")
        for a, b in zip(sorted(clean, key=lambda g: g["min"]), sorted(clean, key=lambda g: g["min"])[1:]):
            if b["min"] <= a["max"]:
                raise DataError(f"The ranges “{a['label']}” and “{b['label']}” overlap.")
        self.groupings[name] = clean
        self._make_grouped(name)

    def view_name(self, name: str) -> str:
        """The variable to use in tables: the grouped copy while groups are in use."""
        return self.grouped.get(name, name)

    def outside_groups(self, name: str) -> int:
        """How many answered values fall outside every range."""
        x = self.numbers(name)
        return int((x.notna() & self.df[self.grouped[name]].isna()).sum()) if name in self.grouped else 0

    def _make_grouped(self, name: str):
        v = self.var(name)
        groups = self.groupings[name]
        x = self.numbers(name)
        codes = pd.Series(np.nan, index=self.df.index)
        for i, g in enumerate(groups, start=1):
            codes[(x >= g["min"]) & (x <= g["max"])] = i
        new = self.grouped.get(name) or _free_name(f"{name}__grouped", self.df.columns)
        self.df[new] = codes
        labels = {i: g["label"] for i, g in enumerate(groups, start=1)}
        self.variables[new] = Variable(name=new, label=v.title, kind="categorical", detected_kind="categorical",
                                       value_labels=labels, dtype="float64",
                                       n_missing=int(codes.isna().sum()), n_unique=int(codes.nunique()))
        self.hidden.add(new)
        self.grouped[name] = new

    def _drop_grouped(self, name: str):
        new = self.grouped.pop(name, None)
        if new:
            self.df = self.df.drop(columns=[new])
            self.variables.pop(new, None)
            self.hidden.discard(new)

    # ---- multiple response sets ---------------------------------------------------------
    def add_mr_set(self, members: list[str], title: str = "", stem: str = "", parent: str = "") -> str:
        """Group yes/no variables that are the options of one select-all-that-apply question.

        parent: the question's own variable (b2 for options b2_1, b2_2 …), usually the answer string
        that survey tools save next to the options. Its label is the question; when it is not given,
        a variable named like the options' common stem is used."""
        members = [m for m in dict.fromkeys(members) if m in self.variables]
        if len(members) < 2:
            raise DataError("Choose at least two variables to combine.")
        bad = [self.variables[m].title for m in members if self.variables[m].counted is None]
        if bad:
            raise DataError("Each option of a multiple-response question needs exactly two values, "
                            "ticked or not, such as 1/0 or Yes/No. Not like that: "
                            + ", ".join(f"“{b}”" for b in bad[:5]) + ("…" if len(bad) > 5 else "") + ".")
        names = option_stems(members)
        if not stem:  # q8_5_1, q8_5_2 … -> q8_5: names the set and finds the question's label
            stem = next((n for n in names if n in self.variables and n not in members), names[0] if names else "")
        if parent and parent not in self.variables:
            raise DataError(f"There is no variable called “{parent}”.")
        if not parent:
            parent = next((n for n in [stem, *names] if n in self.variables and n not in members), "")
        if parent in members:
            parent = ""
        if not title:
            if parent:
                title = self.variables[parent].label or f"{parent} (select all that apply)"
            elif stem:
                title = f"{stem} (select all that apply)"
            else:
                title = _common_title([self.variables[m].title for m in members])
        base = "$" + re.sub(r"\W+", "_", parent or stem or title).strip("_")[:40]
        name, k = base, 2
        while name in self.mr_sets:
            name, k = f"{base}_{k}", k + 1
        self.mr_sets[name] = {"name": name, "title": title, "members": members, "stem": stem,
                              "kind": "dummies", "source": None, "parent": parent or None}
        return name

    def add_split_set(self, var: str) -> str:
        """A select-all question stored in one variable as codes separated by spaces ("1 3 5")."""
        v = self.var(var)
        tokens = split_tokens(self.df[var])
        codes = sorted({t for row in tokens if row for t in row}, key=_token_order)
        options = []
        for code in codes:
            key = _label_key(int(code)) if re.fullmatch(r"-?\d+", code) else code
            label = v.value_labels.get(key)
            dummy = f"{var}_{code}".replace("-", "_")
            if not label and dummy in self.variables and self.variables[dummy].label:
                label = self.variables[dummy].label
            options.append((code, label or code))
        title = f"{var}: {v.label}" if v.label else f"{var} (select all that apply)"
        name = "$" + re.sub(r"\W+", "_", var).strip("_")[:40]
        while name in self.mr_sets:
            name += "_"
        self.mr_sets[name] = {"name": name, "title": title, "members": [], "stem": var,
                              "kind": "split", "source": var, "options": options}
        return name

    def mr_matrix(self, name: str) -> tuple[list[str], np.ndarray]:
        """Option labels, and for every row which options were chosen (rows × options)."""
        st = self.mr_sets[name]
        if st["kind"] == "split":
            tokens = split_tokens(self.df[st["source"]])
            chosen = np.array([[bool(row) and code in row for code, _ in st["options"]] for row in tokens],
                              dtype=bool).reshape(len(tokens), len(st["options"]))
            return [label for _, label in st["options"]], chosen
        chosen = np.column_stack([self.selected(m) for m in st["members"]])
        titles = [self.variables[m].title for m in st["members"]]
        if len(set(titles)) < len(titles):  # same label on every option: show the names too
            titles = [m if t == m else f"{m}: {t}" for m, t in zip(st["members"], titles)]
        return titles, chosen

    def remove_mr_set(self, name: str):
        self.mr_sets.pop(name, None)

    def mr_info(self, name: str) -> dict:
        s = self.mr_sets[name]
        n = len(s["options"]) if s["kind"] == "split" else len(s["members"])
        return {"name": name, "title": s["title"], "members": s["members"], "n_options": n,
                "stem": s["stem"], "kind": s["kind"], "source": s.get("source"), "parent": s.get("parent")}

    def is_mr(self, name: str) -> bool:
        return name in self.mr_sets

    def title_of(self, name: str) -> str:
        return self.mr_sets[name]["title"] if name in self.mr_sets else self.var(name).title

    def selected(self, name: str) -> np.ndarray:
        """True where the respondent chose this option (missing counts as not chosen)."""
        v = self.var(name)
        s = self.df[name]
        if is_numeric(s) and isinstance(v.counted, (int, float)):
            return (pd.to_numeric(s, errors="coerce") == float(v.counted)).to_numpy()
        if v.counted == "__any__":
            return s.notna().to_numpy()
        return s.map(lambda x: not _is_missing(x) and _label_key(x) == v.counted).to_numpy()

    def set_kind(self, name: str, kind: str):
        if kind not in KINDS:
            raise DataError(f"Unknown variable type “{kind}”.")
        v = self.var(name)
        if kind == "numeric" and not is_numeric(self.df[name]):
            raise DataError(f"“{v.title}” contains text, so it can't be treated as numbers.")
        v.kind = kind

    def set_weight(self, name: str | None):
        if name:
            v = self.var(name)
            s = self.df[name]
            if not is_numeric(s):
                raise DataError(f"“{v.title}” is not numeric, so it can't be used as a weight.")
            if (s.dropna() < 0).any():
                raise DataError(f"“{v.title}” has negative values, so it can't be used as a weight.")
        self.weight = name or None

    def weights(self) -> pd.Series:
        """One weight per row: the weight variable (missing counts as 0), or 1 for everyone."""
        if self.weight:
            return pd.to_numeric(self.df[self.weight], errors="coerce").fillna(0.0).astype(float)
        return pd.Series(1.0, index=self.df.index)

    # ---- showing values ----------------------------------------------------------------
    def value_text(self, name: str, value, use_labels: bool = True) -> str:
        if _is_missing(value):
            return ""
        v = self.variables[name]
        if use_labels and v.value_labels:
            key = _label_key(value)
            if key in v.value_labels:
                return v.value_labels[key]
        return format_value(value)

    def rows(self, start: int, count: int, use_labels: bool = True) -> list[list[str]]:
        part = self.df.iloc[start:start + count]
        out = []
        cols = self.columns
        columns = [part[c].tolist() for c in cols]
        for i in range(len(part)):
            out.append([self.value_text(c, columns[j][i], use_labels) for j, c in enumerate(cols)])
        return out

    def categories(self, name: str) -> list[tuple[object, str]]:
        """The categories of a variable in a sensible order: (stored value, text to show).
        Labelled codes that nobody chose are included, so tables show them with 0."""
        v = self.var(name)
        s = self.df[name].dropna()
        values = list(pd.unique(s))
        if v.value_labels and is_numeric(self.df[name]):
            seen = {_label_key(x) for x in values}
            for code in v.value_labels:
                if code not in seen and isinstance(code, (int, float)):
                    values.append(code)
        values = _sorted_values(values)
        result, seen = [], set()
        for x in values:
            k = _label_key(x)
            if k in seen:
                continue
            seen.add(k)
            result.append((x, self.value_text(name, x)))
        return result

    def keys(self, name: str) -> pd.Series:
        """The variable's values as hashable keys that match categories() (NaN for missing)."""
        s = self.df[name]
        return s.map(lambda x: np.nan if _is_missing(x) else _label_key(x))

    def numbers(self, name: str) -> pd.Series:
        """The values as numbers for means, ranges and tests. Codes such as -99 "Don't know" are left out."""
        x = pd.to_numeric(self.df[name], errors="coerce").astype(float)
        v = self.variables.get(name)
        if v is not None and v.special_codes:
            x = x.mask(x.isin([float(k) for k in v.special_codes]))
        return x


# ---- reading files -----------------------------------------------------------------------
def excel_sheets(path: str | Path) -> list[str]:
    path = Path(path)
    if path.suffix.lower() not in EXCEL_LIKE:
        return []
    try:
        with pd.ExcelFile(path) as xf:
            return [str(s) for s in xf.sheet_names]
    except ImportError as e:
        raise DataError(_missing_reader(path)) from e
    except Exception as e:  # noqa: BLE001 — any reader error means the file can't be opened
        raise DataError(f"This Excel file could not be opened ({e}).") from e


def load(path: str | Path, sheet: str | None = None, display_name: str | None = None) -> Dataset:
    path = Path(path)
    ext = path.suffix.lower()
    name = display_name or path.name
    if ext not in EXTENSIONS:
        raise DataError(f"“{path.suffix or path.name}” files are not supported. "
                        f"Open one of: {', '.join(EXTENSIONS)}.")
    if not path.exists():
        raise DataError("The file could not be found.")
    try:
        if ext in (".dta", ".sav", ".zsav", ".por", ".sas7bdat", ".xpt"):
            return _load_readstat(path, ext, name)
        if ext in EXCEL_LIKE:
            df = pd.read_excel(path, sheet_name=sheet or 0)
            df = _tidy_frame(df)
            shown = f"{name} · {sheet}" if sheet else name
            ds = Dataset(df, shown, str(path))
            ds.sheet = sheet
            return ds
        if ext in (".csv", ".tsv", ".txt"):
            return Dataset(_tidy_frame(_read_text_table(path, ext)), name, str(path))
        if ext == ".json":
            try:
                df = pd.read_json(path)
            except ValueError:
                df = pd.read_json(path, lines=True)
            return Dataset(_tidy_frame(df), name, str(path))
    except DataError:
        raise
    except ImportError as e:
        raise DataError(_missing_reader(path)) from e
    except Exception as e:  # noqa: BLE001
        raise DataError(f"The file could not be read. It may be damaged or not really a "
                        f"{ext} file. ({type(e).__name__}: {e})") from e
    raise DataError("Unsupported file type.")


def _missing_reader(path: Path) -> str:
    return f"Reading {path.suffix} files needs an extra component that is not installed."


def _load_readstat(path: Path, ext: str, name: str) -> Dataset:
    import pyreadstat

    readers = {
        ".dta": pyreadstat.read_dta,
        ".sav": pyreadstat.read_sav,
        ".zsav": pyreadstat.read_sav,
        ".por": pyreadstat.read_por,
        ".sas7bdat": pyreadstat.read_sas7bdat,
        ".xpt": pyreadstat.read_xport,
    }
    kwargs = {}
    if ext in (".dta", ".sav", ".zsav", ".por"):
        kwargs["apply_value_formats"] = False
    df, meta = readers[ext](str(path), **kwargs)
    labels = dict(zip(meta.column_names, meta.column_labels or [None] * len(meta.column_names)))
    value_labels = dict(getattr(meta, "variable_value_labels", {}) or {})
    return Dataset(df, name, str(path), variable_labels=labels, value_labels=value_labels,
                   file_label=getattr(meta, "file_label", "") or "",
                   label_sets=dict(getattr(meta, "variable_to_label", {}) or {}))


def _read_text_table(path: Path, ext: str) -> pd.DataFrame:
    raw = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise DataError("The text encoding of this file was not recognised.")
    if ext == ".tsv":
        sep = "\t"
    else:
        sample = text[:20000]
        try:
            sep = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            sep = ","
    return pd.read_csv(io.StringIO(text), sep=sep, low_memory=False)


def _tidy_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Drop completely empty rows and columns that spreadsheets often carry."""
    df = df.dropna(how="all")
    empty_unnamed = [c for c in df.columns
                     if str(c).startswith("Unnamed:") and df[c].isna().all()]
    df = df.drop(columns=empty_unnamed)
    # Text columns: strip spaces, treat empty strings as missing
    for c in df.columns:
        if df[c].dtype == object or pd.api.types.is_string_dtype(df[c]):
            s = df[c]
            if s.map(lambda x: isinstance(x, str) or _is_missing(x)).all():
                s = s.map(lambda x: x.strip() if isinstance(x, str) else x)
                s = s.replace("", np.nan)
                # dates written as text (CSV files, text cells): 2026-10-27, 2026-10-27 14:05, …
                vals = s.dropna()
                if len(vals) and vals.map(lambda x: bool(_ISO_DATE.match(x))).all():
                    parsed = pd.to_datetime(s, errors="coerce", format="mixed")
                    if parsed.notna().sum() == len(vals):
                        s = parsed
                df[c] = s
    return df


_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?([+-]\d{2}:?\d{2}|Z)?$")


# ---- describing variables ----------------------------------------------------------------
def _numbers_as_numbers(df: pd.DataFrame) -> pd.DataFrame:
    """Stata/SPSS readers give whole-number variables with missing answers (byte, int …) as Python
    objects: 36, 46, nan. Store those as numbers, or they look like text and get no summary.
    Empty text answers become missing."""
    for col in df.columns:
        s = df[col]
        if s.dtype != object and not pd.api.types.is_string_dtype(s):
            continue
        # an empty text answer is a missing answer (Stata and SPSS store unanswered text as "")
        blank = s.map(lambda x: isinstance(x, str) and not x.strip())
        if blank.any():
            s = df[col] = s.mask(blank)
        vals = s.dropna()
        if len(vals) and all(isinstance(x, (int, float, np.integer, np.floating))
                             and not isinstance(x, (bool, np.bool_)) for x in vals):
            df[col] = pd.to_numeric(s, errors="coerce")
    return df


def is_numeric(s: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)


SPECIAL_CODE = re.compile(r"-\d+(\.0+)?|9*9[6-9](\.0+)?")  # -99, -88, 97, 98, 99, 999, 9999 …


def _labelled_split(s: pd.Series, value_labels: dict) -> tuple[list, list]:
    """The distinct numbers in a numeric variable, split into those with a value label and those without."""
    uniq = pd.unique(pd.to_numeric(s, errors="coerce").dropna())
    keys = {_label_key(k) for k in value_labels}
    labelled = [u for u in uniq if _label_key(u) in keys]
    return labelled, [u for u in uniq if _label_key(u) not in keys]


def amount_profile(s: pd.Series, value_labels: dict, kind: str) -> tuple[bool, dict]:
    """Is this numeric variable an amount (age, members, income) rather than codes?

    Stata and SPSS files often label only a few special answers of an amount, such as -99 "Don't know".
    Such a variable is still an amount. Its labelled special codes are left out of means and ranges.
    """
    if kind in ("text", "date") or not is_numeric(s) or pd.api.types.is_bool_dtype(s):
        return False, {}
    n_values = pd.unique(s.dropna()).size
    if not value_labels:
        return n_values > 2, {}
    labelled, unlabelled = _labelled_split(s, value_labels)
    if len(unlabelled) < 5 or len(unlabelled) <= len(labelled):
        # labels on most values: codes, unless there are so many values that a summary still makes sense
        return n_values > MAX_CODES_AS_CATEGORIES, {}
    special = {}
    for k, label in value_labels.items():
        if isinstance(k, (int, float)) and not isinstance(k, bool) and SPECIAL_CODE.fullmatch(format_value(k)):
            special[k] = label
    return True, special


def detect_kind(s: pd.Series, value_labels: dict) -> str:
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date"
    if pd.api.types.is_bool_dtype(s):
        return "categorical"
    if value_labels:
        # an amount with a few labelled answers (e.g. age with -99 "Don't know") is still a number
        if is_numeric(s) and len(_labelled_split(s, value_labels)[1]) > MAX_CODES_AS_CATEGORIES:
            return "numeric"
        return "categorical"
    nonmissing = s.dropna()
    if is_numeric(s):
        if nonmissing.empty:
            return "numeric"
        uniq = pd.unique(nonmissing)
        whole = np.all(np.mod(uniq.astype(float), 1) == 0)
        if whole and len(uniq) <= MAX_CODES_AS_CATEGORIES:
            return "categorical"
        return "numeric"
    if nonmissing.map(lambda x: hasattr(x, "year") and hasattr(x, "month")).all() and len(nonmissing):
        return "date"
    n_unique = nonmissing.nunique()
    if n_unique <= MAX_TEXT_CATEGORIES or n_unique <= 0.05 * max(len(nonmissing), 1):
        return "categorical"
    return "text"


def _storage_words(s: pd.Series, kind: str) -> str:
    """How the values are stored, in words (pandas names such as float64 mean little to most people)."""
    if pd.api.types.is_bool_dtype(s):
        return "True / False"
    if pd.api.types.is_datetime64_any_dtype(s) or kind == "date":
        x = s.dropna()
        if len(x) and pd.api.types.is_datetime64_any_dtype(s):
            t = pd.to_datetime(x)
            return "Dates" if ((t.dt.hour == 0) & (t.dt.minute == 0) & (t.dt.second == 0)).all() else "Dates and times"
        return "Dates"
    if is_numeric(s):
        x = pd.to_numeric(s, errors="coerce").dropna()
        return "Whole numbers" if len(x) == 0 or bool((x % 1 == 0).all()) else "Numbers with decimals"
    x = s.dropna()
    if len(x) and x.map(lambda v: isinstance(v, (int, float, np.integer, np.floating))).any():
        return "Text and numbers mixed"
    return "Text"


def format_value(value) -> str:
    if isinstance(value, np.datetime64):
        value = pd.Timestamp(value)
    if _is_missing(value):
        return ""
    if isinstance(value, (bool, np.bool_)):
        return "Yes" if value else "No"
    if isinstance(value, (int, np.integer)):
        return str(int(value))
    if isinstance(value, (float, np.floating)):
        f = float(value)
        if f.is_integer() and abs(f) < 1e15:
            return str(int(f))
        return f"{f:.6g}" if abs(f) >= 1e-4 else f"{f:.4g}"
    if hasattr(value, "strftime"):
        try:
            if getattr(value, "hour", 0) == 0 and getattr(value, "minute", 0) == 0:
                return value.strftime("%Y-%m-%d")
            return value.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            return str(value)
    return str(value)


def _is_missing(value) -> bool:
    if value is None or value is pd.NA or value is pd.NaT:
        return True
    try:
        return isinstance(value, float) and math.isnan(value)
    except TypeError:
        return False


def _label_key(value):
    """Turn 1, 1.0 and np.int64(1) into the same key so labels and categories match."""
    if isinstance(value, np.datetime64):  # pd.unique() of a date column gives these
        value = pd.Timestamp(value)
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        f = float(value)
        return int(f) if f.is_integer() else f
    if isinstance(value, str):
        return value
    if hasattr(value, "isoformat"):
        return format_value(value)
    return str(value)


def _clean_value_labels(labels: dict, s: pd.Series) -> dict:
    out = {}
    for k, v in labels.items():
        if _is_missing(k) or v is None:
            continue
        out[_label_key(k)] = str(v)
    return out


def _sorted_values(values: list) -> list:
    nums = [v for v in values if isinstance(v, (int, float, np.integer, np.floating, bool, np.bool_))]
    others = [v for v in values if v not in nums]
    nums.sort(key=float)
    others.sort(key=lambda x: format_value(x).lower())
    return nums + others


def _free_name(base: str, taken) -> str:
    name, k = base, 2
    while name in taken:
        name, k = f"{base}{k}", k + 1
    return name


def _unique_names(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out = []
    for n in names:
        n = n.strip() or "unnamed"
        if n in seen:
            seen[n] += 1
            n = f"{n}_{seen[n]}"
        else:
            seen[n] = 0
        out.append(n)
    return out


# ---- multiple response detection ---------------------------------------------------------
YES_WORDS = {"yes", "selected", "checked", "ticked", "chosen", "mentioned", "true", "1", "hae", "ha"}
NO_WORDS = {"no", "not selected", "unselected", "not checked", "unchecked", "not mentioned", "false",
            "0", "na"}


def counted_value(s: pd.Series, labels: dict):
    """For a variable that only says whether an option was chosen, the value meaning "chosen".
    Returns None for anything else."""
    vals = pd.unique(s.dropna())
    if len(vals) == 0 or len(vals) > 2:
        return None
    if pd.api.types.is_bool_dtype(s):
        return True
    if is_numeric(s):
        keys = {_label_key(v) for v in vals}
        for k in sorted(keys | set(labels), key=str):
            if str(labels.get(k, "")).strip().lower() in YES_WORDS:
                return k
        if keys <= {0, 1} and str(labels.get(1, "")).strip().lower() not in NO_WORDS:
            return 1
        if len(keys) == 1:
            k = next(iter(keys))
            return None if str(labels.get(k, "")).strip().lower() in NO_WORDS else k
        return None
    texts = {str(v).strip().lower() for v in vals}
    yes = [v for v in vals if str(v).strip().lower() in YES_WORDS]
    if yes and texts <= YES_WORDS | NO_WORDS:
        return _label_key(yes[0])
    if len(vals) == 1 and texts.isdisjoint(NO_WORDS):
        return "__any__"  # e.g. the option's text when chosen, blank when not
    return None


def option_stems(members: list[str]) -> list[str]:
    """Names the question of these options may have, best guess first.

    The part of the names that changes from option to option is the option's code; take it out
    and the rest names the question: q8_5_1, q8_5_2 … -> q8_5. In a repeated group the options
    also carry the repeat's number after the code: S1_q18_1_1 … S1_q18_13_1 are the options of
    S1_q18_1 (repeat 1), so that comes first, then the plain common start (S1_q18)."""
    out: list[str] = []
    if len(members) < 2:
        return out
    parts = [re.split(r"([_.\-])", m) for m in members]  # tokens with their separators kept
    if len({len(p) for p in parts}) == 1 and len(parts[0]) >= 3:
        differ = [i for i in range(0, len(parts[0]), 2) if len({p[i] for p in parts}) > 1]
        seps_same = all(len({p[i] for p in parts}) == 1 for i in range(1, len(parts[0]), 2))
        if len(differ) == 1 and seps_same:
            i, toks = differ[0], parts[0]
            rest = toks[:i - 1] + toks[i + 1:] if i else toks[2:]
            name = "".join(rest).strip("_.-")
            if len(name) >= 2:
                out.append(name)
    common = members[0]
    for m in members[1:]:
        while not m.startswith(common):
            common = common[:-1]
    stem = common.rstrip("_.-")
    if len(stem) >= 2 and stem not in out:
        out.append(stem)
    return out


def detect_mr_groups(ds: "Dataset") -> list[tuple[list[str], str]]:
    """Find runs like C12_1, C12_2, … C12_98 whose members are all yes/no answers."""
    groups: dict[str, list[str]] = {}
    for name in ds.df.columns:
        m = re.match(r"^(.+?)_(\d+)$", name)
        if m:
            groups.setdefault(m.group(1), []).append(name)
    out = []
    for stem, members in groups.items():
        if len(members) >= 2 and all(ds.variables[mb].counted is not None for mb in members):
            members.sort(key=lambda n: int(n.rsplit("_", 1)[1]))
            out.append((members, stem))
    return out


def _common_title(titles: list[str]) -> str:
    first = titles[0]
    n = 0
    while n < len(first) and all(len(t) > n and t[n] == first[n] for t in titles):
        n += 1
    common = first[:n].rstrip(" _-:.")
    return common if len(common) >= 3 else "Multiple response: " + ", ".join(titles[:3]) + ("…" if len(titles) > 3 else "")


SEPARATORS = re.compile(r"[\s,;|]+")


def split_tokens(s: pd.Series) -> list:
    """Each answer string as a set of codes (None where missing)."""
    out = []
    for x in s.tolist():
        if _is_missing(x):
            out.append(None)
        else:
            text = format_value(x).strip()
            out.append(set(t for t in SEPARATORS.split(text) if t) or None)
    return out


def looks_like_multi_select(s: pd.Series) -> bool:
    """A text variable whose answers are lists of codes such as "1 3 5" or "2,4"."""
    if is_numeric(s) or pd.api.types.is_datetime64_any_dtype(s):
        return False
    vals = s.dropna()
    if len(vals) < 5:
        return False
    texts = vals.astype(str).str.strip()
    texts = texts[texts != ""]
    if texts.empty:
        return False
    codes_only = texts.str.fullmatch(r"-?\d+([\s,;|]+-?\d+)*")
    if codes_only.mean() < 0.95:
        return False
    several = texts.str.contains(r"\d[\s,;|]+-?\d")
    return bool(several.mean() >= 0.02) and len({t for row in split_tokens(vals) if row for t in row}) >= 2


def _token_order(t: str):
    return (0, int(t), "") if re.fullmatch(r"-?\d+", t) else (1, 0, t)
