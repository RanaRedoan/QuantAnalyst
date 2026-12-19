"""QuantAnalyst project files (.qap): stop work and carry on later from the same place.

A project is a small JSON file. It does not copy the data; it remembers where the data file is
and everything set up on top of it: changes made to the data (as a list of steps that are made
again when the project opens), variable types, the weight, multiple-response sets, and the
window's own state (tables, options, export choices, preferences) as the window sent it.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from . import __version__, edit
from .data import DataError, Dataset

FORMAT = "quantanalyst-project"
EXTENSION = ".qap"


def dumps(ds: Dataset, ui: dict) -> str:
    proj = {
        "format": FORMAT,
        "version": 1,
        "app_version": __version__,
        "saved": datetime.now().isoformat(timespec="seconds"),
        "data": {"path": ds.path, "name": ds.name.split(" · ")[0], "sheet": ds.sheet,
                 "n_rows": ds.n_rows, "n_cols": ds.n_cols, "sample": not ds.path},
        # changes made to the data (edit cells, compute, recode …): made again on the original file when opened
        "edits": [{"time": e["time"], "cmd": e["cmd"], "op": e["op"]} for e in edit._history(ds)["log"]],
        "kinds": {n: v.kind for n, v in ds.variables.items() if v.kind != v.detected_kind},
        "weight": ds.weight,
        "mr_sets": [
            {"kind": st["kind"], "title": st["title"], "members": st["members"], "stem": st["stem"],
             "source": st.get("source"), "parent": st.get("parent")}
            for st in ds.mr_sets.values()
        ],
        "groupings": ds.groupings,
        "grouped": sorted(ds.grouped),
        "ui": ui,
    }
    return json.dumps(proj, ensure_ascii=False, indent=1)


def loads(text: str) -> dict:
    try:
        proj = json.loads(text)
    except ValueError:
        raise DataError("This is not a QuantAnalyst project file.") from None
    if not isinstance(proj, dict) or proj.get("format") != FORMAT:
        raise DataError("This is not a QuantAnalyst project file.")
    proj.setdefault("data", {})
    return proj


def find_data(proj: dict, project_path: str = "") -> str | None:
    """The data file: where it was, or next to the project file if both were moved together."""
    data = proj.get("data") or {}
    if data.get("sample"):
        return None
    path = data.get("path") or ""
    if path and Path(path).is_file():
        return path
    if project_path and data.get("name"):
        beside = Path(project_path).with_name(data["name"])
        if beside.is_file():
            return str(beside)
    return None


def apply(ds: Dataset, proj: dict) -> list[str]:
    """Set up an opened dataset as the project had it. Returns what could not be restored."""
    warnings = edit.replay(ds, proj.get("edits") or [])
    for name, kind in (proj.get("kinds") or {}).items():
        try:
            ds.set_kind(name, kind)
        except DataError as e:
            warnings.append(str(e))
    for st in proj.get("mr_sets") or []:
        try:
            if st.get("kind") == "split":
                name = ds.add_split_set(st["source"])
                ds.mr_sets[name]["title"] = st.get("title") or ds.mr_sets[name]["title"]
            else:
                ds.add_mr_set(st.get("members") or [], title=st.get("title", ""), stem=st.get("stem") or "",
                              parent=st.get("parent") or "")
        except (DataError, KeyError) as e:
            warnings.append(f"Multiple-response set “{st.get('title', '')}” was not restored: {e}")
    for name, groups in (proj.get("groupings") or {}).items():
        try:
            ds.set_groups(name, groups)
            if name not in (proj.get("grouped") or []):
                ds.set_view(name, "summary" if ds.var(name).kind == "numeric" else "table")
        except DataError as e:
            warnings.append(f"Ranges for “{name}” were not restored: {e}")
    if proj.get("weight"):
        try:
            ds.set_weight(proj["weight"])
        except DataError as e:
            warnings.append(str(e))
    return warnings
