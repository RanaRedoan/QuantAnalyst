"""Formulas for new variables: `income / hh_size`, `age >= 18 & sex == "Female"`, `rowsum(c12_*)`.

The syntax is close to Stata's: + - * / ^, comparisons == != < <= > >=, & (and), | (or), ! (not),
"text" in quotes and . for missing. Names with spaces go in backticks: `How old are you?`.

Missing values stay missing: 5 + . is missing, and so is age >= 18 when age is missing. A condition
that is missing counts as not true. Only missing(x) and x == . ask about missing values themselves.

Nothing here runs Python code: the formula is parsed into a small tree and computed with pandas.
"""
from __future__ import annotations

import fnmatch
import math
import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from .data import DataError, _is_missing, _label_key, is_numeric


class FormulaError(DataError):
    """A mistake in a formula, described so that anyone can fix it."""


# ---- reading the formula -----------------------------------------------------------------------
TOKEN = re.compile(r"""
    (?P<ws>\s+)
  | (?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)
  | (?P<str>"[^"]*"|'[^']*'|“[^”]*”)
  | (?P<quoted>`[^`]+`)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>==|!=|~=|<>|<=|>=|&&|\|\||[-+*/^()<>!~&|,=.?])
""", re.VERBOSE)

PATTERN = re.compile(r"[A-Za-z0-9_*?]*[*?][A-Za-z0-9_*?]*")  # q8_* or q8_? inside row functions
WORD_OPS = {"and": "&", "or": "|", "not": "!"}


@dataclass
class Tok:
    kind: str  # num, str, name, op, end
    text: str
    pos: int


def tokenize(text: str) -> list[Tok]:
    out, i = [], 0
    while i < len(text):
        m = TOKEN.match(text, i)
        if not m:
            raise FormulaError(f"“{text[i]}” can't be used in a formula (at character {i + 1}).")
        kind = m.lastgroup
        t = m.group()
        if kind == "quoted":
            out.append(Tok("name", t[1:-1], i))
        elif kind == "str":
            out.append(Tok("str", t[1:-1], i))
        elif kind == "name" and t.lower() in WORD_OPS:
            out.append(Tok("op", WORD_OPS[t.lower()], i))
        elif kind == "op":
            t = {"~=": "!=", "<>": "!=", "&&": "&", "||": "|", "~": "!"}.get(t, t)
            if t == "=":
                raise FormulaError("Use == to compare (a single = is not used inside a formula).")
            out.append(Tok("op", t, i))
        elif kind != "ws":
            out.append(Tok(kind, t, i))
        i = m.end()
    out.append(Tok("end", "", len(text)))
    return out


# tree nodes: ("num", x) ("str", s) ("miss",) ("var", name) ("pattern", p) ("range", a, b)
#             ("neg", a) ("not", a) ("bin", op, a, b) ("call", fname, [args])
PRECEDENCE = {"|": 1, "&": 2, "==": 4, "!=": 4, "<": 4, "<=": 4, ">": 4, ">=": 4, "+": 5, "-": 5,
              "*": 6, "/": 6}


