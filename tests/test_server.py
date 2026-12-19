import io

import pandas as pd

from quantanalyst.server import create_app


def client():
    return create_app().test_client()


def test_full_flow():
    c = client()
    assert c.get("/api/ping").json["app"] == "QuantAnalyst"
    assert b"QuantAnalyst" in c.get("/").data
    assert c.get("/web/app.js").status_code == 200
    assert c.post("/api/tables", json={"rows": ["x"]}).status_code == 400  # nothing open yet
    ds = c.post("/api/sample").json["dataset"]
    assert ds["n_rows"] == 600
    rows = c.get("/api/rows?start=0&count=5").json["rows"]
    assert len(rows) == 5 and rows[0][1] in ("Dhaka", "Chattogram", "Khulna", "Rajshahi")
    assert c.get("/api/variable/district").json["top"]
    t = c.post("/api/tables", json={"rows": ["district"], "cols": ["sex"]}).json["tables"][0]
    r = c.post("/api/test", json={"test": "chi2", "row": "district", "col": "sex"}).json["result"]
    t["test_results"] = [r]
    x = c.post("/api/export", json={"tables": [t]})
    assert x.status_code == 200 and x.data[:2] == b"PK"
    assert c.post("/api/weight", json={"name": "weight"}).json["dataset"]["weight"] == "weight"
    assert c.post("/api/weight", json={"name": "district_bad"}).status_code == 400


def test_upload_excel_with_two_sheets():
    c = client()
    buf = io.BytesIO()
    with pd.ExcelWriter(buf) as w:
        pd.DataFrame({"a": [1, 2]}).to_excel(w, sheet_name="One", index=False)
        pd.DataFrame({"b": [1, 2, 3]}).to_excel(w, sheet_name="Two", index=False)
    buf.seek(0)
    res = c.post("/api/upload", data={"file": (buf, "book.xlsx")}, content_type="multipart/form-data").json
    assert res["choose_sheet"] == ["One", "Two"]
    ds = c.post("/api/open", json={"token": res["token"], "sheet": "Two"}).json["dataset"]
    assert ds["n_rows"] == 3


def test_upload_rejects_unknown_type():
    r = client().post("/api/upload", data={"file": (io.BytesIO(b"x"), "a.pdf")},
                      content_type="multipart/form-data")
    assert r.status_code == 400 and "not supported" in r.json["error"]


def test_update_check(monkeypatch):
    from quantanalyst import updater

    release = {"tag_name": "v99.0.0", "html_url": "https://github.com/RanaRedoan/QuantAnalyst/releases/tag/v99.0.0",
               "body": "## QuantAnalyst 99.0.0\n\n- **Faster** tables\n- [Docs](x) updated\n",
               "assets": [{"name": "QuantAnalyst-Setup-99.0.0.exe", "size": 10, "digest": "sha256:ab",
                           "browser_download_url": "https://github.com/RanaRedoan/QuantAnalyst/releases/download/v99.0.0/x.exe"}]}
    monkeypatch.setattr(updater, "_fetch_latest", lambda: release)
    updater.forget()
    r = client().get("/api/update/check").json
    assert r["update"] and r["version"] == "99.0.0" and r["notes"] == ["Faster tables", "Docs updated"]
    assert "sha256" not in r and r["can_install"] is False  # only the installed Windows app updates itself
    monkeypatch.setattr(updater, "_fetch_latest", lambda: {**release, "tag_name": "v0.0.1"})
    assert client().get("/api/update/check?force=1").json["update"] is False
    updater.forget()


def test_project_save_and_reopen(tmp_path):
    data = tmp_path / "survey.csv"
    pd.DataFrame({"q_1": [1, 0, 1, 1], "q_2": [0, 1, 1, 0], "apps": ["1 2", "2", "1", "3 1"],
                  "w": [1, 2, 1, 1], "age": [20, 30, 40, 50]}).to_csv(data, index=False)
    c = client()
    ds = c.post("/api/open", json={"path": str(data)}).json["dataset"]
    assert ds["mr_sets"] == []  # nothing is grouped until the user asks
    c.post("/api/mrset", json={"members": ["q_1", "q_2"], "title": "Q"})
    split = c.post("/api/mrset", json={"source": "apps"}).json
    assert split["name"] == "$apps"
    c.post("/api/weight", json={"name": "w"})
    c.post("/api/variable/age/kind", json={"kind": "categorical"})
    qap = tmp_path / "work.qap"
    ui = {"rows": ["$apps"], "cols": [], "export": {"0": {"reading": False}}}
    assert c.post("/api/project/save", json={"path": str(qap), "ui": ui}).json["saved"]

    c2 = client()
    back = c2.post("/api/project/read", json={"path": str(qap)}).json
    assert back["project"]["ui"] == ui and back["warnings"] == []
    info = back["dataset"]
    assert info["weight"] == "w" and len(info["mr_sets"]) == 2
    assert next(v for v in info["variables"] if v["name"] == "age")["kind"] == "categorical"
    t = c2.post("/api/tables", json={"rows": ["$apps"]}).json["tables"][0]
    assert t["kind"] == "mr" and t["chart"]

    # data moved away: the window asks for it, then applies the project to what the user opens
    moved = tmp_path / "moved.csv"
    data.rename(moved)
    lost = client().post("/api/project/read", json={"path": str(qap)}).json
    assert lost["missing_data"] == "survey.csv"
    c3 = client()
    c3.post("/api/open", json={"path": str(moved)})
    assert c3.post("/api/project/apply", json={"project": lost["project"]}).json["dataset"]["weight"] == "w"


