"""Saving the (edited) data to a file: Stata, SPSS, Excel or CSV, with labels where the format has them.

The file is first written next to its destination under a temporary name and then moved into place,
so a failed save never leaves a half-written file, and never damages the file it replaces.
"""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from .data import DataError, Dataset, _is_missing, format_value, is_numeric

FORMATS = {
    "dta": {"name": "Stata data (.dta)", "ext": ".dta", "labels": True},
    "sav": {"name": "SPSS data (.sav)", "ext": ".sav", "labels": True},
    "xlsx": {"name": "Excel workbook (.xlsx)", "ext": ".xlsx", "labels": False},
    "csv": {"name": "CSV, comma separated (.csv)", "ext": ".csv", "labels": False},
}
EXT_FORMAT = {".dta": "dta", ".sav": "sav", ".zsav": "sav", ".xlsx": "xlsx", ".xlsm": "xlsx", ".xls": "xlsx",
              ".ods": "xlsx", ".csv": "csv", ".tsv": "csv", ".txt": "csv"}
STATA_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")


def format_for(path: str) -> str:
    return EXT_FORMAT.get(Path(path).suffix.lower(), "xlsx")


def original_format(ds: Dataset) -> str | None:
    """The format of the file the data came from, when the app can write it."""
    ext = Path(ds.path or "").suffix.lower()
    if Path(ds.name.split(" · ")[0]).suffix:
        ext = Path(ds.name.split(" · ")[0]).suffix.lower()
    return EXT_FORMAT.get(ext)


def _frame(ds: Dataset) -> pd.DataFrame:
    return ds.df[ds.columns].copy()


def _safe_names(cols: list[str]) -> tuple[dict, list[str]]:
    """Names Stata and SPSS accept (letters, digits, _; at most 32; not starting with a digit)."""
    out, notes, taken = {}, [], set()
    for c in cols:
        n = c if STATA_NAME.match(c) else re.sub(r"\W+", "_", c).strip("_")[:32] or "var"
        if not re.match(r"[A-Za-z_]", n):
            n = ("v" + n)[:32]
        base, k = n, 2
        while n.lower() in taken:
            suffix = f"_{k}"
            n = base[:32 - len(suffix)] + suffix
            k += 1
        taken.add(n.lower())
        out[c] = n
        if n != c:
            notes.append(f"“{c}” → {n}")
    return out, notes


def _stata_ready(df: pd.DataFrame) -> pd.DataFrame:
    for c in df.columns:
        s = df[c]
        if pd.api.types.is_bool_dtype(s):
            df[c] = s.astype(float)
        elif is_numeric(s) or pd.api.types.is_datetime64_any_dtype(s):
            continue
        else:
            vals = s.dropna()
            if len(vals) and vals.map(lambda x: hasattr(x, "year") and hasattr(x, "month")).all():
                df[c] = pd.to_datetime(s, errors="coerce")
            else:
                df[c] = s.map(lambda x: "" if _is_missing(x) else (x if isinstance(x, str) else format_value(x))).astype(object)
    return df


def write(ds: Dataset, path: str, fmt: str | None = None, labels_as_text: bool = False) -> list[str]:
    """Write the data. Returns notes for the user (renamed variables, labels that the format can't keep)."""
    fmt = fmt or format_for(path)
    if fmt not in FORMATS:
        raise DataError(f"Saving as “{fmt}” is not possible.")
    dest = Path(path)
    if not dest.parent.exists():
        raise DataError("That folder does not exist.")
    fd, tmp = tempfile.mkstemp(prefix=".qa-", suffix=dest.suffix, dir=str(dest.parent))
    os.close(fd)
    try:
        notes = _write(ds, tmp, fmt, labels_as_text)
        os.replace(tmp, dest)
    except PermissionError:
        raise DataError("The file could not be saved there. If it is open in another program (Excel, "
                        "Stata, SPSS), close it and try again, or choose another folder.") from None
    except DataError:
        raise
    except Exception as e:  # noqa: BLE001
        raise DataError(f"The data could not be saved: {e}") from e
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return notes


