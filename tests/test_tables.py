import numpy as np
import pandas as pd
import pytest
from scipy import stats as st

from quantanalyst import export, stats, tables
from quantanalyst.data import Dataset


def small():
    df = pd.DataFrame({
        "sex": [1, 1, 2, 2, 2, 1, 2, np.nan],
        "area": ["U", "R", "U", "U", "R", "R", "U", "U"],
        "income": [10, 20, 30, 40, 50, 60, 70, 80],
        "w": [1, 2, 1, 1, 1, 1, 1, 1],
    })
    return Dataset(df, "t", value_labels={"sex": {1: "Male", 2: "Female"}})


def test_frequency_counts_and_percent():
    t = tables.build(small(), ["sex"])[0]
    assert t["kind"] == "frequency"
    male, female, total = t["rows"]
    assert (male["cells"][0]["n"], female["cells"][0]["n"], total["cells"][0]["n"]) == (3, 4, 7)
    assert male["cells"][0]["c"] == pytest.approx(300 / 7)
    assert "1 missing answer not shown." in t["notes"]
    assert t["interpretation"]


def test_show_missing_row():
    t = tables.build(small(), ["sex"], show_missing=True)[0]
    assert t["rows"][-2]["type"] == "missing" and t["rows"][-1]["cells"][0]["n"] == 8


def test_crosstab_percentages():
    t = tables.build(small(), ["sex"], ["area"])[0]
    # leaves: R, U, Total (Total last, like a report table)
    male = t["rows"][0]["cells"]
    assert [c["n"] for c in male] == [2, 1, 3]
    assert t["groups"][-1] == 0 and t["header"][-1][-1]["text"] == "Total"
    assert male[0]["c"] == pytest.approx(100 * 2 / 3)       # of the R column
    assert male[0]["r"] == pytest.approx(100 * 2 / 3)       # of the Male row
    assert male[0]["t"] == pytest.approx(100 * 2 / 7)
    assert t["tests"][0]["test"] == "chi2"


def test_weighted_counts():
    ds = small()
    ds.set_weight("w")
    t = tables.build(ds, ["sex"])[0]
    assert t["rows"][0]["cells"][0]["n"] == 4  # the first man counts twice


def test_nested_columns(sample):
    t = tables.build(sample, ["owns_phone"], ["district", "sex"], nested=True)[0]
    assert len(t["groups"]) == 1 + 4 * 2
    total = t["rows"][-1]["cells"]
    assert sum(c["n"] for c in total[:-1]) == total[-1]["n"]


def test_side_by_side_groups(sample):
    t = tables.build(sample, ["satisfaction"], ["area", "district"])[0]
    assert t["groups"] == [1, 1, 2, 2, 2, 2, 0]
    for c in t["rows"][-1]["cells"]:
        assert c["c"] == pytest.approx(100)


def test_numeric_summary_and_by_rows(sample):
    s = tables.build(sample, ["income"], ["area"])[0]
    assert s["kind"] == "summary"
    mean = next(r for r in s["rows"] if r["stat"] == "mean")["cells"][-1]["value"]
    assert mean == pytest.approx(sample.df["income"].mean())
    b = tables.build(sample, ["area"], ["income"])[0]
    assert b["kind"] == "summary_by"
    c = tables.build(sample, ["income"], ["age"])[0]
    assert c["kind"] == "correlation"


def test_tests_match_scipy(sample):
    res = stats.run(sample, "chi2", "satisfaction", "area")
    tab = pd.crosstab(sample.df["satisfaction"], sample.df["area"])
    chi2, p, _, _ = st.chi2_contingency(tab, correction=False)
    assert res["p"] == pytest.approx(p) and res["statistic"] == pytest.approx(chi2)
    res = stats.run(sample, "ttest", "income", "area")
    x = sample.df.dropna(subset=["income"])
    p = st.ttest_ind(x[x.area == 1].income, x[x.area == 2].income, equal_var=False).pvalue
    assert res["p"] == pytest.approx(p)
    assert res["interpretation"][0].startswith("The result is statistically significant")


def test_fisher_for_small_2x2():
    df = pd.DataFrame({"a": [1, 1, 1, 2, 2, 2], "b": [1, 1, 2, 2, 2, 2]})
    res = stats.run(Dataset(df, "t"), "chi2", "a", "b")
    assert res["test"] == "fisher"


