import numpy as np
import pandas as pd
import pyreadstat
import pytest

from quantanalyst import edit, expr, project, save
from quantanalyst.data import DataError, Dataset, load
from quantanalyst.server import create_app


def run(ds, **op):
    return edit.apply(ds, op)


def test_formulas(sample):
    s, used = expr.compute(sample, "income / hh_size")
    assert used == ["income", "hh_size"]
    assert s.iloc[0] == pytest.approx(sample.df.income.iloc[0] / sample.df.hh_size.iloc[0])
    f = expr.compute(sample, 'age >= 30 & sex == "Female"')[0]
    expect = ((sample.df.age >= 30) & (sample.df.sex == 2)).astype(float)
    assert (f == expect).all()
    assert (expr.compute(sample, "rowsum(news_*)")[0] == sample.df[[f"news_{i}" for i in range(1, 6)]].sum(axis=1)).all()
    assert (expr.compute(sample, "rowsum(news_1 to news_5)")[0] == expr.compute(sample, "countof(1, news_*)")[0]).all()
    assert expr.compute(sample, "2^3^2")[0].iloc[0] == 512
    assert expr.compute(sample, "round(2.5)")[0].iloc[0] == 3
    assert list(expr.compute(sample, 'cond(age < 30, "young", "older")')[0].unique()) != []
    assert expr.compute(sample, "_n")[0].iloc[-1] == sample.n_rows


def test_missing_stays_missing(sample):
    inc = sample.df.income
    assert inc.isna().any()
    gt = expr.compute(sample, "income > 1000")[0]
    assert gt[inc.isna()].isna().all()  # unknown, not "true" as in Stata
    assert (expr.compute(sample, "income == .")[0] == inc.isna().astype(float)).all()
    assert not expr.condition(sample, "income > 1000")[inc.isna()].any()


@pytest.mark.parametrize("formula, words", [
    ("age >=", "stops too early"), ("sex = 1", "=="), ("agee + 1", "Did you mean age"),
    ('sex == "Mal"', "not a label"), ("(age + 1", "not closed"), ("foo(1)", "no function"),
    ("district + \"x\"", "can't be added"), ("age $ 2", "can't be used"),
])
def test_formula_errors_are_plain(sample, formula, words):
    with pytest.raises(expr.FormulaError) as e:
        expr.compute(sample, formula)
    assert words.lower() in str(e.value).lower()


def test_edit_undo_redo_and_log(sample):
    n0 = sample.n_rows
    run(sample, op="set_cell", row=0, var="sex", value="Female")
    assert sample.df.sex.iloc[0] == 2
    run(sample, op="rename", var="age", to="age_years")
    run(sample, op="compute", name="adult", expr="age_years >= 40", label="40 or older")
    assert sample.variables["adult"].label == "40 or older"
    run(sample, op="drop_rows", **{"if": "age_years < 20"})
    assert sample.n_rows < n0
    log = edit.log_entries(sample)
    assert [e["cmd"].split()[0] for e in log] == ["replace", "rename", "generate", "drop"]
    edit.undo(sample)
    edit.undo(sample)
    assert sample.n_rows == n0 and "adult" not in sample.df
    edit.redo(sample)
    assert "adult" in sample.df and len(edit.log_entries(sample)) == 3
    run(sample, op="label", var="sex", label="Gender")
    with pytest.raises(DataError):
        edit.redo(sample)  # a new change clears redo
    text = edit.log_text(sample)
    assert "rename age age_years" in text and 'label variable sex "Gender"' in text


def test_bad_cell_values(sample):
    with pytest.raises(DataError, match="holds numbers"):
        run(sample, op="set_cell", row=0, var="age", value="old")
    run(sample, op="set_cell", row=0, var="age", value="")
    assert pd.isna(sample.df.age.iloc[0])
    run(sample, op="set_cell", row=1, var="age", value="33.5")
    assert sample.df.age.iloc[1] == 33.5