class Parser:
    def __init__(self, text: str):
        self.text = text
        self.toks = tokenize(text)
        self.i = 0

    def peek(self) -> Tok:
        return self.toks[self.i]

    def take(self) -> Tok:
        t = self.toks[self.i]
        self.i += 1
        return t

    def expect(self, op: str):
        t = self.take()
        if t.kind != "op" or t.text != op:
            where = f"“{t.text}”" if t.kind != "end" else "the end"
            raise FormulaError(f"Expected “{op}” but found {where}.")

    def parse(self):
        if self.peek().kind == "end":
            raise FormulaError("The formula is empty.")
        node = self.expr(0)
        t = self.peek()
        if t.kind != "end":
            if t.kind == "op" and t.text == ")":
                raise FormulaError("There is a “)” without a matching “(”.")
            raise FormulaError(f"Something is missing before “{t.text}” (at character {t.pos + 1}). "
                               "Is an operator such as + or & missing?")
        return node

    def expr(self, min_prec: int):
        left = self.unary()
        while True:
            t = self.peek()
            if t.kind != "op" or t.text not in PRECEDENCE or PRECEDENCE[t.text] < min_prec:
                return left
            self.take()
            prec = PRECEDENCE[t.text]
            right = self.expr(prec + 1)
            left = ("bin", t.text, left, right)

    def unary(self):
        t = self.peek()
        if t.kind == "op" and t.text == "!":
            self.take()
            return ("not", self.expr(3))
        if t.kind == "op" and t.text == "-":
            self.take()
            return ("neg", self.unary())
        if t.kind == "op" and t.text == "+":
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base = self.atom()
        t = self.peek()
        if t.kind == "op" and t.text == "^":
            self.take()
            return ("bin", "^", base, self.unary())  # right-associative: 2^3^2 = 2^9
        return base

    def atom(self):
        t = self.take()
        if t.kind == "num":
            return ("num", float(t.text))
        if t.kind == "str":
            return ("str", t.text)
        if t.kind == "op" and t.text == ".":
            return ("miss",)
        if t.kind == "op" and t.text == "(":
            node = self.expr(0)
            if self.peek().kind == "end":
                raise FormulaError("A “(” is not closed: add “)”.")
            self.expect(")")
            return node
        if t.kind == "name":
            nxt = self.peek()
            if nxt.kind == "op" and nxt.text == "(":
                self.take()
                args = []
                if not (self.peek().kind == "op" and self.peek().text == ")"):
                    while True:
                        args.append(self.argument())
                        if self.peek().kind == "op" and self.peek().text == ",":
                            self.take()
                            continue
                        break
                if self.peek().kind == "end":
                    raise FormulaError(f"{t.text}( is not closed: add “)”.")
                self.expect(")")
                return ("call", t.text.lower(), args)
            return ("var", t.text)
        if t.kind == "end":
            raise FormulaError("The formula stops too early: something is missing at the end.")
        raise FormulaError(f"“{t.text}” is not expected here (at character {t.pos + 1}).")

    def argument(self):
        # a list of variables inside row functions: c12_1 to c12_98, or c12_*
        t, nxt = self.peek(), self.toks[self.i + 1]
        if t.kind == "name" or (t.kind == "op" and t.text in "*?"):
            m = PATTERN.match(self.text, t.pos)
            if m and any(c in m.group() for c in "*?"):
                after = self.text[m.end():].lstrip()
                if after[:1] in (",", ")"):
                    while self.peek().kind != "end" and self.peek().pos < m.end():
                        self.take()
                    return ("pattern", m.group())
        if t.kind == "name" and nxt.kind == "name" and nxt.text.lower() == "to":
            self.take()
            self.take()
            end = self.take()
            if end.kind != "name":
                raise FormulaError(f"After “{t.text} to” write the last variable's name.")
            return ("range", t.text, end.text)
        return self.expr(0)


def parse(text: str):
    return Parser(text or "").parse()


# ---- computing ---------------------------------------------------------------------------------
# Values while computing: a pandas Series (one value per row) or a plain number / text.
ROW_FUNCS = {"rowsum", "rowtotal", "rowmean", "rowmin", "rowmax", "rowcount", "rowmiss", "anymatch",
             "countof"}