def _survey_frame():
    n = 40
    return pd.DataFrame({
        "id": [str(1000 + i) for i in range(n)],                      # codes stored as text
        "phone": [f"017{i:08d}" for i in range(n)],
        "c12": ["1 3" if i % 7 == 0 else str(i % 4 + 1) for i in range(n)],  # mostly single codes
        "sex": [i % 2 + 1 for i in range(n)],
        "hh_size": [i % 9 + 1 for i in range(n)],
        "income": [1000.5 * (i % 13) for i in range(n)],
        "flag": [float(i % 2) for i in range(n)],
    })


def _check_every_variable(c, ds):
    tables = []
    for v in ds["variables"]:
        assert c.get(f"/api/variable/{v['name']}").status_code == 200, v["name"]
        r = c.post("/api/tables", json={"rows": [v["name"]]})
        assert r.status_code == 200, (v["name"], r.json)
        tables += r.json["tables"]
    r = c.post("/api/tables", json={"rows": ["c12", "hh_size"], "cols": ["sex"]})
    assert r.status_code == 200, r.json
    tables += r.json["tables"]
    x = c.post("/api/export", json={"tables": tables})
    assert x.status_code == 200 and x.data[:2] == b"PK", x.data[:200]


def test_stata_and_spss_files_open_and_export(tmp_path):
    import pyreadstat

    df = _survey_frame()
    labels = {"id": "Respondent ID", "phone": "Mobile number", "c12": "Where do you get news?",
              "sex": "Sex", "hh_size": "Household members", "income": "Monthly income", "flag": "Has a phone"}
    vlabels = {"sex": {1: "Male", 2: "Female"}, "flag": {0: "No", 1: "Yes"}}
    for ext, write in (("dta", pyreadstat.write_dta), ("sav", pyreadstat.write_sav)):
        path = tmp_path / f"survey.{ext}"
        write(df, str(path), column_labels=[labels[c] for c in df.columns], variable_value_labels=vlabels)
        c = client()
        with open(path, "rb") as f:
            r = c.post("/api/upload", data={"file": (f, path.name)}, content_type="multipart/form-data")
        assert r.status_code == 200, r.json
        ds = r.json["dataset"]
        assert [v["label"] for v in ds["variables"]][:2] == ["Respondent ID", "Mobile number"]
        _check_every_variable(c, ds)


def test_text_codes_in_excel_open():
    c = client()
    buf = io.BytesIO()
    _survey_frame().to_excel(buf, index=False)
    buf.seek(0)
    r = c.post("/api/upload", data={"file": (buf, "survey.xlsx")}, content_type="multipart/form-data")
    assert r.status_code == 200, r.json
    _check_every_variable(c, r.json["dataset"])


def test_regression_endpoints():
    c = client()
    c.post("/api/sample")
    info = c.post("/api/regression/outcome", json={"name": "owns_phone"}).json
    assert info["model"] == "logistic" and len(info["answers"]) == 2
    res = c.post("/api/regression", json={"outcome": "income", "predictors": ["age", "sex", "district"]}).json["result"]
    assert res["kind"] == "regression" and res["model"] == "linear" and res["interpretation"]
    bad = c.post("/api/regression", json={"outcome": "income", "predictors": []})
    assert bad.status_code == 400 and "explain" in bad.json["error"]
    r = c.post("/api/export", json={"tables": [res]})
    assert r.status_code == 200 and r.data[:2] == b"PK"


def test_update_check_retries_and_falls_back(monkeypatch):
    from quantanalyst import updater

    def down():
        raise OSError("rate limited")

    monkeypatch.setattr(updater, "_fetch_latest", down)
    monkeypatch.setattr(updater, "_fetch_tag_from_page", lambda: "v99.0.0")
    updater.forget()
    r = updater.check()
    assert r["update"] and r["version"] == "99.0.0" and not r["can_install"]
    # a failed check is tried again soon, not kept until the app restarts
    monkeypatch.setattr(updater, "_fetch_tag_from_page", lambda: (_ for _ in ()).throw(OSError("offline")))
    monkeypatch.setattr(updater, "RECHECK_FAILED", 0)
    assert updater.check()["update"]  # what was known stays shown
    updater.forget()
    assert not updater.check()["update"]
    updater.forget()