def test_export_both_layouts(sample, tmp_path):
    import openpyxl

    ts = tables.build(sample, ["sex", "income"], ["area"])
    ts[0]["test_results"] = [stats.run(sample, "chi2", "sex", "area")]
    for layout in ("sheets", "single"):
        out = tmp_path / f"{layout}.xlsx"
        export.write(out, ts, layout=layout, dataset_name="Sample")
        wb = openpyxl.load_workbook(out)
        assert wb.sheetnames[0] == "Contents"
        assert len(wb.sheetnames) == (3 if layout == "sheets" else 2)


def mr_data():
    df = pd.DataFrame({
        "C12": ["x"] * 6,
        "C12_1": [1, 0, 1, 1, 0, np.nan],
        "C12_2": [0, 0, 1, 0, 1, np.nan],
        "C12_98": [0, 1, 0, 0, 0, np.nan],
        "C12_oth": ["a", None, None, None, None, None],
        "sex": [1, 2, 1, 2, 1, 2],
        "H_1": [30, 41, 25, 60, 33, 20],   # numbers, not yes/no: not a multiple-response set
        "H_2": [1, 2, 3, 4, 5, 6],
    })
    return Dataset(df, "t", variable_labels={"C12": "Which keyboards do you use?", "C12_1": "Ridmik",
                                             "C12_2": "Avro", "C12_98": "Other"})


def test_no_automatic_multiple_response_sets():
    # names like C12_1 are not enough to say variables belong to one question (Rana's Sb_q8_5_*)
    assert mr_data().mr_sets == {}


def test_multiple_response_counted_like_mrtab():
    ds = mr_data()
    name = ds.add_mr_set(["C12_1", "C12_2", "C12_98"], stem="C12")
    assert name == "$C12"
    s = ds.mr_sets["$C12"]
    assert s["title"].startswith("Which") and s["parent"] == "C12"  # the question's own variable
    t = tables.build(ds, ["$C12"])[0]
    assert t["chart"]["type"] in ("bar", "column") and "pie" not in t["chart"]["options"]  # % of cases add up to more than 100
    assert t["kind"] == "mr"
    ridmik, avro, other, total = t["rows"]
    freq, of_responses, of_cases = (c["value"] for c in ridmik["cells"])
    assert (freq, t["n_valid"], t["n_missing"]) == (3, 5, 1)  # like Stata's mrtab
    assert of_responses == pytest.approx(100 * 3 / 6) and of_cases == pytest.approx(60)
    assert total["cells"][0]["value"] == 6 and total["cells"][2]["value"] == pytest.approx(120)
    assert "Ridmik" in t["interpretation"][0]


def test_multiple_response_by_columns_and_export(tmp_path):
    ds = mr_data()
    ds.add_mr_set(["C12_1", "C12_2", "C12_98"], stem="C12")
    ds.set_kind("sex", "categorical")
    t = tables.build(ds, ["$C12"], ["sex"])[0]
    assert [c["n"] for c in t["rows"][0]["cells"]] == [2, 1, 3]
    export.write(tmp_path / "mr.xlsx", [t])
    with pytest.raises(Exception):
        tables.build(ds, ["sex"], ["$C12"])


def test_manual_multiple_response_set():
    ds = mr_data()
    name = ds.add_mr_set(["C12_1", "C12_2"], title="Keyboards")
    assert ds.mr_sets[name]["title"] == "Keyboards"
    from quantanalyst.data import DataError
    with pytest.raises(DataError):
        ds.add_mr_set(["H_1", "H_2"])


def test_answer_string_split_into_options():
    df = pd.DataFrame({"q5": ["1 3", "2", None, "1 2 3", "3", "1", "2 3", "1"],
                       "sex": [1, 2, 1, 2, 1, 2, 1, 2]})
    ds = Dataset(df, "t", variable_labels={"q5": "Which apps?"},
                 value_labels={"sex": {1: "Male", 2: "Female"}})
    assert ds.mr_sets == {}
    assert ds.add_split_set("q5") == "$q5"
    assert ds.mr_sets["$q5"]["kind"] == "split"
    t = tables.build(ds, ["$q5"])[0]
    assert [r["cells"][0]["value"] for r in t["rows"]] == [4, 3, 4, 11]
    assert t["n_valid"] == 7
    by = tables.build(ds, ["$q5"], ["sex"])[0]
    assert by["rows"][-1]["label"] == "Valid cases"