FUNCTIONS = {
    # name: (min args, max args, short description shown in the window)
    "abs": (1, 1, "abs(x): x without its sign"),
    "sqrt": (1, 1, "sqrt(x): square root"),
    "exp": (1, 1, "exp(x): e to the power x"),
    "ln": (1, 1, "ln(x): natural logarithm"),
    "log": (1, 1, "log(x): natural logarithm"),
    "log10": (1, 1, "log10(x): base-10 logarithm"),
    "round": (1, 2, "round(x, d): round to d decimals (0 if left out)"),
    "floor": (1, 1, "floor(x): round down"),
    "ceil": (1, 1, "ceil(x): round up"),
    "int": (1, 1, "int(x): whole-number part"),
    "mod": (2, 2, "mod(x, y): remainder of x / y"),
    "min": (1, 99, "min(a, b, …): smallest of the values in each row"),
    "max": (1, 99, "max(a, b, …): largest of the values in each row"),
    "cond": (3, 3, "cond(test, a, b): a where test is true, otherwise b"),
    "missing": (1, 99, "missing(x): 1 where x is missing, else 0"),
    "inlist": (2, 99, "inlist(x, 1, 3, 5): 1 if x is one of the values"),
    "inrange": (3, 3, "inrange(x, low, high): 1 if low ≤ x ≤ high"),
    "rowsum": (1, 999, "rowsum(a, b, … or q8_*): total of each row (missing counts as 0)"),
    "rowtotal": (1, 999, "rowtotal(…): same as rowsum"),
    "rowmean": (1, 999, "rowmean(a to d): mean of the answered values in each row"),
    "rowmin": (1, 999, "rowmin(…): smallest answered value in each row"),
    "rowmax": (1, 999, "rowmax(…): largest answered value in each row"),
    "rowcount": (1, 999, "rowcount(…): how many of the values are answered"),
    "rowmiss": (1, 999, "rowmiss(…): how many of the values are missing"),
    "countof": (2, 999, "countof(1, q8_*): how many of the variables equal 1 in each row"),
    "anymatch": (2, 999, "anymatch(1, q8_*): 1 if any of the variables equals 1"),
    "lower": (1, 1, "lower(s): text in small letters"),
    "upper": (1, 1, "upper(s): text in capital letters"),
    "trim": (1, 1, "trim(s): text without spaces at the ends"),
    "length": (1, 1, "length(s): number of characters"),
    "substr": (2, 3, "substr(s, start, n): part of a text (start at 1)"),
    "contains": (2, 2, "contains(s, \"word\"): 1 if the text contains the word (any case)"),
    "startswith": (2, 2, "startswith(s, \"a\"): 1 if the text starts with it"),
    "endswith": (2, 2, "endswith(s, \"a\"): 1 if the text ends with it"),
    "string": (1, 1, "string(x): a number as text"),
    "number": (1, 1, "number(s): text such as \"42\" as a number"),
    "date": (1, 1, "date(\"2024-01-31\"): a date"),
    "today": (0, 0, "today(): today's date"),
    "year": (1, 1, "year(d): year of a date"),
    "month": (1, 1, "month(d): month 1-12"),
    "day": (1, 1, "day(d): day of the month"),
    "quarter": (1, 1, "quarter(d): quarter 1-4"),
    "dow": (1, 1, "dow(d): day of the week, 0 = Sunday"),
    "datediff": (2, 3, "datediff(start, end, \"years\"): time between two dates in days, months or years"),
}
ALIASES = {"strlen": "length", "real": "number", "str": "string", "ceiling": "ceil", "rownonmiss": "rowcount",
           "lag": None}


class Context:
    def __init__(self, ds, variables: list[str] | None = None):
        self.ds = ds
        self.df = ds.df
        self.n = len(ds.df)
        self.index = ds.df.index
        self.names = variables if variables is not None else ds.columns
        self.used: list[str] = []

    def column(self, name: str) -> pd.Series:
        if name not in self.df.columns or name in getattr(self.ds, "hidden", ()):
            low = {c.lower(): c for c in self.names}
            if name.lower() in low:
                name = low[name.lower()]
            else:
                close = [c for c in self.names if c.lower().startswith(name.lower()[:3])][:3]
                hint = f" Did you mean {', '.join(close)}?" if close else ""
                if name.lower() in FUNCTIONS or name.lower() in ALIASES:
                    raise FormulaError(f"{name} is a function: write it with brackets, like {name}(…).")
                raise FormulaError(f"There is no variable called “{name}”.{hint}")
        if name not in self.used:
            self.used.append(name)
        s = self.df[name]
        if pd.api.types.is_bool_dtype(s):
            return s.astype(float)
        if is_numeric(s):
            return pd.to_numeric(s, errors="coerce").astype(float)
        if pd.api.types.is_datetime64_any_dtype(s):
            return s
        return s.map(lambda x: None if _is_missing(x) else (x if isinstance(x, str) else _plain(x))).astype(object)

    def expand(self, node) -> list[str]:
        """Variables named by an argument of a row function: one name, a pattern or a range."""
        if node[0] == "var":
            self.column(node[1])
            return [self.used[-1] if node[1] not in self.df.columns else node[1]]
        if node[0] == "pattern":
            found = [c for c in self.names if fnmatch.fnmatchcase(c.lower(), node[1].lower())]
            if not found:
                raise FormulaError(f"No variable names match “{node[1]}”.")
            for c in found:
                self.column(c)
            return found
        if node[0] == "range":
            a, b = node[1], node[2]
            for x in (a, b):
                self.column(x)
            cols = list(self.names)
            ia, ib = cols.index(self._real(a)), cols.index(self._real(b))
            if ia > ib:
                ia, ib = ib, ia
            found = cols[ia:ib + 1]
            for c in found:
                self.column(c)
            return found
        return []

    def _real(self, name: str) -> str:
        if name in self.df.columns:
            return name
        return {c.lower(): c for c in self.names}[name.lower()]