def test_if_else_and_recode(sample):
    run(sample, op="compute", name="agegrp", cases=[
        {"if": "age < 30", "value": "1", "label": "Under 30"},
        {"if": "age < 50", "value": "2", "label": "30 to 49"}], **{"else": {"value": "3", "label": "50+"}})
    a = sample.df.age
    expect = np.where(a < 30, 1, np.where(a < 50, 2, 3))
    assert (sample.df.agegrp.to_numpy() == expect).all()
    assert sample.variables["agegrp"].value_labels == {1: "Under 30", 2: "30 to 49", 3: "50+"}
    assert sample.variables["agegrp"].kind == "categorical"
    run(sample, op="recode", var="satisfaction", into="sat3", rules=[
        {"old": "1/2", "new": "1", "label": "Low"}, {"old": "3", "new": "2", "label": "Middle"},
        {"old": "4 to max", "new": "3", "label": "High"}], **{"else": "missing"})
    cols = list(sample.df.columns)
    assert cols.index("sat3") == cols.index("satisfaction") + 1
    s, r = sample.df.satisfaction, sample.df.sat3
    assert (r[s <= 2] == 1).all() and (r[s >= 4] == 3).all()
    run(sample, op="recode", var="district", rules=[{"old": "3, 4", "new": "3", "label": "South-west"}])
    assert set(sample.df.district.dropna().unique()) == {1, 2, 3}
    assert 4 not in sample.variables["district"].value_labels


def test_replace_if_keeps_other_rows(sample):
    before = sample.df.hh_size.copy()
    run(sample, op="compute", name="hh_size", replace=True, expr="10", **{"if": "hh_size > 10"})
    after = sample.df.hh_size
    assert after.max() == 10 and (after[before <= 10] == before[before <= 10]).all()


def test_drop_vars_updates_sets(sample):
    sample.add_mr_set([f"news_{i}" for i in range(1, 6)])
    sample.set_weight("weight")
    run(sample, op="drop_vars", vars=["news_1", "weight"])
    st = next(iter(sample.mr_sets.values()))
    assert "news_1" not in st["members"] and sample.weight is None


def test_value_labels(sample):
    run(sample, op="value_labels", var="owns_phone", labels=[{"code": "0", "label": "No phone"}, {"code": "1", "label": "Phone"}])
    assert sample.variables["owns_phone"].value_labels == {0: "No phone", 1: "Phone"}
    with pytest.raises(DataError):
        run(sample, op="value_labels", var="owns_phone", labels=[{"code": "x", "label": "bad"}])


def _dta(tmp_path):
    df = pd.DataFrame({"sex": [1, 2, 2, 1, np.nan], "age": [30, 41, 25, 52, 19], "name": ["a", "b", "", "d", "e"]})
    p = tmp_path / "t.dta"
    pyreadstat.write_dta(df, str(p), column_labels=["Sex", "Age", "Name"],
                         variable_value_labels={"sex": {1: "Male", 2: "Female"}})
    return p


@pytest.mark.parametrize("fmt", ["dta", "sav", "xlsx", "csv"])
def test_save_round_trip(tmp_path, fmt):
    ds = load(_dta(tmp_path))
    run(ds, op="compute", name="older", expr="age >= 30", label="30 or older")
    run(ds, op="value_labels", var="older", labels=[["0", "No"], ["1", "Yes"]])
    out = tmp_path / f"out.{fmt}"
    save.write(ds, str(out), fmt)
    back = load(out)
    assert back.n_rows == 5 and "older" in back.columns
    assert list(back.df.older.fillna(-1)) == [1, 1, 0, 1, 0]
    if fmt in ("dta", "sav"):
        assert back.variables["older"].label == "30 or older"
        assert back.variables["older"].value_labels == {0: "No", 1: "Yes"}
        assert back.variables["sex"].value_labels == {1: "Male", 2: "Female"}


def test_stata_names_are_made_valid(tmp_path):
    ds = Dataset(pd.DataFrame({"How old are you?": [1, 2], "2nd": [3, 4]}), "x.xlsx")
    out = tmp_path / "x.dta"
    notes = save.write(ds, str(out), "dta")
    assert notes and set(load(out).columns) == {"How_old_are_you", "v2nd"}