def _write(ds: Dataset, path: str, fmt: str, labels_as_text: bool) -> list[str]:
    import pyreadstat

    df = _frame(ds)
    notes: list[str] = []
    if fmt in ("dta", "sav"):
        names, renamed = _safe_names(list(df.columns))
        if renamed:
            notes.append(f"{len(renamed)} variable name{'s were' if len(renamed) > 1 else ' was'} changed to fit "
                         f"{'Stata' if fmt == 'dta' else 'SPSS'}: " + ", ".join(renamed[:6])
                         + ("…" if len(renamed) > 6 else ""))
        df = _stata_ready(df.rename(columns=names))
        col_labels, value_labels, skipped, cut = [], {}, [], 0
        for c in ds.columns:
            v = ds.variables[c]
            label = v.label or ""
            if fmt == "dta" and len(label) > 80:
                label, cut = label[:80], cut + 1
            col_labels.append(label)
            if v.value_labels and is_numeric(ds.df[c]):
                codes = {}
                for k, t in v.value_labels.items():
                    if isinstance(k, (int, float)) and not isinstance(k, bool) and (fmt == "sav" or float(k).is_integer()):
                        codes[int(k) if float(k).is_integer() else float(k)] = str(t)
                    else:
                        skipped.append(c)
                if codes:
                    value_labels[names[c]] = codes
        if cut:
            notes.append(f"Stata keeps 80 characters of a variable label: {cut} longer label"
                         f"{'s were' if cut > 1 else ' was'} shortened.")
        if skipped:
            notes.append("Stata only labels whole-number codes; labels of other codes in "
                         + ", ".join(sorted(set(skipped))[:5]) + " were left out.")
        file_label = (ds.file_label or "")[:80]
        if fmt == "dta":
            for c in df.columns:
                if df[c].dtype == object:
                    longest = int(df[c].map(len).max() or 0)
                    if longest > 2045:
                        df[c] = df[c].map(lambda x: x[:2045])
                        notes.append(f"Text in {c} was cut to 2,045 characters (the most a Stata .dta text variable holds here).")
            pyreadstat.write_dta(df, path, file_label=file_label, column_labels=col_labels,
                                 variable_value_labels=value_labels or None)
        else:
            measure = {}
            for c in ds.columns:
                v = ds.variables[c]
                if is_numeric(ds.df[c]):
                    measure[names[c]] = "scale" if v.kind == "numeric" else "nominal"
            pyreadstat.write_sav(df, path, file_label=file_label, column_labels=col_labels,
                                 variable_value_labels=value_labels or None, variable_measure=measure or None)
        return notes
    # Excel and CSV: codes (or labels if asked), plus a sheet describing the variables in Excel
    out = pd.DataFrame(index=df.index)
    for c in df.columns:
        s = df[c]
        v = ds.variables[c]
        if labels_as_text and v.value_labels:
            out[c] = s.map(lambda x: ds.value_text(c, x)).replace("", np.nan)
        elif pd.api.types.is_bool_dtype(s):
            out[c] = s
        else:
            out[c] = s
            if is_numeric(s):
                x = pd.to_numeric(s, errors="coerce")
                if len(x.dropna()) and bool((x.dropna() % 1 == 0).all()) and x.abs().max() < 2 ** 53:
                    out[c] = x.astype("Int64")
    if fmt == "csv":
        out.to_csv(path, index=False, encoding="utf-8-sig", date_format="%Y-%m-%d %H:%M:%S")
        if any(ds.variables[c].label or ds.variables[c].value_labels for c in ds.columns):
            notes.append("CSV files keep only the values: variable and value labels are not in the file. "
                         "Save as Stata, SPSS or Excel to keep them.")
        return notes
    _write_xlsx(ds, out, path)
    return notes


def _write_xlsx(ds: Dataset, out: pd.DataFrame, path: str):
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    if len(out) > 1_048_575 or len(out.columns) > 16_383:
        raise DataError("This data is too large for one Excel sheet. Save it as Stata, SPSS or CSV.")
    info = []
    for c in ds.columns:
        v = ds.variables[c]
        info.append({"Name": c, "Label": v.label, "Type": {"categorical": "Categories", "numeric": "Numbers",
                                                           "text": "Text", "date": "Date"}[v.kind],
                     "Value labels": "; ".join(f"{format_value(k)} = {t}" for k, t in v.value_labels.items()),
                     "Missing": v.n_missing})
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        out.to_excel(xw, sheet_name="Data", index=False)
        pd.DataFrame(info).to_excel(xw, sheet_name="Variables", index=False)
        head = Font(bold=True)
        fill = PatternFill("solid", fgColor="EEF1F4")
        for ws in xw.book.worksheets:
            ws.freeze_panes = "A2"
            for cell in ws[1]:
                cell.font = head
                cell.fill = fill
                cell.alignment = Alignment(vertical="center")
        ws = xw.book["Data"]
        for j, c in enumerate(out.columns, start=1):
            ws.column_dimensions[get_column_letter(j)].width = max(8, min(28, len(str(c)) + 2))
            if pd.api.types.is_datetime64_any_dtype(out[c]):
                for (cell,) in ws.iter_rows(min_row=2, min_col=j, max_col=j):
                    cell.number_format = "yyyy-mm-dd"
        ws = xw.book["Variables"]
        for col, w in zip("ABCDE", (18, 60, 12, 60, 10)):
            ws.column_dimensions[col].width = w