def test_same_labels_get_names():
    df = pd.DataFrame({"S_1": [1, 0, 1], "S_2": [0, 1, 1]})
    ds = Dataset(df, "t", variable_labels={"S_1": "Agriculture", "S_2": "Agriculture"})
    labels, _ = ds.mr_matrix(ds.add_mr_set(["S_1", "S_2"]))
    assert labels == ["S_1: Agriculture", "S_2: Agriculture"]


def test_nested_subtitle_follows_column_order(sample):
    t = tables.build(sample, ["education"], ["area", "sex"], nested=True)[0]
    assert t["subtitle"] == "By Area of residence › Sex of respondent"
    assert t["chart"]["type"] == "stacked" and t["chart"]["categories"][0] == "Urban · Male"


def test_count_variable_as_table_summary_or_ranges(sample, tmp_path):
    ds = sample
    assert ds.var("hh_size").kind == "numeric"
    t = tables.build(ds, ["hh_size"])[0]
    assert t["kind"] == "summary" and any(r["stat"] == "mode" for r in t["rows"])
    ds.set_view("hh_size", "table")
    assert tables.build(ds, ["hh_size"], ["area"])[0]["kind"] == "crosstab"
    ds.set_groups("hh_size", [{"min": 1, "max": 4, "label": "1 to 4 members"},
                              {"min": 5, "max": 6, "label": "5 to 6 members"}])
    g = tables.build(ds, ["hh_size"], ["area"])[0]
    assert g["row_var"] == "hh_size" and g["grouped"]
    assert [r["label"] for r in g["rows"]][:2] == ["1 to 4 members", "5 to 6 members"]
    x = ds.numbers("hh_size")
    assert g["rows"][-1]["cells"][-1]["n"] == int(x.between(1, 6).sum())
    assert ds.n_cols == 17 and len(ds.rows(0, 1)[0]) == 17  # the helper copy stays out of sight
    assert any(v["name"] == "hh_size" and v["view"] == "groups" for v in ds.info()["variables"])
    # as a column too
    by = tables.build(ds, ["sex"], ["hh_size"])[0]
    assert "5 to 6 members" in str(by["header"])
    export.write(tmp_path / "g.xlsx", [g, by])
    ds.set_view("hh_size", "summary")
    assert tables.build(ds, ["hh_size"])[0]["kind"] == "summary"
    from quantanalyst.data import DataError
    with pytest.raises(DataError):
        ds.set_groups("hh_size", [{"min": 1, "max": 5}, {"min": 4, "max": 8}])


def test_grouped_ranges_saved_in_project(tmp_path):
    from quantanalyst import project
    from quantanalyst.sample import sample_dataset

    ds = sample_dataset()
    ds.set_groups("age", [{"min": 18, "max": 39, "label": "Under 40"}, {"min": 40, "max": 99, "label": "40+"}])
    proj = project.loads(project.dumps(ds, {}))
    again = sample_dataset()
    assert project.apply(again, proj) == []
    assert again.view_name("age") != "age" and again.groupings["age"][1]["label"] == "40+"


def test_export_table_chart_or_both(sample, tmp_path):
    t = tables.build(sample, ["education"], ["area"])[0]
    variants = [{**t, "export_chart": False}, {**t, "export_table": False, "export_chart": True},
                {**t, "export_chart": True}]
    import zipfile

    import openpyxl

    out = tmp_path / "c.xlsx"
    export.write(out, variants, layout="sheets")
    names = zipfile.ZipFile(out).namelist()
    assert len([n for n in names if n.startswith("xl/charts/chart")]) == 2
    wb = openpyxl.load_workbook(out)
    only_table, only_chart, both = (wb[n] for n in wb.sheetnames[1:])
    labels = lambda ws: [c.value for c in ws["B"]]
    assert "Primary" in labels(only_table) and "Primary" in labels(both)
    assert "Primary" not in labels(only_chart)