def _plain(x):
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, np.floating):
        return float(x)
    return x


def _series(v, ctx: Context) -> pd.Series:
    if isinstance(v, pd.Series):
        return v
    if isinstance(v, str):
        return pd.Series([v] * ctx.n, index=ctx.index, dtype=object)
    if isinstance(v, pd.Timestamp):
        return pd.Series([v] * ctx.n, index=ctx.index)
    return pd.Series(np.nan if v is None else float(v), index=ctx.index, dtype=float)


def _kind(v) -> str:
    """number, text, date or missing"""
    if isinstance(v, pd.Series):
        if pd.api.types.is_datetime64_any_dtype(v):
            return "date"
        if is_numeric(v) or pd.api.types.is_bool_dtype(v):
            return "number"
        vals = v.dropna()
        if len(vals) == 0:
            return "missing"
        return "text"
    if v is None:
        return "missing"
    if isinstance(v, str):
        return "text"
    if isinstance(v, pd.Timestamp):
        return "date"
    return "number"


def _truth(v, ctx) -> pd.Series:
    """A condition as True / False / NaN (unknown, because a value is missing)."""
    s = _series(v, ctx)
    k = _kind(s)
    if k == "text":
        raise FormulaError("A condition needs a comparison, such as district == \"Dhaka\", not text on its own.")
    if k == "date":
        raise FormulaError("A condition needs a comparison, such as date >= date(\"2024-01-01\").")
    s = pd.to_numeric(s, errors="coerce").astype(float)
    return s.where(s.isna(), (s != 0).astype(float))


def _num(v, ctx, what="This") -> pd.Series | float:
    k = _kind(v)
    if k == "text":
        raise FormulaError(f"{what} is text, so it can't be used in a calculation. "
                           "Use number(…) if the text holds numbers.")
    if k == "date" and not isinstance(v, pd.Series):
        raise FormulaError("Dates can't be used in a calculation like this; use year(), month() or datediff().")
    if isinstance(v, pd.Series):
        if k == "date":
            raise FormulaError("Dates can't be used in a calculation like this; use year(), month() or datediff().")
        return pd.to_numeric(v, errors="coerce").astype(float)
    return np.nan if v is None else float(v)


def _bool_result(mask: pd.Series, unknown: pd.Series | None = None) -> pd.Series:
    out = mask.astype(float)
    if unknown is not None:
        out[unknown.to_numpy()] = np.nan
    return out


def evaluate(node, ctx: Context):
    tag = node[0]
    if tag == "num":
        return node[1]
    if tag == "str":
        return node[1]
    if tag == "miss":
        return None
    if tag == "var":
        if node[1] == "_n":  # row number, as in Stata
            return pd.Series(np.arange(1, ctx.n + 1, dtype=float), index=ctx.index)
        if node[1] == "_N":
            return float(ctx.n)
        return ctx.column(node[1])
    if tag in ("pattern", "range"):
        raise FormulaError("A list of variables such as q8_* can only go inside row functions, "
                           "e.g. rowsum(q8_*).")
    if tag == "neg":
        return -_num(evaluate(node[1], ctx), ctx)
    if tag == "not":
        t = _truth(evaluate(node[1], ctx), ctx)
        return t.where(t.isna(), 1.0 - t)
    if tag == "bin":
        return _binary(node, ctx)
    if tag == "call":
        return _call(node[1], node[2], ctx)
    raise FormulaError("This formula could not be understood.")


