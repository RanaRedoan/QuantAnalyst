"""The (i) next to a test: each test explains its own calculation with the table's numbers."""
import json

import numpy as np
import pandas as pd
import pytest

from quantanalyst import export, howto, stats, tables
from quantanalyst.data import Dataset


def data():
    rng = np.random.default_rng(3)
    n = 200
    df = pd.DataFrame({"sex": rng.choice([1, 2], n), "region": rng.choice([1, 2, 3], n),
                       "age": rng.normal(40, 10, n).round(), "inc": rng.normal(100, 30, n),
                       "o_1": rng.integers(0, 2, n), "o_2": rng.integers(0, 2, n), "o_3": rng.integers(0, 2, n)})
    ds = Dataset(df, "t", value_labels={"sex": {1: "Male", 2: "Female"}, "region": {1: "A", 2: "B", 3: "C"}})
    ds.variables["age"].kind = ds.variables["inc"].kind = "numeric"
    return ds


@pytest.mark.parametrize("test,row,col", [
    ("gof", "region", None), ("chi2", "region", "sex"), ("fisher", "sex", "sex2"), ("ttest", "age", "sex"),
    ("anova", "age", "region"), ("mannwhitney", "age", "sex"), ("kruskal", "age", "region"),
    ("correlation", "age", "inc"), ("cochran", "MR", None), ("mr_chi2", "MR", "region"),
])
def test_every_test_explains_its_steps(test, row, col):
    ds = data()
    ds.df["sex2"] = ds.df["sex"].sample(frac=1, random_state=1).to_numpy()
    ds.variables["sex2"] = ds.variables["sex"].__class__(**{**ds.variables["sex"].__dict__, "name": "sex2"})
    if row == "MR":
        row = ds.add_mr_set(["o_1", "o_2", "o_3"])
    res = stats.run(ds, test, row, col)
    how = res["how"]
    json.dumps(how)  # goes to the window as JSON
    assert how["question"] and len(how["steps"]) >= 3
    assert all(s["h"] for s in how["steps"])
    words = json.dumps(how, ensure_ascii=False)
    if res.get("p") is not None:
        assert howto.pv(res["p"]) in words  # the p-value shown on the card is the one explained


def test_chi_square_steps_use_the_real_numbers():
    ds = data()
    res = stats.run(ds, "chi2", "region", "sex")
    steps = {s["h"]: s for s in res["how"]["steps"]}
    observed = steps["Count the answers"]["table"]
    assert observed["head"] == ["", "Male", "Female", "Total"] and observed["rows"][-1][-1] == "200"
    assert f"χ² = {res['statistic']:.2f}" in " ".join(steps["Add up how far each cell is from its expected count"]["formula"])
    assert f"= {res['df']}" in steps["Degrees of freedom"]["formula"][0]


def test_an_explanation_that_fails_never_costs_the_test(monkeypatch):
    def boom(*a):
        raise ValueError("x")
    monkeypatch.setattr(howto, "chi2_independence", boom)
    res = stats.run(data(), "chi2", "region", "sex")
    assert "how" not in res and res["p"] is not None


def test_a_table_can_have_its_own_show_and_percent_in_excel(tmp_path):
    import openpyxl

    ds = data()
    ts = tables.build(ds, ["region", "sex"], [])
    ts[1]["display"], ts[1]["pct"] = "n", "c"   # chosen on that card; the other follows the top
    out = tmp_path / "t.xlsx"
    export.write(out, ts, display="both", layout="sheets")
    wb = openpyxl.load_workbook(out)
    contents = " ".join(str(c.value) for row in wb["Contents"].iter_rows() for c in row if c.value)
    assert "As chosen for each table" in contents
    first, second = wb.worksheets[1], wb.worksheets[2]
    text = lambda ws: [str(c.value) for row in ws.iter_rows() for c in row if c.value is not None]
    assert "%" in text(first) and "%" not in text(second)