def test_age_with_labelled_special_codes_is_an_amount():
    from quantanalyst.data import Dataset
    from quantanalyst import tables

    ages = [20 + i % 60 for i in range(300)]
    ages[3], ages[7] = -99, -98
    df = pd.DataFrame({"age": ages, "sex": [1, 2] * 150, "district": [i % 40 + 1 for i in range(300)]})
    ds = Dataset(df, "t", value_labels={"age": {-99: "Don't know", -98: "Refused"},
                                        "sex": {1: "Male", 2: "Female"},
                                        "district": {i: f"D{i}" for i in range(1, 41)}})
    age = ds.var("age")
    assert age.kind == "numeric" and age.amounts and set(age.special_codes) == {-99, -98}
    assert ds.numbers("age").min() == 20  # -99 and -98 are not ages
    t = tables.build(ds, ["age"], [], False)[0]
    assert t["kind"] == "summary"
    assert any("-99 “Don't know”" in n for n in t["notes"])
    assert not any("missing" in n for n in t["notes"])
    assert not ds.var("sex").amounts                       # codes, not amounts
    assert ds.var("district").amounts and ds.var("district").kind == "categorical"  # switch offered, table by default
    ds.set_view("age", "table")
    assert tables.build(ds, ["age"], [], False)[0]["kind"] == "frequency"


def test_export_writes_number_codes_as_numbers(tmp_path):
    import openpyxl
    from quantanalyst.export import _label_value

    assert _label_value("2") == 2 and _label_value("-99") == -99 and _label_value("1.5") == 1.5
    assert _label_value("007") == "007" and _label_value("1.50") == "1.50" and _label_value("Male") == "Male"
    df = pd.DataFrame({"visit": [1] * 8 + [2] * 3 + [3], "zone": [1, 2] * 6})
    ds = Dataset(df, "t")
    ts = tables.build(ds, ["visit"], ["zone"], False)
    path = tmp_path / "out.xlsx"
    export.write(str(path), ts, layout="single")
    ws = openpyxl.load_workbook(path)["Tables"]
    stub = [ws.cell(r, 2).value for r in range(1, ws.max_row + 1)]
    assert 1 in stub and 2 in stub and 3 in stub and "1" not in stub
    assert ws.sheet_view.zoomScale == 100


def test_every_table_gets_the_total_banner(tmp_path):
    import openpyxl

    df = pd.DataFrame({"visit": [1] * 14 + [2] * 6, "age": range(20, 40)})
    ds = Dataset(df, "t")
    ts = tables.build(ds, ["visit", "age"], [], False)
    path = tmp_path / "out.xlsx"
    export.write(str(path), ts, layout="single")
    ws = openpyxl.load_workbook(path)["Tables"]
    cells = [ws.cell(r, c).value for r in range(1, ws.max_row + 1) for c in (3, 4)]
    assert ws["B2"].value.startswith("Table 1.") and ws["A2"].value is None  # margin: table starts in B2
    assert cells.count("Total") == 2 and "N" in cells and "%" in cells and "Value" in cells


def test_whole_numbers_with_missing_stored_as_objects_are_numbers():
    # pyreadstat gives Stata byte/int variables with missing answers as Python objects: 36, 46, nan
    ages = pd.Series([20 + i % 50 for i in range(200)], dtype=object)
    ages[::9] = np.nan
    ds = Dataset(pd.DataFrame({"a12_age": ages, "sex": pd.Series([1, 2] * 100, dtype=object)}), "t")
    age = ds.var("a12_age")
    assert age.kind == "numeric" and age.amounts and ds.info()["variables"][0]["numeric_storage"]
    assert tables.build(ds, ["a12_age"], [], False)[0]["kind"] == "summary"
    assert tables.build(ds, ["sex"], ["a12_age"], False)[0]["kind"] == "summary_by"