def _labelled_code(node, text: str, ctx: Context):
    """sex == "Female" where sex holds codes with labels: compare with the code of that label."""
    if node[0] != "var":
        return None
    name = ctx._real(node[1]) if node[1] not in ctx.df.columns else node[1]
    v = ctx.ds.variables.get(name)
    if v is None or not v.value_labels or not is_numeric(ctx.df[name]):
        return None
    for code, label in v.value_labels.items():
        if str(label).strip().lower() == text.strip().lower():
            return float(code)
    labels = ", ".join(f"“{t}”" for t in list(v.value_labels.values())[:8])
    raise FormulaError(f"“{text}” is not a label of {name}. Its labels are {labels}"
                       f"{'…' if len(v.value_labels) > 8 else ''}.")


def _binary(node, ctx: Context):
    _, op, an, bn = node
    if op in ("&", "|"):
        a, b = _truth(evaluate(an, ctx), ctx), _truth(evaluate(bn, ctx), ctx)
        if op == "&":
            out = ((a == 1) & (b == 1)).astype(float)
            unknown = (a.isna() | b.isna()) & ~((a == 0) | (b == 0))
        else:
            out = ((a == 1) | (b == 1)).astype(float)
            unknown = (a.isna() | b.isna()) & ~((a == 1) | (b == 1))
        return _bool_result(out, unknown)
    if op in ("==", "!=", "<", "<=", ">", ">="):
        # x == . asks whether x is missing
        if an[0] == "miss" or bn[0] == "miss":
            other = evaluate(bn if an[0] == "miss" else an, ctx)
            if op not in ("==", "!="):
                raise FormulaError("Missing (.) can only be compared with == or !=.")
            miss = _series(other, ctx).isna() if isinstance(other, pd.Series) else pd.Series(
                _is_missing(other), index=ctx.index)
            return (miss if op == "==" else ~miss).astype(float)
        a, b = evaluate(an, ctx), evaluate(bn, ctx)
        if isinstance(b, str) and _kind(a) == "number":
            code = _labelled_code(an, b, ctx)
            if code is not None:
                b = code
        elif isinstance(a, str) and _kind(b) == "number":
            code = _labelled_code(bn, a, ctx)
            if code is not None:
                a = code
        ka, kb = _kind(a), _kind(b)
        if "text" in (ka, kb) and "number" in (ka, kb):
            raise FormulaError("Text is compared with a number here. Put numbers without quotes, "
                               "or text in quotes for text variables.")
        if "date" in (ka, kb):
            a = _to_date(a, ctx)
            b = _to_date(b, ctx)
        sa, sb = _series(a, ctx), _series(b, ctx)
        unknown = sa.isna() | sb.isna()
        fn = {"==": lambda x, y: x == y, "!=": lambda x, y: x != y, "<": lambda x, y: x < y,
              "<=": lambda x, y: x <= y, ">": lambda x, y: x > y, ">=": lambda x, y: x >= y}[op]
        if "text" in (ka, kb):
            sa, sb = sa.fillna(""), sb.fillna("")
            if op not in ("==", "!="):
                return _bool_result(fn(sa.astype(str), sb.astype(str)), unknown)
        return _bool_result(fn(sa, sb).fillna(False).astype(bool), unknown)
    a, b = evaluate(an, ctx), evaluate(bn, ctx)
    ka, kb = _kind(a), _kind(b)
    if op == "+" and "text" in (ka, kb):
        if "number" in (ka, kb):
            raise FormulaError("Text and a number can't be added. Use string(x) to join a number to text.")
        sa, sb = _series(a, ctx), _series(b, ctx)
        out = sa.astype(object).where(sa.notna(), "") .astype(str) + sb.astype(object).where(sb.notna(), "").astype(str)
        return out.where(sa.notna() | sb.notna(), None).astype(object)
    if op == "-" and ka == "date" and kb == "date":
        return (_series(a, ctx) - _series(b, ctx)).dt.total_seconds() / 86400.0
    if "date" in (ka, kb) and op in ("+", "-"):
        d, x = (a, b) if ka == "date" else (b, a)
        if op == "-" and ka != "date":
            raise FormulaError("A date can't be subtracted from a number.")
        days = pd.to_timedelta(_num(x, ctx), unit="D")
        return _series(d, ctx) + days if op == "+" else _series(d, ctx) - days
    x, y = _num(a, ctx, "One side"), _num(b, ctx, "One side")
    with np.errstate(all="ignore"):
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if isinstance(y, pd.Series):
                y = y.mask(y == 0)
            elif y == 0:
                y = np.nan
            return x / y
        if op == "^":
            r = np.power(_series(x, ctx), y) if isinstance(x, pd.Series) else np.power(x, _series(y, ctx) if isinstance(y, pd.Series) else y)
            return _clean(r)
    raise FormulaError(f"“{op}” is not understood.")


