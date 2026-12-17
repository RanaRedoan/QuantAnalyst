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
