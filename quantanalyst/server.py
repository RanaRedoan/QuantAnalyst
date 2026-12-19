"""The local web server behind the app window. It listens on 127.0.0.1 only.

The window (web/index.html) talks to it with small JSON requests. One dataset is open at a time.
"""
from __future__ import annotations

import io
import logging
import tempfile
import threading
import uuid
from pathlib import Path

from flask import Flask, jsonify, request, send_file, send_from_directory
from flask.json.provider import DefaultJSONProvider

from . import APP_NAME, __version__, edit, export, expr, journal, project, regression, save, stats, tables
from .data import EXTENSIONS, FORMATS, KIND_NAMES, DataError, Dataset, excel_sheets, load
from .sample import sample_dataset

log = logging.getLogger(__name__)
WEB = Path(__file__).resolve().parent / "web"


class State:
    def __init__(self):
        self.lock = threading.RLock()
        self.ds: Dataset | None = None
        self.pending: dict[str, tuple[str, str]] = {}  # token -> (path, display name)
        self.upload_dir = Path(tempfile.mkdtemp(prefix="quantanalyst-"))
        self.startup_project: str | None = None
        # unsaved changes are copied here after every change (the desktop app sets the folder)
        self.journal = journal.Journal(None)


class JSONProvider(DefaultJSONProvider):
    """Also writes numpy and pandas values (numpy.bool_, numpy.int64, Timestamp, NaN …)."""

    @staticmethod
    def default(o):
        import math

        import numpy as np
        import pandas as pd

        if isinstance(o, np.bool_):
            return bool(o)
        if isinstance(o, np.integer):
            return int(o)
        if isinstance(o, np.floating):
            f = float(o)
            return None if math.isnan(f) or math.isinf(f) else f
        if isinstance(o, np.ndarray):
            return o.tolist()
        if isinstance(o, (pd.Timestamp, pd.Timedelta)):
            return None if pd.isna(o) else str(o)
        if o is pd.NaT or o is pd.NA:
            return None
        if isinstance(o, (set, frozenset)):
            return sorted(o, key=str)
        return DefaultJSONProvider.default(o)