def _clean(v):
    if isinstance(v, pd.Series):
        return v.replace([np.inf, -np.inf], np.nan)
    if isinstance(v, float) and (math.isinf(v)):
        return np.nan
    return v


def _to_date(v, ctx):
    if isinstance(v, str):
        try:
            return pd.Timestamp(v)
        except ValueError:
            raise FormulaError(f"“{v}” is not a date. Write dates like \"2024-01-31\".") from None
    if _kind(v) not in ("date", "missing"):
        raise FormulaError("A date is compared with something that is not a date.")
    return v


def _call(name: str, args: list, ctx: Context):
    name = ALIASES.get(name, name)
    if name is None or name not in FUNCTIONS:
        close = [f for f in FUNCTIONS if f.startswith(str(name)[:2])][:4]
        raise FormulaError(f"There is no function called {name}()."
                           + (f" Did you mean {', '.join(close)}()?" if close else ""))
    lo, hi, desc = FUNCTIONS[name]
    if not lo <= len(args) <= hi:
        raise FormulaError(f"{name}() takes {lo if lo == hi else f'{lo} to {hi}'} "
                           f"value{'s' if hi != 1 else ''}: {desc}.")
    if name in ROW_FUNCS:
        return _row_func(name, args, ctx)
    vals = [evaluate(a, ctx) for a in args]
    n = lambda i: _num(vals[i], ctx, f"The value given to {name}()")  # noqa: E731
    with np.errstate(all="ignore"):
        if name == "abs":
            return np.abs(n(0))
        if name == "sqrt":
            x = n(0)
            return _clean(np.sqrt(_series(x, ctx).mask(_series(x, ctx) < 0)) if isinstance(x, pd.Series) else (math.sqrt(x) if x >= 0 else np.nan))
        if name == "exp":
            return _clean(np.exp(n(0)))
        if name in ("ln", "log", "log10"):
            x = _series(n(0), ctx)
            x = x.mask(x <= 0)
            return np.log10(x) if name == "log10" else np.log(x)
        if name == "round":
            d = 0 if len(vals) == 1 else vals[1]
            if not isinstance(d, (int, float)) or isinstance(d, bool):
                raise FormulaError("round(x, d): d must be a number of decimals such as 0, 1 or 2.")
            x = _series(n(0), ctx)
            f = 10.0 ** int(d)
            return np.floor(x * f + 0.5) / f  # 2.5 -> 3, as people expect (not banker's rounding)
        if name == "floor":
            return np.floor(n(0))
        if name == "ceil":
            return np.ceil(n(0))
        if name == "int":
            return np.trunc(n(0))
        if name == "mod":
            x, y = _series(n(0), ctx), n(1)
            if isinstance(y, pd.Series):
                y = y.mask(y == 0)
            elif y == 0:
                y = np.nan
            return x - y * np.floor(x / y)
        if name in ("min", "max"):
            frame = pd.concat([_series(_num(v, ctx), ctx) for v in vals], axis=1)
            return frame.min(axis=1, skipna=True) if name == "min" else frame.max(axis=1, skipna=True)
    if name == "cond":
        t = _truth(vals[0], ctx)
        a, b = _series(vals[1], ctx), _series(vals[2], ctx)
        ka, kb = _kind(vals[1]), _kind(vals[2])
        if {ka, kb} == {"text", "number"}:
            raise FormulaError("cond(test, a, b): a and b must both be numbers or both be text.")
        out = b.copy() if kb != "missing" else a.copy()
        if ka == "text" or kb == "text":
            out = out.astype(object)
        yes = (t == 1).to_numpy()
        out[yes] = a[yes]
        out[~yes] = b[~yes]
        out[t.isna().to_numpy()] = None if out.dtype == object else np.nan
        return out
    if name == "missing":
        m = pd.Series(False, index=ctx.index)
        for v in vals:
            m |= _series(v, ctx).isna() if isinstance(v, pd.Series) else _is_missing(v)
        return m.astype(float)
    if name == "inlist":
        x = vals[0]
        k = _kind(x)
        sx = _series(x, ctx)
        m = pd.Series(False, index=ctx.index)
        for i, v in enumerate(vals[1:], start=1):
            if isinstance(v, str) and k == "number":
                code = _labelled_code(args[0], v, ctx)
                v = code if code is not None else v
            if (isinstance(v, str)) != (k == "text") and k != "missing":
                raise FormulaError("inlist(x, …): the values must be numbers for a number, or text in quotes for text.")
            m |= (sx == v).fillna(False).astype(bool)
        return _bool_result(m, sx.isna())
    if name == "inrange":
        sx = _series(n(0), ctx)
        lo_, hi_ = n(1), n(2)
        return _bool_result(((sx >= lo_) & (sx <= hi_)).fillna(False).astype(bool), sx.isna())
    if name in ("lower", "upper", "trim", "length", "substr", "contains", "startswith", "endswith"):
        s = _series(vals[0], ctx)
        if _kind(s) == "number":
            s = s.map(lambda x: None if _is_missing(x) else _num_text(x)).astype(object)
        elif _kind(s) == "date":
            raise FormulaError(f"{name}() works on text, not dates.")
        miss = s.isna()
        t = s.fillna("").astype(str)
        if name == "lower":
            out = t.str.lower()
        elif name == "upper":
            out = t.str.upper()
        elif name == "trim":
            out = t.str.strip()
        elif name == "length":
            return t.str.len().astype(float).mask(miss)
        elif name == "substr":
            start = int(vals[1]) if isinstance(vals[1], (int, float)) else 1
            if start < 1:
                start = 1
            count = int(vals[2]) if len(vals) > 2 and isinstance(vals[2], (int, float)) else None
            out = t.str.slice(start - 1, None if count is None else start - 1 + count)
        else:
            if not isinstance(vals[1], str):
                raise FormulaError(f"{name}(s, \"text\"): put the text to look for in quotes.")
            needle = vals[1].lower()
            low = t.str.lower()
            hit = (low.str.contains(needle, regex=False) if name == "contains" else
                   low.str.startswith(needle) if name == "startswith" else low.str.endswith(needle))
            return _bool_result(hit, miss)
        return out.where(~miss, None).astype(object)
    if name == "string":
        s = _series(vals[0], ctx)
        if _kind(s) == "date":
            return s.map(lambda x: None if _is_missing(x) or x is pd.NaT else x.strftime("%Y-%m-%d")).astype(object)
        return s.map(lambda x: None if _is_missing(x) else (_num_text(x) if not isinstance(x, str) else x)).astype(object)
    if name == "number":
        s = _series(vals[0], ctx)
        return pd.to_numeric(s.map(lambda x: x.strip().replace(",", "") if isinstance(x, str) else x),
                             errors="coerce").astype(float)
    if name == "date":
        v = vals[0]
        if isinstance(v, str):
            return _to_date(v, ctx)
        s = _series(v, ctx)
        return pd.to_datetime(s, errors="coerce", format="mixed")
    if name == "today":
        return pd.Timestamp.today().normalize()
    if name in ("year", "month", "day", "quarter", "dow"):
        d = vals[0]
        if isinstance(d, str):
            d = _to_date(d, ctx)
        s = _series(d, ctx)
        if _kind(s) != "date":
            if _kind(s) == "text":
                s = pd.to_datetime(s, errors="coerce", format="mixed")
            else:
                raise FormulaError(f"{name}() needs a date.")
        part = {"year": s.dt.year, "month": s.dt.month, "day": s.dt.day, "quarter": s.dt.quarter,
                "dow": (s.dt.dayofweek + 1) % 7}[name]
        return part.astype(float)
    if name == "datediff":
        a, b = _series(_to_date(vals[0], ctx), ctx), _series(_to_date(vals[1], ctx), ctx)
        unit = (vals[2] if len(vals) > 2 else "days")
        if not isinstance(unit, str) or unit.lower().rstrip("s") not in ("day", "month", "year"):
            raise FormulaError("datediff(start, end, unit): unit is \"days\", \"months\" or \"years\".")
        unit = unit.lower().rstrip("s")
        if unit == "day":
            return (b - a).dt.total_seconds() / 86400.0
        months = (b.dt.year - a.dt.year) * 12 + (b.dt.month - a.dt.month)
        months = months - (b.dt.day < a.dt.day).astype(float)  # only full months count
        months = months.astype(float)
        return months if unit == "month" else np.trunc(months / 12)
    raise FormulaError(f"{name}() is not available.")