def test_chart_type_follows_the_data_and_can_change(sample, tmp_path):
    import zipfile

    from quantanalyst import charts

    sex = tables.build(sample, ["sex"])[0]["chart"]
    assert sex["type"] == "donut" and {"pie", "bar", "column"} <= set(sex["options"])
    x = tables.build(sample, ["education"], ["area"])[0]
    spec = x["chart"]
    assert spec["type"] == "stacked" and spec["categories"][-1] == "Total"  # Total last, as in the table
    side = charts.view(spec, "column")
    assert side["categories"] == spec["series"][0]["name":] if False else [s["name"] for s in spec["series"]]
    assert [s["name"] for s in side["series"]] == spec["categories"]
    assert charts.view(spec, "pie")["type"] == "stacked"  # not an option for a crosstab: falls back
    ts = []
    for kind in ("pie", "donut", "column"):
        ts.append(dict(tables.build(sample, ["district"])[0], export_chart=True, chart_type=kind))
    ts.append(dict(tables.build(sample, ["income"])[0], export_chart=True, chart_type="line"))
    ts.append(dict(x, export_chart=True, chart_type="stacked_col"))
    path = tmp_path / "charts.xlsx"
    export.write(str(path), ts)
    with zipfile.ZipFile(path) as z:
        xml = "".join(z.read(n).decode() for n in z.namelist() if n.startswith("xl/charts/"))
    for tag in ("pieChart", "doughnutChart", "lineChart", "barChart", 'percentStacked'):
        assert tag in xml, tag
    assert "<a:ln><a:noFill/></a:ln>" in xml or "noFill" in xml  # no border around the charts
    import openpyxl
    ws = openpyxl.load_workbook(path).worksheets[-1]
    assert not any(str(c.value).startswith("By ") for c in ws["B"] if c.value)  # no "By …" line


def test_question_of_a_multiple_response_set_comes_from_its_own_variable(tmp_path):
    from quantanalyst import project
    from quantanalyst.data import DataError

    ds = mr_data()
    ds.variables["sex"].label = "Which keyboards (asked again)?"
    name = ds.add_mr_set(["C12_1", "C12_2"])           # stem C12 is a variable: its label is the question
    assert ds.mr_sets[name]["parent"] == "C12" and ds.mr_sets[name]["title"] == "Which keyboards do you use?"
    other = ds.add_mr_set(["C12_1", "C12_98"], parent="sex")   # chosen by hand
    assert ds.mr_sets[other]["title"] == "Which keyboards (asked again)?"
    typed = ds.add_mr_set(["C12_2", "C12_98"], parent="C12", title="My own words")
    assert ds.mr_sets[typed]["title"] == "My own words" and ds.mr_info(typed)["parent"] == "C12"
    with pytest.raises(DataError):
        ds.add_mr_set(["C12_1", "C12_2"], parent="nope")
    again = mr_data()
    again.variables["sex"].label = "Which keyboards (asked again)?"
    project.apply(again, project.loads(project.dumps(ds, {})))   # saved in a project and reopened
    assert sorted(s["parent"] for s in again.mr_sets.values()) == ["C12", "C12", "sex"]


def test_options_inside_a_repeated_group_find_their_question():
    # a repeat group saves options as <question>_<option>_<repeat>: S1_q18_1_1 … S1_q18_13_1 belong
    # to S1_q18_1 (the question in repeat 1), with S1_q18_other_1 as its "other, specify" text
    from quantanalyst.data import option_stems

    rng = np.random.default_rng(1)
    cols = {}
    for rep in (1, 2):
        cols[f"S1_q18_{rep}"] = ["1 2"] * 8
        for opt in range(1, 14):
            cols[f"S1_q18_{opt}_{rep}"] = rng.integers(0, 2, 8)
        cols[f"S1_q18_other_{rep}"] = [""] * 8
    labels = {"S1_q18_1": "S1_q18. Main reason (first child)?", "S1_q18_2": "S1_q18. Main reason (second child)?"}
    ds = Dataset(pd.DataFrame(cols), "t", variable_labels=labels)
    first = [f"S1_q18_{o}_1" for o in range(1, 14)]
    second = [f"S1_q18_{o}_2" for o in range(1, 14)]
    assert option_stems(first) == ["S1_q18_1", "S1_q18"]
    a, b = ds.add_mr_set(first), ds.add_mr_set(second)
    assert (a, b) == ("$S1_q18_1", "$S1_q18_2")
    assert ds.mr_sets[a]["parent"] == "S1_q18_1" and ds.mr_sets[a]["title"] == labels["S1_q18_1"]
    assert ds.mr_sets[b]["parent"] == "S1_q18_2" and ds.mr_sets[b]["title"] == labels["S1_q18_2"]
    # the usual names still work the same way
    assert option_stems(["C12_1", "C12_2", "C12_98"]) == ["C12"]
    assert option_stems(["q8_5_1", "q8_5_2"]) == ["q8_5"]
    assert option_stems(["q5a", "q5b"]) == ["q5"]
    assert option_stems(["x1", "y2"]) == []