def create_app(state: State | None = None) -> Flask:
    app = Flask(__name__, static_folder=None)
    app.json = JSONProvider(app)
    app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 ** 3
    st = state or State()
    app.config["QA_STATE"] = st

    def opened_info(d: Dataset, **extra):
        """The dataset for the window, plus any unsaved changes from an earlier session."""
        rec = st.journal.pending(d)
        if rec:
            extra["recovery"] = {k: rec[k] for k in ("n", "written", "cmds")}
        return jsonify(dataset=d.info(), **extra)

    def ds() -> Dataset:
        if st.ds is None:
            raise DataError("Open a data file first.")
        return st.ds

    @app.errorhandler(DataError)
    def data_error(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(Exception)
    def any_error(e):
        from werkzeug.exceptions import HTTPException

        if isinstance(e, HTTPException):
            return jsonify(error=e.description), e.code
        log.exception("Unexpected error")
        return jsonify(error=f"Something went wrong: {type(e).__name__}: {e}"), 500

    # ---- page ----------------------------------------------------------------------------
    @app.get("/")
    def index():
        return send_from_directory(WEB, "index.html", max_age=0)

    @app.get("/web/<path:name>")
    def web(name):
        return send_from_directory(WEB, name, max_age=0)

    @app.get("/api/ping")
    def ping():
        return jsonify(app=APP_NAME, version=__version__)

    @app.get("/api/state")
    def state_info():
        with st.lock:
            startup, st.startup_project = st.startup_project, None  # opened by double-click
            return jsonify(version=__version__, formats=FORMATS, extensions=EXTENSIONS,
                           kinds=KIND_NAMES, dataset=st.ds.info() if st.ds else None,
                           startup_project=startup)

    # ---- projects (.qap): the data file's path plus everything set up on it ---------------
    @app.post("/api/project/save")
    def project_save():
        body = request.get_json(force=True) or {}
        content = project.dumps(ds(), body.get("ui") or {})
        path = body.get("path")
        if path:
            try:
                Path(path).write_text(content, encoding="utf-8")
            except PermissionError:
                raise DataError("The project could not be saved there. Choose another folder.") from None
            edit.mark_saved(ds())
            st.journal.update(ds())
            return jsonify(saved=path, dataset=ds().info())
        edit.mark_saved(ds())
        st.journal.update(ds())
        return send_file(io.BytesIO(content.encode("utf-8")), as_attachment=True,
                         download_name=body.get("filename") or "QuantAnalyst project.qap",
                         mimetype="application/json")

    @app.post("/api/project/read")
    def project_read():
        """Read a project file. Opens its data too when the data file is where it was saved."""
        f = request.files.get("file")
        if f:
            text = f.read().decode("utf-8", errors="replace")
            where = ""
        else:
            where = (request.get_json(force=True) or {}).get("path") or ""
            try:
                text = Path(where).read_text(encoding="utf-8")
            except OSError:
                raise DataError("The project file could not be opened.") from None
        proj = project.loads(text)
        if proj["data"].get("sample"):
            new = sample_dataset()
            warnings = project.apply(new, proj)
            with st.lock:
                st.ds = new
            return opened_info(new, project=proj, warnings=warnings)
        data = project.find_data(proj, where)
        if not data:
            return jsonify(project=proj, missing_data=proj["data"].get("name") or "the data file")
        new = load(data, sheet=proj["data"].get("sheet"), display_name=Path(data).name)
        warnings = project.apply(new, proj)
        with st.lock:
            st.ds = new
        return opened_info(new, project=proj, warnings=warnings)

    @app.post("/api/project/apply")
    def project_apply():
        """Apply a project's settings to the data the user just opened by hand."""
        proj = (request.get_json(force=True) or {}).get("project") or {}
        d = ds()
        warnings = project.apply(d, proj)
        return opened_info(d, warnings=warnings)

    # ---- opening data --------------------------------------------------------------------
    def _open(path: str, name: str, sheet: str | None = None):
        if sheet is None:
            sheets = excel_sheets(path)
            if len(sheets) > 1:
                token = uuid.uuid4().hex
                st.pending[token] = (path, name)
                return jsonify(choose_sheet=sheets, token=token, name=name)
        new = load(path, sheet=sheet, display_name=name)
        if new.n_cols == 0:
            raise DataError("This file has no columns of data.")
        with st.lock:
            st.ds = new
        return opened_info(new)

    @app.post("/api/upload")
    def upload():
        f = request.files.get("file")
        if not f or not f.filename:
            raise DataError("No file was received.")
        name = Path(f.filename).name
        if Path(name).suffix.lower() not in EXTENSIONS:
            raise DataError(f"“{Path(name).suffix or name}” files are not supported. "
                            f"Open one of: {', '.join(EXTENSIONS)}.")
        dest = st.upload_dir / f"{uuid.uuid4().hex}{Path(name).suffix.lower()}"
        f.save(dest)
        return _open(str(dest), name)

    @app.post("/api/open")
    def open_path():
        body = request.get_json(force=True) or {}
        if body.get("token"):
            path, name = st.pending.pop(body["token"], (None, None))
            if not path:
                raise DataError("Please open the file again.")
            return _open(path, name, sheet=body.get("sheet"))
        path = body.get("path") or ""
        if not path:
            raise DataError("No file was chosen.")
        return _open(path, Path(path).name, sheet=body.get("sheet"))

    @app.post("/api/sample")
    def sample():
        with st.lock:
            st.ds = sample_dataset()
            return opened_info(st.ds)

    @app.post("/api/close")
    def close():
        with st.lock:
            st.ds = None
        return jsonify(ok=True)

    # ---- browsing ------------------------------------------------------------------------
    @app.get("/api/rows")
    def rows():
        d = ds()
        start = max(0, int(request.args.get("start", 0)))
        count = min(1000, max(1, int(request.args.get("count", 200))))
        labels = request.args.get("labels", "1") != "0"
        return jsonify(start=start, rows=d.rows(start, count, labels), total=d.n_rows)

    @app.get("/api/variable/<path:name>")
    def variable(name):
        d = ds()
        v = d.var(name)
        info = d._var_info(v)
        if info["numeric_storage"]:
            x = d.numbers(name).dropna()
            if len(x):
                info["range"] = [float(x.min()), float(x.max())]
                info["whole"] = bool((x % 1 == 0).all())
        info["value_labels"] = [{"code": k if not isinstance(k, float) else str(k), "label": t}
                                for k, t in v.value_labels.items()]
        if v.kind == "numeric":
            t = tables.summary(d, name, [], False)
            info["summary"] = {r["stat"]: r["cells"][0]["value"] for r in t["rows"]}
        elif v.n_unique <= 200:
            t = tables.crosstab(d, name, [], False, False)
            info["top"] = [{"label": r["label"], "n": r["cells"][0]["n"], "pct": r["cells"][0]["c"]}
                           for r in t["rows"] if r["type"] == "cat"][:12]
        return jsonify(info)

    @app.get("/api/overview")
    def overview():
        return jsonify(ds().overview())

    @app.get("/api/codebook/<path:name>")
    def codebook(name):
        return jsonify(ds().codebook(name))

    @app.post("/api/variable/<path:name>/kind")
    def set_kind(name):
        d = ds()
        d.set_kind(name, (request.get_json(force=True) or {}).get("kind", ""))
        return jsonify(dataset=d.info())

    @app.post("/api/variable/<path:name>/view")
    def set_view(name):
        d = ds()
        body = request.get_json(force=True) or {}
        if body.get("groups") is not None:
            d.set_groups(name, body["groups"])
        else:
            d.set_view(name, body.get("mode", ""))
        return jsonify(dataset=d.info())

    @app.post("/api/mrset")
    def add_mrset():
        d = ds()
        body = request.get_json(force=True) or {}
        if body.get("source"):  # one variable holding answer codes such as "1 3 5"
            name = d.add_split_set(body["source"])
            if (body.get("title") or "").strip():
                d.mr_sets[name]["title"] = body["title"].strip()
        else:
            name = d.add_mr_set(body.get("members") or [], title=(body.get("title") or "").strip(),
                                parent=(body.get("parent") or "").strip())
        return jsonify(dataset=d.info(), name=name)

    @app.post("/api/mrset/<path:name>/delete")
    def delete_mrset(name):
        d = ds()
        d.remove_mr_set(name)
        return jsonify(dataset=d.info())

    # ---- changing the data -----------------------------------------------------------------
    @app.post("/api/edit")
    def make_edit():
        d = ds()
        with st.lock:
            result = edit.apply(d, request.get_json(force=True) or {})
            st.journal.update(d)
        return jsonify(dataset=d.info(), **result)

    @app.post("/api/undo")
    def undo():
        d = ds()
        with st.lock:
            result = edit.undo(d)
            st.journal.update(d)
        return jsonify(dataset=d.info(), **result)

    @app.post("/api/redo")
    def redo():
        d = ds()
        with st.lock:
            result = edit.redo(d)
            st.journal.update(d)
        return jsonify(dataset=d.info(), **result)

    def default_log_path() -> str:
        """Next to the data file: "<data> changes.log" (only for files opened from a folder)."""
        d = st.ds
        if not d or not d.path or Path(d.path).parent == st.upload_dir:
            return ""
        base = Path(d.name.split(" · ")[0]).stem
        return str(Path(d.path).with_name(f"{base} changes.log"))

    @app.post("/api/recovery")
    def recovery():
        """restore: make the changes from the earlier session again · discard: forget them."""
        d = ds()
        action = (request.get_json(force=True) or {}).get("action")
        with st.lock:
            if action == "restore":
                warnings = st.journal.restore(d)
                return jsonify(dataset=d.info(), warnings=warnings)
            st.journal.discard(d)
        return jsonify(dataset=d.info())

    @app.post("/api/discard")
    def discard_changes():
        """The user chose not to keep the unsaved changes (closing the data or the window)."""
        if st.ds:
            st.journal.discard(st.ds)
        return jsonify(ok=True)

    @app.get("/api/unsaved")
    def unsaved():
        """Asked by the window frame before it closes."""
        return jsonify(unsaved=bool(st.ds) and edit.unsaved(st.ds), log_path=default_log_path(),
                       n=len(edit.log_entries(st.ds)) if st.ds else 0)

    @app.get("/api/log")
    def log_list():
        return jsonify(entries=edit.log_entries(ds()), text=edit.log_text(ds(), __version__),
                       log_path=default_log_path())

    @app.post("/api/log/save")
    def log_save():
        body = request.get_json(force=True) or {}
        text = edit.log_text(ds(), __version__)
        path = body.get("path")
        if path:
            try:
                Path(path).write_text(text, encoding="utf-8")
            except OSError:
                raise DataError("The log could not be saved there. Choose another folder.") from None
            return jsonify(saved=path)
        return send_file(io.BytesIO(text.encode("utf-8")), as_attachment=True,
                         download_name=body.get("filename") or "changes.log", mimetype="text/plain")

    @app.get("/api/formula/help")
    def formula_help():
        return jsonify(functions=expr.functions_help())

    @app.post("/api/compute/preview")
    def compute_preview():
        """What a formula or an if/else list would give, without changing the data."""
        d = ds()
        op = request.get_json(force=True) or {}
        try:
            p = edit.plan_compute(d, op)
        except DataError as e:
            return jsonify(error=str(e))
        labels = p["labels"] or (d.variables[p["name"]].value_labels if p["exists"] else {})
        where = None
        if (op.get("if") or "").strip() and op.get("cases") is None:
            where = expr.condition(d, op["if"]).to_numpy()
        return jsonify(summary=edit.describe(d, p["values"], labels), matched=p["matched"], changed=p["changed"],
                       exists=p["exists"], sample=edit.preview_rows(d, p["values"], p["used"], where=where))

    @app.post("/api/recode/preview")
    def recode_preview():
        d = ds()
        op = request.get_json(force=True) or {}
        try:
            p = edit.plan_recode(d, op)
        except DataError as e:
            return jsonify(error=str(e))
        return jsonify(summary=edit.describe(d, p["values"], p["labels"]), counts=p["counts"], rest=p["rest"])

    @app.post("/api/condition/count")
    def condition_count():
        d = ds()
        text = ((request.get_json(force=True) or {}).get("if") or "").strip()
        if not text:
            return jsonify(error="Write a condition, such as age < 18.")
        try:
            n = int(expr.condition(d, text).sum())
        except DataError as e:
            return jsonify(error=str(e))
        return jsonify(n=n, total=d.n_rows)

    @app.get("/api/data/formats")
    def data_formats():
        d = ds()
        return jsonify(formats=save.FORMATS, original=save.original_format(d), path=d.path)

    @app.post("/api/data/save")
    def data_save():
        d = ds()
        body = request.get_json(force=True) or {}
        fmt = body.get("format") or None
        labels_as_text = bool(body.get("labels_as_text"))
        path = body.get("path")
        if path:
            fmt = fmt or save.format_for(path)
            same = False
            try:
                same = bool(d.path) and Path(path).exists() and Path(path).resolve() == Path(d.path).resolve()
            except OSError:
                pass
            if same and not body.get("overwrite"):
                return jsonify(confirm_overwrite=True, path=path)
            with st.lock:
                notes = save.write(d, path, fmt, labels_as_text)
                edit.mark_saved(d)
                st.journal.update(d)
            log_path = None
            if body.get("with_log"):
                log_path = str(Path(path).with_suffix(".log"))
                Path(log_path).write_text(edit.log_text(d, __version__), encoding="utf-8")
            return jsonify(saved=path, notes=notes, log=log_path, dataset=d.info())
        fmt = fmt or "xlsx"
        tmp = st.upload_dir / f"save-{uuid.uuid4().hex}{save.FORMATS[fmt]['ext']}"
        with st.lock:
            notes = save.write(d, str(tmp), fmt, labels_as_text)
        data = tmp.read_bytes()
        tmp.unlink(missing_ok=True)
        name = body.get("filename") or f"data{save.FORMATS[fmt]['ext']}"
        resp = send_file(io.BytesIO(data), as_attachment=True, download_name=name,
                         mimetype="application/octet-stream")
        resp.headers["X-Notes"] = " | ".join(notes).encode("ascii", "replace").decode()
        return resp

    # ---- updates -------------------------------------------------------------------------
    @app.get("/api/update/check")
    def update_check():
        from . import updater

        if request.args.get("force"):
            updater.forget()
        return jsonify(updater.check())

    @app.post("/api/update/later")
    def update_later():
        from . import updater

        updater.snooze((request.get_json(force=True) or {}).get("version", ""))
        return jsonify(ok=True)

    @app.post("/api/update/start")
    def update_start():
        from . import updater

        return jsonify(updater.start_download())

    @app.get("/api/update/status")
    def update_status():
        from . import updater

        return jsonify(updater.status())

    @app.post("/api/update/install")
    def update_install():
        from . import updater

        return jsonify(updater.install())

    @app.post("/api/weight")
    def weight():
        d = ds()
        d.set_weight((request.get_json(force=True) or {}).get("name"))
        return jsonify(dataset=d.info())

    # ---- analysis ------------------------------------------------------------------------
    @app.post("/api/tables")
    def make_tables():
        body = request.get_json(force=True) or {}
        result = tables.build(ds(), body.get("rows") or [], body.get("cols") or [],
                              nested=bool(body.get("nested")), show_missing=bool(body.get("show_missing")))
        return jsonify(tables=result)

    @app.post("/api/test")
    def run_test():
        body = request.get_json(force=True) or {}
        return jsonify(result=stats.run(ds(), body.get("test", ""), body.get("row", ""), body.get("col")))

    @app.post("/api/regression/outcome")
    def regression_outcome():
        body = request.get_json(force=True) or {}
        return jsonify(regression.outcome_info(ds(), body.get("name", "")))

    @app.post("/api/regression")
    def run_regression():
        body = request.get_json(force=True) or {}
        return jsonify(result=regression.fit(ds(), body.get("outcome", ""), body.get("predictors") or [],
                                             event=body.get("event"), references=body.get("references") or {}))

    @app.post("/api/export")
    def do_export():
        body = request.get_json(force=True) or {}
        items = body.get("tables") or []
        if not items:
            raise DataError("There are no tables to export.")
        opts = dict(display=body.get("display", "both"), pct=body.get("pct", "c"),
                    layout=body.get("layout", "sheets"),
                    dataset_name=st.ds.name if st.ds else "", decimals=int(body.get("decimals", 1)))
        path = body.get("path")
        if path:
            try:
                export.write(path, items, **opts)
            except PermissionError:
                raise DataError("The file could not be saved. If it is open in Excel, close it "
                                "and try again.") from None
            return jsonify(saved=path)
        buf = io.BytesIO()
        export.write(buf, items, **opts)
        buf.seek(0)
        return send_file(buf, as_attachment=True, download_name=body.get("filename") or "QuantAnalyst tables.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    return app