def _num_text(x) -> str:
    f = float(x)
    return str(int(f)) if f.is_integer() else f"{f:g}"


def _row_func(name: str, args: list, ctx: Context):
    if name in ("countof", "anymatch"):
        target = evaluate(args[0], ctx)
        if isinstance(target, pd.Series):
            raise FormulaError(f"{name}(value, variables…): the first thing is the value to count, such as 1.")
        args = args[1:]
    cols: list[pd.Series] = []
    for a in args:
        if a[0] in ("pattern", "range") or a[0] == "var":
            for c in ctx.expand(a):
                cols.append(ctx.column(c))
        else:
            cols.append(_series(evaluate(a, ctx), ctx))
    if name in ("countof", "anymatch"):
        hits = pd.Series(0.0, index=ctx.index)
        for s in cols:
            if isinstance(target, str):
                hits += (s.astype(object) == target).fillna(False).astype(float)
            else:
                hits += (pd.to_numeric(s, errors="coerce") == float(target)).fillna(False).astype(float)
        return (hits > 0).astype(float) if name == "anymatch" else hits
    frame = pd.concat(cols, axis=1)
    if name == "rowcount":
        return frame.notna().sum(axis=1).astype(float)
    if name == "rowmiss":
        return frame.isna().sum(axis=1).astype(float)
    texts = [i for i, s in enumerate(cols) if _kind(s) == "text"]
    if texts:
        raise FormulaError(f"{name}() adds up numbers, but some of the variables hold text.")
    frame = frame.apply(pd.to_numeric, errors="coerce").astype(float)
    if name in ("rowsum", "rowtotal"):
        return frame.sum(axis=1, skipna=True, min_count=0)
    if name == "rowmean":
        return frame.mean(axis=1, skipna=True)
    if name == "rowmin":
        return frame.min(axis=1, skipna=True)
    return frame.max(axis=1, skipna=True)


