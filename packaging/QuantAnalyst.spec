# PyInstaller build of the QuantAnalyst desktop app.
#   pyinstaller --noconfirm packaging/QuantAnalyst.spec
# Output: dist/QuantAnalyst/QuantAnalyst.exe (+ its _internal folder).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent

datas = [(str(p), str(p.parent.relative_to(ROOT)))
         for p in (ROOT / "quantanalyst" / "web").rglob("*") if p.is_file()]
datas += collect_data_files("pyreadstat")

hiddenimports = []
for package in ("quantanalyst", "waitress", "flask", "pyreadstat", "openpyxl", "xlrd",
                "scipy.stats", "scipy.special"):
    hiddenimports += collect_submodules(package)
if sys.platform == "win32":
    hiddenimports += collect_submodules("webview")

a = Analysis(
    [str(ROOT / "desktop_app.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    excludes=["tkinter", "matplotlib", "IPython", "jupyter", "pytest", "PyQt5", "PyQt6", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="QuantAnalyst",
    icon=str(ROOT / "packaging" / "icon.ico"),
    console=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="QuantAnalyst")
