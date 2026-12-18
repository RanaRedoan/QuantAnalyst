import pandas as pd
import pyreadstat
import pytest

from quantanalyst.data import DataError, excel_sheets, load


def test_csv_with_semicolons_and_cp1252(tmp_path):
    p = tmp_path / "d.csv"
    p.write_bytes("name;score;city\nAnn;3;Dhaka\nBé;4;Khulna\n;;\n".encode("cp1252"))
    ds = load(p)
    assert ds.n_rows == 2 and list(ds.df.columns) == ["name", "score", "city"]
    assert ds.var("city").kind == "categorical"


def test_excel_sheets_and_sheet_choice(tmp_path):
    p = tmp_path / "book.xlsx"
    with pd.ExcelWriter(p) as w:
        pd.DataFrame({"a": [1, 2]}).to_excel(w, sheet_name="First", index=False)
        pd.DataFrame({"b": [5, 6, 7]}).to_excel(w, sheet_name="Second", index=False)
    assert excel_sheets(p) == ["First", "Second"]
    ds = load(p, sheet="Second")
    assert ds.n_rows == 3 and "Second" in ds.name


def test_stata_labels(tmp_path):
    p = tmp_path / "s.dta"
    df = pd.DataFrame({"sex": [1, 2, 2, 1, 2], "age": [20.5, 31, 44, 25, 60]})
    pyreadstat.write_dta(df, str(p), column_labels=["Sex of respondent", "Age"],
                         variable_value_labels={"sex": {1: "Male", 2: "Female"}})
    ds = load(p)
    assert ds.var("sex").label == "Sex of respondent"
    assert ds.var("sex").kind == "categorical"
    assert ds.var("age").kind == "numeric"
    assert [t for _, t in ds.categories("sex")] == ["Male", "Female"]
    assert ds.rows(0, 1)[0][0] == "Male"
    assert ds.rows(0, 1, use_labels=False)[0][0] == "1"


def test_spss_labels_include_unused_codes(tmp_path):
    p = tmp_path / "s.sav"
    df = pd.DataFrame({"q1": [1.0, 1.0, 2.0, None]})
    pyreadstat.write_sav(df, str(p), column_labels=["Do you agree?"],
                         variable_value_labels={"q1": {1: "Yes", 2: "No", 3: "Don't know"}})
    ds = load(p)
    assert [t for _, t in ds.categories("q1")] == ["Yes", "No", "Don't know"]
    assert ds.var("q1").n_missing == 1


def test_unsupported_and_missing(tmp_path):
    with pytest.raises(DataError):
        load(tmp_path / "x.pdf")
    with pytest.raises(DataError):
        load(tmp_path / "nothing.csv")


def test_kind_and_weight_rules(sample):
    with pytest.raises(DataError):
        sample.set_weight("district_text_does_not_exist")
    sample.set_kind("education", "numeric")
    assert sample.var("education").kind == "numeric"
    sample.set_weight("weight")
    assert sample.weights().sum() > 0


def test_overview_and_codebook_count_from_the_data():
    from quantanalyst.sample import sample_dataset
    d = sample_dataset()
    ov = d.overview()
    assert sum(ov["kinds"].values()) == d.n_cols
    assert all(0 < m["n_missing"] < d.n_rows for m in ov["most_missing"])
    cb = d.codebook("district")
    assert cb["valid"] + cb["missing"] == d.n_rows
    assert sum(c["n"] for c in cb["codes"]) == cb["valid"]
    assert all(c["label"] for c in cb["codes"])
    age = d.codebook("age")
    assert "stats" in age and "codes" not in age
    hh = d.codebook("hhid")
    assert hh.get("all_unique") or "top" in hh or "stats" in hh


def test_dates_from_excel_and_csv_are_counted(tmp_path):
    import pandas as pd
    from quantanalyst.data import load
    from quantanalyst import tables
    df = pd.DataFrame({"day": pd.to_datetime(["2026-10-27", "2026-10-27", "2026-10-28"]),
                       "grp": ["a", "b", "a"]})
    df.to_excel(tmp_path / "d.xlsx", index=False)
    df.to_csv(tmp_path / "d.csv", index=False)
    for f in ("d.xlsx", "d.csv"):
        d = load(tmp_path / f)
        assert d.variables["day"].kind == "date"
        assert [c["n"] for c in d.codebook("day")["codes"]] == [2, 1]
        t = tables.table(d, "grp", ["day"], False, False)
        assert sorted(c["n"] for c in t["rows"][-1]["cells"]) == [1, 2, 3]  # each day + total