def test_project_replays_edits(tmp_path):
    p = _dta(tmp_path)
    ds = load(p)
    run(ds, op="rename", var="age", to="age_years")
    run(ds, op="compute", name="older", expr="age_years >= 30")
    text = project.dumps(ds, {})
    again = load(p)
    warnings = project.apply(again, project.loads(text))
    assert not warnings and "older" in again.columns and "age_years" in again.columns
    assert len(edit.log_entries(again)) == 2
    assert load(p).columns == ["sex", "age", "name"]  # the data file itself is unchanged


def test_server_edit_flow(tmp_path):
    c = create_app().test_client()
    c.post("/api/sample")
    r = c.post("/api/edit", json={"op": "rename", "var": "age", "to": "age_years"}).json
    assert r["renamed"] == {"age": "age_years"} and r["dataset"]["history"]["n"] == 1
    pv = c.post("/api/compute/preview", json={"name": "x", "expr": "age_years * 2"}).json
    assert pv["summary"]["valid"] > 0 and pv["sample"]["rows"]
    assert "error" in c.post("/api/compute/preview", json={"name": "x", "expr": "age_years *"}).json
    assert c.post("/api/condition/count", json={"if": "age_years < 25"}).json["n"] > 0
    assert c.post("/api/undo").json["dataset"]["history"]["n"] == 0
    assert c.post("/api/redo").json["dataset"]["history"]["undo"]
    assert "rename age age_years" in c.get("/api/log").json["text"]
    out = tmp_path / "s.sav"
    assert c.post("/api/data/save", json={"path": str(out), "with_log": True}).json["saved"]
    assert out.exists() and out.with_suffix(".log").exists()
    x = c.post("/api/data/save", json={"format": "xlsx"})
    assert x.status_code == 200 and x.data[:2] == b"PK"


def test_never_overwrites_original_without_asking(tmp_path):
    p = _dta(tmp_path)
    c = create_app().test_client()
    c.post("/api/open", json={"path": str(p)})
    r = c.post("/api/data/save", json={"path": str(p)}).json
    assert r.get("confirm_overwrite")
    assert c.post("/api/data/save", json={"path": str(p), "overwrite": True}).json["saved"]


def test_big_file_is_quick(tmp_path):
    import time

    rng = np.random.default_rng(1)
    n, k = 3500, 600
    df = pd.DataFrame({f"v{i}": rng.integers(0, 6, n).astype(float) for i in range(k)})
    df.iloc[::7, 3] = np.nan
    ds = Dataset(df, "big.dta")
    t = time.time()
    run(ds, op="compute", name="tot", expr="rowsum(v1 to v50)")
    run(ds, op="set_cell", row=5, var="v3", value="2")
    run(ds, op="drop_rows", **{"if": "v1 == 0"})
    edit.undo(ds)
    assert time.time() - t < 8


def test_unsaved_changes_are_kept_and_restored(tmp_path):
    from quantanalyst.journal import Journal
    from quantanalyst.server import State

    p = _dta(tmp_path)
    st = State()
    st.journal = Journal(tmp_path / "recovery")
    c = create_app(st).test_client()
    assert "recovery" not in c.post("/api/open", json={"path": str(p)}).json
    c.post("/api/edit", json={"op": "rename", "var": "age", "to": "age_years"})
    c.post("/api/edit", json={"op": "compute", "name": "older", "expr": "age_years >= 30"})
    assert len(list((tmp_path / "recovery").glob("*.json"))) == 1
    assert c.get("/api/unsaved").json["log_path"].endswith("t changes.log")
    # the app closed without saving: opening the file again offers the changes
    rec = c.post("/api/open", json={"path": str(p)}).json["recovery"]
    assert rec["n"] == 2 and rec["cmds"][0] == "rename age age_years"
    ds = c.post("/api/recovery", json={"action": "restore"}).json["dataset"]
    assert ds["history"]["n"] == 2 and ds["history"]["unsaved"]
    # saving the data removes the safety copy
    c.post("/api/data/save", json={"path": str(tmp_path / "t2.dta")})
    assert not list((tmp_path / "recovery").glob("*.json"))
    c.post("/api/open", json={"path": str(p)})
    c.post("/api/edit", json={"op": "label", "var": "age", "label": "x"})
    c.post("/api/discard")
    assert "recovery" not in c.post("/api/open", json={"path": str(p)}).json