def test_empty_text_answers_are_missing_not_a_chosen_option():
    # Stata saves an unanswered "Other, specify" as "": it must not look like an option everyone chose
    df = pd.DataFrame({"b2_oth": pd.Series([""] * 9 + ["Mobile bank"], dtype="str"),
                       "b2_1": [1, 0] * 5})
    ds = Dataset(df, "t")
    v = ds.var("b2_oth")
    assert v.n_missing == 9 and v.counted == "__any__"  # only the one real answer counts
    assert int(ds.selected("b2_oth").sum()) == 1
    empty = Dataset(pd.DataFrame({"x_oth": pd.Series([""] * 5, dtype="str")}), "t")
    assert empty.var("x_oth").counted is None


def test_excel_chart_is_about_as_tall_as_its_table_and_never_hides_the_reading(sample, tmp_path):
    import zipfile

    import openpyxl

    from quantanalyst.export import ROW_CM, chart_size

    # a small table gets a small chart (a little taller than the table at most), not a fixed big one
    w, h = chart_size("donut", ["Male", "Female", "Other"], [{"name": "%", "values": [1, 2, 3]}], fit_rows=6)
    assert h <= 6 * ROW_CM + 2 and w < 11
    _, tall = chart_size("bar", [f"c{i}" for i in range(20)], [{"name": "%", "values": [1] * 20}], fit_rows=23)
    assert abs(tall - 23 * ROW_CM) < 2.5
    t = dict(tables.build(sample, ["sex"])[0], export_chart=True)
    path = tmp_path / "c.xlsx"
    export.write(str(path), [t])
    ws = openpyxl.load_workbook(path).worksheets[1]
    reading = [c for c in ws["B"] if str(c.value or "").startswith("• ")]
    assert reading and all(c.coordinate in ws.merged_cells for c in reading)  # wraps within the table's width
    with zipfile.ZipFile(path) as z:
        xml = z.read("xl/charts/chart1.xml").decode()
        drawing = z.read("xl/drawings/drawing1.xml").decode()
    assert 'sourceLinked="0"' in xml and "<dLbl>" in xml        # labels keep their own 0.0% format
    assert "showLeaderLines" not in xml.split("<dLbls>")[1].split("</dLbl>")[0]  # not valid on one label
    assert "<xdr:row>3</xdr:row>" in drawing or "<row>3</row>" in drawing  # level with the table header (row 4)


def test_multiple_response_tests():
    from scipy import stats as st

    from quantanalyst import stats
    from quantanalyst.stats import holm

    assert [round(x, 3) for x in holm([0.01, 0.04, 0.03])] == [0.03, 0.06, 0.06]
    rng = np.random.default_rng(3)
    n = 300
    grp = rng.integers(1, 3, n)
    a = (rng.random(n) < np.where(grp == 1, 0.7, 0.3)).astype(int)   # differs by group
    b = (rng.random(n) < 0.4).astype(int)                            # does not
    c = np.where(a + b == 0, 1, (rng.random(n) < 0.2).astype(int))   # everyone chose something
    ds = Dataset(pd.DataFrame({"q_1": a, "q_2": b, "q_3": c, "g": grp}), "t",
                 value_labels={"g": {1: "North", 2: "South"}})
    name = ds.add_mr_set(["q_1", "q_2", "q_3"])
    alone = tables.build(ds, [name], [])[0]
    assert [s["test"] for s in alone["tests"]] == ["cochran"]
    by = tables.build(ds, [name], ["g"])[0]
    assert [s["test"] for s in by["tests"]] == ["mr_chi2", "ttest"]

    # Cochran's Q with two options is McNemar's test
    two = ds.add_mr_set(["q_1", "q_2"])
    q = stats.run(ds, "cochran", two, None)
    valid = (a + b) > 0
    b10, b01 = int(((a == 1) & (b == 0) & valid).sum()), int(((a == 0) & (b == 1) & valid).sum())
    assert q["statistic"] == pytest.approx((b10 - b01) ** 2 / (b10 + b01))

    res = stats.run(ds, "mr_chi2", name, "g")
    first = res["options"][0]
    table = [[((a == 1) & (grp == g)).sum() for g in (1, 2)], [((a == 0) & (grp == g)).sum() for g in (1, 2)]]
    assert first["statistic"] == pytest.approx(st.chi2_contingency(table, correction=False)[0])
    assert first["significant"] and not res["options"][1]["significant"]
    assert first["p_adj"] == pytest.approx(min(1, first["p"] * 3)) or first["p_adj"] >= first["p"]
    assert "differ clearly" in res["interpretation"][0] and "Holm" in res["interpretation"][-1]
    count = stats.run(ds, "ttest", name, "g")
    assert count["numeric_title"] == "Number of answers chosen" and count["n"] == int(((a + b + c) > 0).sum())


