"""Keeps changes to the data safe while you work.

After every change the list of changes (the same steps a project keeps) is written to a small file in
the app's own folder on this computer. If the app closes before the data or a project is saved (a crash,
a power cut, closing without saving by mistake), opening the same data file again offers to make those
changes again. The file is removed as soon as the changes are saved, or when the user discards them.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime
from pathlib import Path

from . import edit
from .data import Dataset

FORMAT = "quantanalyst-recovery"


def key(ds: Dataset) -> str:
    """Which data file this is: its name, size and sheet (so it also matches after being moved)."""
    size = ""
    try:
        size = str(os.stat(ds.path).st_size) if ds.path else ""
    except OSError:
        pass
    name = ds.name.split(" · ")[0] if ds.path else "sample"
    raw = f"{name.lower()}|{size}|{ds.sheet or ''}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]


class Journal:
    def __init__(self, folder: str | Path | None):
        self.folder = Path(folder) if folder else None

    def _file(self, ds: Dataset) -> Path | None:
        if not self.folder:
            return None
        if not getattr(ds, "journal_key", None):
            ds.journal_key = key(ds)
        return self.folder / f"{ds.journal_key}.json"

    def update(self, ds: Dataset):
        """Write the changes not yet saved, or remove the file when there are none."""
        f = self._file(ds)
        if not f:
            return
        if not edit.unsaved(ds):
            self.discard(ds)
            return
        h = edit._history(ds)
        body = {"format": FORMAT, "written": datetime.now().isoformat(timespec="seconds"),
                "data": {"name": ds.name, "path": ds.path, "sheet": ds.sheet, **h["start"]},
                "edits": [{"time": e["time"], "cmd": e["cmd"], "op": e["op"]} for e in h["log"]]}
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, f)
        except OSError:
            pass  # keeping a safety copy must never stop the work itself

    def discard(self, ds: Dataset):
        f = self._file(ds)
        if f and f.exists():
            try:
                f.unlink()
            except OSError:
                pass

    def pending(self, ds: Dataset) -> dict | None:
        """Changes from an earlier session that are not in the data as it was just opened."""
        f = self._file(ds)
        if not f or not f.exists():
            return None
        try:
            body = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if body.get("format") != FORMAT:
            return None
        start = edit._history(ds)["start"]
        data = body.get("data") or {}
        if (data.get("n_rows"), data.get("n_cols")) != (start["n_rows"], start["n_cols"]):
            return None
        done = [e["cmd"] for e in edit._history(ds)["log"]]
        edits = body.get("edits") or []
        if [e.get("cmd") for e in edits[:len(done)]] != done or len(edits) <= len(done):
            return None
        rest = edits[len(done):]
        return {"n": len(rest), "written": body.get("written"), "edits": rest,
                "cmds": [e.get("cmd", "").split("\n")[0] for e in rest[:6]]}

    def restore(self, ds: Dataset) -> list[str]:
        p = self.pending(ds)
        if not p:
            return []
        warnings = []
        for e in p["edits"]:
            try:
                edit.apply(ds, e.get("op") or {}, when=e.get("time"))
            except Exception as err:  # noqa: BLE001
                warnings.append(f"A change could not be made again ({e.get('cmd', '')}): {err}")
        self.update(ds)
        return warnings
