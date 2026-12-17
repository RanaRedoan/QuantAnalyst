"""QuantAnalyst desktop app: starts the analysis engine on this computer and shows it in its own window.

Built into QuantAnalyst.exe by PyInstaller (see packaging/). For developers:
    python desktop_app.py             open the app window
    python desktop_app.py --browser   open it in your web browser instead of a window
    python desktop_app.py --selftest  start everything without a window, check it works, exit
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "QuantAnalyst"


def root() -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def data_dir() -> Path:
    custom = os.environ.get("QUANTANALYST_DATA_DIR")
    if custom:
        return Path(custom)
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / APP_NAME
    return Path.home() / ".quantanalyst"


def setup_logging() -> Path:
    logs = data_dir() / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_file = logs / "app.log"
    if sys.stdout is None or sys.stderr is None or getattr(sys, "frozen", False):
        stream = open(log_file, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 — lives as long as the app
        sys.stdout = sys.stderr = stream
    handler = RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)
    return log_file


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port: int, startup_project: str | None = None):
    from waitress import serve

    sys.path.insert(0, str(root()))
    from quantanalyst.server import create_app

    app = create_app()
    if startup_project:
        app.config["QA_STATE"].startup_project = startup_project
    t = threading.Thread(target=serve, name="web-server", daemon=True,
                         kwargs=dict(app=app, host="127.0.0.1", port=port, threads=6,
                                     max_request_body_size=4 * 1024 ** 3, channel_timeout=600,
                                     ident=APP_NAME))
    t.start()
    return t


def wait_until_ready(url: str, timeout: float = 30) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:  # noqa: S310 — our own local server
                if r.status == 200:
                    return True
        except OSError:
            time.sleep(0.2)
    return False


class JsApi:
    """Called from the page as window.pywebview.api.<name>(…)."""

    def open_file(self, kind="data"):
        """Windows "Open" box for a data or project file. Returns the chosen path, or "" if cancelled."""
        import webview

        from quantanalyst.data import EXTENSIONS

        pattern = ";".join(f"*{e}" for e in EXTENSIONS)
        types = {
            "data": (f"Data files ({pattern})", "QuantAnalyst project (*.qap)", "All files (*.*)"),
            "project": ("QuantAnalyst project (*.qap)", "All files (*.*)"),
        }.get(kind) or ("All files (*.*)",)
        dialog = getattr(getattr(webview, "FileDialog", None), "OPEN", None) or webview.OPEN_DIALOG
        result = webview.windows[0].create_file_dialog(
            dialog, directory=str(Path.home() / "Documents"), allow_multiple=False,
            file_types=types)
        if not result:
            return ""
        return result if isinstance(result, str) else result[0]

    def save_path(self, suggested_name, kind="xlsx"):
        """Windows "Save As" box for an Excel workbook or a project. Returns the path, or ""."""
        import webview

        ext, label = (".qap", "QuantAnalyst project (*.qap)") if kind == "qap" else \
            (".xlsx", "Excel workbook (*.xlsx)")
        dialog = getattr(getattr(webview, "FileDialog", None), "SAVE", None) or webview.SAVE_DIALOG
        result = webview.windows[0].create_file_dialog(
            dialog, directory=str(Path.home() / "Documents"),
            save_filename=suggested_name or f"QuantAnalyst{ext}", file_types=(label,))
        if not result:
            return ""
        path = result if isinstance(result, str) else result[0]
        if not path.lower().endswith(ext):
            path += ext
        return path

    def set_title(self, text):
        """Show the open file in the window's title bar."""
        import webview

        if webview.windows:
            w = webview.windows[0]
            if isinstance(getattr(type(w), "title", None), property):
                w.title = text or APP_NAME
            else:
                w.set_title(text or APP_NAME)

    def open_url(self, url):
        """Open a GitHub page in the web browser, or the developer's email address in the mail app."""
        if url.startswith("https://github.com/") or url == "mailto:redoanhossain630@gmail.com":
            import webbrowser

            webbrowser.open(url)

    def open_folder(self, path):
        """Show a saved file in Explorer."""
        if os.name == "nt" and path:
            import subprocess

            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])  # noqa: S603,S607


def selftest() -> int:
    """Used by the release build: everything except the window must work."""
    import json
    import tempfile

    setup_logging()
    port = free_port()
    start_server(port)
    base = f"http://127.0.0.1:{port}"
    assert wait_until_ready(base + "/api/ping"), "server did not start"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req) as r:  # noqa: S310
            return r.read()

    with urllib.request.urlopen(base + "/") as r:  # noqa: S310
        assert b"QuantAnalyst" in r.read()
    info = json.loads(post("/api/sample", {}))["dataset"]
    assert info["n_rows"] > 0
    t = json.loads(post("/api/tables", {"rows": ["satisfaction"], "cols": ["area"]}))["tables"][0]
    assert t["kind"] == "crosstab" and t["tests"]
    res = json.loads(post("/api/test", {"test": "chi2", "row": "satisfaction", "col": "area"}))["result"]
    assert 0 <= res["p"] <= 1
    t["test_results"] = [res]
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "check.xlsx"
        post("/api/export", {"tables": [t], "path": str(out)})
        assert out.stat().st_size > 1000
        qap = Path(tmp) / "check.qap"
        post("/api/project/save", {"path": str(qap), "ui": {"rows": ["satisfaction"]}})
        back = json.loads(post("/api/project/read", {"path": str(qap)}))
        assert back["project"]["ui"]["rows"] == ["satisfaction"] and back["dataset"]["n_rows"] > 0
        # file formats with labels
        import pandas as pd
        import pyreadstat

        df = pd.DataFrame({"sex": [1, 2, 2, 1], "age": [30, 41, 25, 52]})
        dta = Path(tmp) / "t.dta"
        pyreadstat.write_dta(df, str(dta), column_labels=["Sex", "Age"],
                             variable_value_labels={"sex": {1: "Male", 2: "Female"}})
        opened = json.loads(post("/api/open", {"path": str(dta)}))["dataset"]
        assert opened["variables"][0]["label"] == "Sex"
        xlsx = Path(tmp) / "t.xlsx"
        df.to_excel(xlsx, index=False)
        assert json.loads(post("/api/open", {"path": str(xlsx)}))["dataset"]["n_rows"] == 4
    print("Self-test passed")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--browser", action="store_true", help="use the web browser instead of a window")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("file", nargs="?", help="a .qap project to open (double-click in Explorer)")
    args = parser.parse_args()
    if args.selftest:
        try:
            return selftest()
        except Exception:
            logging.getLogger(__name__).exception("Self-test failed")
            raise
    setup_logging()
    try:
        sys.path.insert(0, str(root()))
        from quantanalyst.updater import clean_old_installers

        clean_old_installers()  # the installer of an update that already ran
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Could not clean old installers")
    port = args.port or free_port()
    project = args.file if args.file and args.file.lower().endswith(".qap") and Path(args.file).is_file() else None
    start_server(port, project)
    url = f"http://127.0.0.1:{port}/"
    if not wait_until_ready(url + "api/ping"):
        logging.error("The analysis engine did not start")
        return 1
    if args.browser:
        import webbrowser

        webbrowser.open(url)
        print(f"{APP_NAME} is running at {url}  (press Ctrl+C to stop)")
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    import webview

    webview.create_window(APP_NAME, url, js_api=JsApi(), width=1360, height=860, min_size=(980, 640),
                          background_color="#F7F7F5", text_select=True)
    webview.start(private_mode=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