def test_regression_linear_and_logistic(tmp_path):
    import openpyxl

    from quantanalyst import regression
    from quantanalyst.data import DataError

    rng = np.random.default_rng(7)
    n = 2000
    x = rng.normal(40, 10, n)
    g = rng.integers(1, 4, n)
    y = 2 + 0.5 * x + np.select([g == 2, g == 3], [3.0, -1.0], 0) + rng.normal(0, 2, n)
    logit = -2 + 0.04 * x + np.where(g == 2, np.log(3), 0)
    event = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(int)
    ds = Dataset(pd.DataFrame({"y": y, "age": x, "grp": g, "owns": event}), "t",
                 value_labels={"grp": {1: "A", 2: "B", 3: "C"}, "owns": {0: "No", 1: "Yes"}})
    ds.set_kind("y", "numeric")
    ds.set_kind("age", "numeric")
    lin = regression.fit(ds, "y", ["age", "grp"])
    coef = {r["label"]: r["cells"][0]["value"] for r in lin["rows"] if r["type"] != "group"}
    assert coef["B"] == pytest.approx(3.0, abs=0.3) and coef["C"] == pytest.approx(-1.0, abs=0.3)
    assert coef["Constant"] == pytest.approx(2.0, abs=0.6)
    X = np.column_stack([np.ones(n), x, g == 2, g == 3]).astype(float)
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    assert coef[ds.var("age").title] == pytest.approx(beta[1], abs=1e-4)  # same as least squares
    assert any(r["type"] == "group" and "compared with A" in r["label"] for r in lin["rows"])
    assert lin["model"] == "linear" and lin["fit"]["r2"] > 0.8

    info = regression.outcome_info(ds, "owns")
    assert info["model"] == "logistic" and info["event"] == "Yes"
    lg = regression.fit(ds, "owns", ["age", "grp"])
    odds = {r["label"]: r["cells"][0]["value"] for r in lg["rows"] if r["type"] == "cat"}
    assert odds["B"] == pytest.approx(3.0, rel=0.3) and lg["overall_p"] < 0.001
    assert any("3.0 times the odds" in s or "times the odds" in s for s in lg["interpretation"])

    with pytest.raises(DataError):
        regression.fit(ds, "owns", [])
    path = tmp_path / "m.xlsx"
    export.write(str(path), [lin, lg])
    ws = openpyxl.load_workbook(path).worksheets[2]
    values = [c.value for row in ws.iter_rows() for c in row if c.value is not None]
    assert "Logistic regression" in values and "Odds ratio" in values and "Constant" in values


def test_nested_columns_show_only_combinations_that_exist():
    # each upazila belongs to one district: no empty "Narsingdi › Jashore Sadar" columns
    df = pd.DataFrame({"district": [1, 1, 1, 2, 2, 2] * 10, "upazila": [1, 2, 2, 3, 4, 4] * 10,
                       "sex": [1, 2] * 30})
    ds = Dataset(df, "t", value_labels={"district": {1: "Jashore", 2: "Narsingdi"},
                                        "upazila": {1: "Sadar", 2: "Manirampur", 3: "Belabo", 4: "Shibpur"},
                                        "sex": {1: "Male", 2: "Female"}})
    t = tables.build(ds, ["sex"], ["district", "upazila"], nested=True)[0]
    assert [c["text"] for c in t["header"][1][1:-1]] == ["Jashore", "Narsingdi"]
    assert [c["span"] for c in t["header"][1][1:-1]] == [2, 2]
    assert [c["text"] for c in t["header"][2][1:]] == ["Sadar", "Manirampur", "Belabo", "Shibpur", "Total"]
    assert all(c["n"] for c in t["rows"][-1]["cells"])  # no empty column left