# ---- what the window calls -----------------------------------------------------------------------
def compute(ds, text: str) -> tuple[pd.Series, list[str]]:
    """The formula's value for every row, and the variables it used."""
    ctx = Context(ds)
    value = evaluate(parse(text), ctx)
    return _series(_clean(value), ctx), ctx.used


def condition(ds, text: str) -> pd.Series:
    """Rows where a condition is true (missing counts as not true)."""
    if not (text or "").strip():
        return pd.Series(True, index=ds.df.index)
    ctx = Context(ds)
    t = _truth(evaluate(parse(text), ctx), ctx)
    return (t == 1).fillna(False).astype(bool)


def result_kind(s: pd.Series) -> str:
    k = _kind(s)
    return {"number": "numeric", "text": "text", "date": "date", "missing": "numeric"}[k]


def functions_help() -> list[dict]:
    return [{"name": k, "help": v[2]} for k, v in FUNCTIONS.items() if k not in ("rowtotal", "log")]


def as_storage(s: pd.Series) -> pd.Series:
    """A computed result in the form the dataset keeps: numbers as float, text as object, dates as dates."""
    k = _kind(s)
    if k == "text":
        return s.map(lambda x: None if _is_missing(x) else str(x)).astype(object).where(s.notna(), np.nan)
    if k == "date":
        return pd.to_datetime(s, errors="coerce")
    return pd.to_numeric(s, errors="coerce").astype(float)


__all__ = ["FormulaError", "parse", "compute", "condition", "result_kind", "functions_help", "as_storage",
           "_label_key"]
