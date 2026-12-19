# Developing QuantAnalyst

## How it is built

- `quantanalyst/` is the analysis engine in Python: reading files (`data.py`), tables (`tables.py`), tests (`stats.py`), plain-language readings (`interpret.py`), Excel export (`export.py`), formulas for new variables (`expr.py`), changes to the data with undo and the log (`edit.py`) and saving the data to Stata/SPSS/Excel/CSV (`save.py`).
- `quantanalyst/server.py` is a small local web server (Flask, served by waitress on 127.0.0.1 only).
- `quantanalyst/web/` is the window itself: plain HTML, CSS and JavaScript, no build step.
- `desktop_app.py` starts the server and shows the page in a native window with pywebview.

## Run from source

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows;  source .venv/bin/activate on macOS/Linux
pip install -r requirements-desktop.txt
python desktop_app.py            # app window
python desktop_app.py --browser  # or open it in your web browser
```

To open `.ods` files, also `pip install odfpy`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
python desktop_app.py --selftest
```

## Release a new version

1. Change `__version__` in `quantanalyst/__init__.py` and update `docs/RELEASE_NOTES.md`.
2. Push a tag such as `v0.1.0`, or run **Actions → Build Windows installer → Run workflow**.
3. The workflow tests the code, builds `QuantAnalyst.exe` with PyInstaller, self-tests it, builds the installer with Inno Setup and publishes it on the Releases page.
