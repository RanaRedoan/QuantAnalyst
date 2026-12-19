/* QuantAnalyst: changing the data. Edit cells, rename, labels, delete, new variables (formula,
   if / else, recode), undo / redo, the log of changes and saving the data to a file.
   Loaded before app.js; uses its helpers ($, esc, api, modal, …) only when called. */
"use strict";

const EDIT = { selRows: new Set(), rowAnchor: null, cell: null, logOpen: false, funcs: null };

// ---------------------------------------------------------------- after any change
function hist() { return (S.ds && S.ds.history) || { n: 0 }; }

function afterEdit(res, quiet) {
  S.ds = res.dataset;
  gridCache.clear();
  S.testCache = {};
  const ren = res.renamed || {};
  const fix = (n) => ren[n] || n;
  const known = (n) => !!varByName(n) || !!mrByName(n);
  S.rows = S.rows.map(fix).filter(known);
  S.cols = S.cols.map(fix).filter(known);
  S.checked = new Set([...S.checked].map(fix).filter(known));
  for (const k of ["flags", "chartOpen", "chartType"]) {
    for (const [a, b] of Object.entries(ren)) if (S[k][a] !== undefined) { S[k][b] = S[k][a]; delete S[k][a]; }
  }
  if (S.selected) S.selected = fix(S.selected);
  if (S.selected && !known(S.selected)) S.selected = null;
  if (res.rows_deleted || res.summary) EDIT.selRows.clear();
  if (res.new) S.selected = res.new;
  setTitle(S.ds.name);
  render(); renderMenubar();
  if (S.view === "data" && res.new) setTimeout(() => scrollToVar(res.new), 0);
  if (S.view === "analyze" && (S.rows.length || S.models.length)) rebuild();
  const what = res.entry ? res.entry.summary : res.summary;
  if (what) status(res.entry ? what : `Undone or redone: ${what}`);
  if (!quiet && res.entry) toast(res.entry.summary + ".", "", { label: "Undo", run: () => undoRedo("undo") });
}

async function edit(op, quiet) {
  const res = await api("/api/edit", op);
  afterEdit(res, quiet);
  return res;
}

async function undoRedo(which) {
  const h = hist();
  if (!S.ds || !(which === "undo" ? h.undo : h.redo)) return;
  try {
    const res = await api(`/api/${which}`, {});
    afterEdit(res);
    toast(`${which === "undo" ? "Undone" : "Redone"}: ${res.summary}.`);
  } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- folders: file boxes open where the data is
let LAST_DIR = "";
const folderOf = (p) => (p && /[\\/]/.test(p) ? p.replace(/[\\/][^\\/]*$/, "") : "");
function rememberFolder(path) { const f = folderOf(path); if (f) LAST_DIR = f; }
// the folder of the open project or data file, else the last folder a file was opened from
function workFolder() { return folderOf(S.projectPath) || (S.ds && S.ds.history && S.ds.history.folder) || LAST_DIR; }

// ---------------------------------------------------------------- unsaved changes
// Every change is also kept in a safety copy on this computer until the data or a project is saved.
// Leaving the data with unsaved changes asks first, and offers to save the log where the user wants.
function keepChangesDialog(title, leaveLabel, onLeave) {
  const n = hist().n;
  modal(dlg(title, `
    <p>You changed the data (${plural(n, "change")}) and have not saved it. Save the data as a new file, or save a project: a project keeps the changes as steps and makes them again when you open it.</p>
    <label class="check"><input type="checkbox" id="kc-log" checked> ${desktop() ? "Save the log of changes to" : "Download the log of changes"}</label>
    ${desktop() ? `<div class="path-row"><input class="input mono" id="kc-path" spellcheck="false"><button class="btn btn-sm" id="kc-browse">Change…</button></div>` : ""}
    <p class="hint">Not sure? The changes are also kept safe on this computer: open the same data file again and QuantAnalyst offers to bring them back.</p>`,
  `<span class="left"><button class="btn btn-danger-text" id="kc-leave">${leaveLabel}</button></span>
   <button class="btn" data-close>Cancel</button>
   <button class="btn" id="kc-proj">Save project…</button>
   <button class="btn btn-primary" id="kc-data">Save data as…</button>`),
  async (m) => {
    const box = $("#kc-path", m), on = $("#kc-log", m);
    if (box) {
      try { box.value = (await api("/api/unsaved")).log_path || ""; } catch (e) { /* no default */ }
      if (!box.value) box.value = (workFolder() ? workFolder() + "\\" : "") + `${dataBase()} changes.log`;
      on.onchange = () => { box.disabled = $("#kc-browse", m).disabled = !on.checked; };
      $("#kc-browse", m).onclick = async () => {
        const p = await window.pywebview.api.save_path(box.value.split(/[\\/]/).pop(), "log", folderOf(box.value) || workFolder());
        if (p) box.value = p;
      };
    }
    const writeLog = async () => {
      if (!on.checked) return true;
      try {
        if (box) { if (!box.value.trim()) return true; await api("/api/log/save", { path: box.value.trim() }); toast(`Log saved: ${box.value.trim().split(/[\\/]/).pop()}`); }
        else { const r = await api("/api/log/save", { filename: `${dataBase()} changes.log` }, { raw: true }); download(await r.blob(), `${dataBase()} changes.log`); }
        return true;
      } catch (e) { fail(e); return false; }
    };
    $("#kc-leave", m).onclick = async () => {
      if (!(await writeLog())) return;
      try { await api("/api/discard", {}); } catch (e) { /* closing anyway */ }
      closeModal(); onLeave();
    };
    $("#kc-proj", m).onclick = async () => { if (!(await writeLog())) return; closeModal(); saveProject(false); };
    $("#kc-data", m).onclick = async () => { if (!(await writeLog())) return; closeModal(); saveDataDialog(); };
  }, null, "wide");
}

function guardUnsaved(next) {
  if (!S.ds || !hist().unsaved) return next();
  keepChangesDialog("Keep your changes?", "Don't save data", next);
}
// asked by the window frame when it is about to close (desktop_app.py)
window.qaConfirmClose = () => keepChangesDialog("Close QuantAnalyst?", "Close without saving data", () => window.pywebview.api.close_now());

// changes from an earlier session that were never saved (the app was closed or stopped)
function offerRecovery(res) {
  const r = res && res.recovery;
  if (!r) return;
  const when = r.written ? r.written.replace("T", " ").slice(0, 16) : "";
  modal(dlg("Bring back unsaved changes?", `
    <p>Last time${when ? ` (${esc(when)})` : ""} you made <b>${plural(r.n, "change")}</b> to this file that ${r.n === 1 ? "was" : "were"} not saved:</p>
    <pre class="rec-list">${r.cmds.map(esc).join("\n")}${r.n > r.cmds.length ? `\n… and ${r.n - r.cmds.length} more` : ""}</pre>
    <p>Make them again now? You can still undo them one by one.</p>`,
  `<span class="left"><button class="btn btn-danger-text" id="rc-drop">Discard them</button></span>
   <button class="btn" data-close>Later</button><button class="btn btn-primary" id="rc-ok">Bring them back</button>`),
  (m) => {
    $("#rc-ok", m).onclick = async () => {
      try {
        const out = await api("/api/recovery", { action: "restore" });
        closeModal(); afterEdit({ dataset: out.dataset }, true);
        toast(`Brought back ${plural(r.n, "change")}.`);
        (out.warnings || []).forEach((w) => toast(w, "notice"));
      } catch (e) { fail(e); }
    };
    $("#rc-drop", m).onclick = async () => { try { await api("/api/recovery", { action: "discard" }); } catch (e) { /* nothing kept */ } closeModal(); };
  });
}

// ---------------------------------------------------------------- commands, menus, keys
function editCommands() {
  return {
    undo: () => undoRedo("undo"), redo: () => undoRedo("redo"),
    compute: () => computeDialog({}), "compute-cases": () => computeDialog({ mode: "cases" }),
    recode: () => recodeDialog(S.selected && !isMR(S.selected) ? S.selected : ""),
    "edit-var": () => { const n = pickOne(); if (n) editVarDialog(n); },
    "delete-vars": () => deleteVarsDialog(),
    "delete-rows": () => deleteRowsDialog(),
    "save-data": () => saveDataDialog(),
    "save-log": () => saveLog(),
    "log": () => { EDIT.logOpen = !EDIT.logOpen; renderLogPane(); renderMenubar(); },
  };
}

function editKeys(e) {
  const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  const typing = e.target.closest?.("input, textarea, select, [contenteditable]");
  if (ctrl && !typing && !$(".modal-back") && (k === "z" || k === "y")) {
    e.preventDefault();
    undoRedo(k === "y" || e.shiftKey ? "redo" : "undo");
    return true;
  }
  if (!S.ds) return false;
  if (ctrl && k === "l") { e.preventDefault(); run("log"); return true; }
  if (ctrl && k === "g" && !$(".modal-back")) { e.preventDefault(); run("compute"); return true; }
  if (ctrl && e.shiftKey && k === "d") { e.preventDefault(); run("save-data"); return true; }
  if (!typing && !ctrl && e.key === "Delete" && !$(".modal-back") && S.view === "data" && EDIT.selRows.size) {
    e.preventDefault(); deleteRows([...EDIT.selRows]); return true;
  }
  return false;
}

function pickOne() {
  const n = (S.selected && !isMR(S.selected) && S.selected) || [...S.checked].find((x) => !isMR(x));
  if (!n) toast("Select a variable first: click it in the list or its column header.", "notice");
  return n;
}

// a small menu at the pointer (right-click on a column header, a row number or a variable)
function contextMenu(e, items) {
  e.preventDefault();
  closeMenu();
  $("#ctx")?.remove();
  const el = document.createElement("div");
  el.className = "menu"; el.id = "ctx";
  el.innerHTML = items.map((it, i) => it === "-" ? '<div class="sep"></div>'
    : `<button class="mi ${it.danger ? "danger" : ""}" data-i="${i}" ${it.off ? "disabled" : ""}><span class="tick"></span><span>${esc(it.label)}</span>${it.key ? `<span class="key">${it.key}</span>` : ""}</button>`).join("");
  document.body.appendChild(el);
  const w = el.offsetWidth, h = el.offsetHeight;
  el.style.left = Math.min(e.clientX, innerWidth - w - 6) + "px";
  el.style.top = Math.min(e.clientY, innerHeight - h - 6) + "px";
  el.querySelectorAll(".mi").forEach((b) => b.onclick = () => { el.remove(); Promise.resolve(items[+b.dataset.i].run()).catch(fail); });
  const away = (ev) => { if (!el.contains(ev.target)) { el.remove(); document.removeEventListener("mousedown", away, true); } };
  setTimeout(() => document.addEventListener("mousedown", away, true), 0);
}

function varMenu(e, name) {
  const v = varByName(name);
  if (!v) return;
  const ticked = [...S.checked].filter((n) => !isMR(n));
  const many = ticked.length > 1 && ticked.includes(name);
  contextMenu(e, [
    { label: "Properties", run: () => { S.panes.drawer = true; if (S.view !== "data") setView("data"); selectVar(name, true); } },
    { label: "Rename and labels…", run: () => editVarDialog(name) },
    "-",
    { label: "Recode…", run: () => recodeDialog(name) },
    { label: "New variable from this…", run: () => computeDialog({ expr: refName(name), after: name }) },
    "-",
    { label: many ? `Delete ${ticked.length} ticked variables…` : `Delete ${name}…`, danger: true, run: () => deleteVarsDialog(many ? ticked : [name]) },
  ]);
}

const refName = (n) => (/^[A-Za-z_][A-Za-z0-9_]*$/.test(n) ? n : "`" + n + "`");

// ---------------------------------------------------------------- the data grid: edit cells, select rows
function wireGridEditing() {
  const body = $("#grid-body"), head = $("#grid-head"), sc = $("#grid-scroll");
  body.ondblclick = (e) => {
    const c = e.target.closest(".gc");
    if (c) startCellEdit(+c.dataset.r, +c.dataset.c);
  };
  body.onmousedown = (e) => {
    const num = e.target.closest(".gnum");
    if (!num || e.button !== 0) return;
    e.preventDefault();
    selectRow(+num.dataset.r, e.shiftKey, e.ctrlKey || e.metaKey);
  };
  body.oncontextmenu = (e) => {
    const num = e.target.closest(".gnum"), cell = e.target.closest(".gc");
    if (num) {
      const r = +num.dataset.r;
      if (!EDIT.selRows.has(r)) selectRow(r, false, false);
      const rows = [...EDIT.selRows];
      return contextMenu(e, [{ label: rows.length > 1 ? `Delete ${rows.length} rows` : `Delete row ${r + 1}`, key: "Del", danger: true, run: () => deleteRows(rows) }]);
    }
    if (cell) {
      const r = +cell.dataset.r, name = S.ds.variables[+cell.dataset.c].name;
      return contextMenu(e, [
        { label: "Edit this value", key: "Double-click", run: () => startCellEdit(r, +cell.dataset.c) },
        { label: "Make it missing", run: () => edit({ op: "set_cell", row: r, var: name, value: "" }) },
        "-",
        { label: `Delete row ${r + 1}`, danger: true, run: () => deleteRows([r]) },
      ]);
    }
  };
  head.oncontextmenu = (e) => { const h = e.target.closest(".gh"); if (h) varMenu(e, h.dataset.var); };
  sc.tabIndex = -1;
}

function selectRow(r, range, toggle) {
  if (range && EDIT.rowAnchor !== null) {
    const a = Math.min(EDIT.rowAnchor, r), b = Math.max(EDIT.rowAnchor, r);
    if (!toggle) EDIT.selRows.clear();
    for (let i = a; i <= b; i++) EDIT.selRows.add(i);
  } else if (toggle) {
    EDIT.selRows.has(r) ? EDIT.selRows.delete(r) : EDIT.selRows.add(r);
    EDIT.rowAnchor = r;
  } else {
    if (EDIT.selRows.size === 1 && EDIT.selRows.has(r)) EDIT.selRows.clear(); else { EDIT.selRows.clear(); EDIT.selRows.add(r); }
    EDIT.rowAnchor = r;
  }
  drawGrid();
  const n = EDIT.selRows.size;
  status(n ? `${plural(n, "row")} selected · Delete key or right-click to delete` : "Ready");
}

async function deleteRows(rows) {
  if (!rows.length) return;
  try { await edit({ op: "drop_rows", rows }); } catch (e) { fail(e); }
}

function startCellEdit(r, c) {
  const v = S.ds.variables[c];
  const chunk = gridCache.get(`${S.labels}:${Math.floor(r / CHUNK)}`);
  if (!v || !chunk) return;
  finishCellEdit(false);
  const initial = chunk[r % CHUNK][c];
  const RH = rowH();
  const inner = $("#grid-inner");
  const box = document.createElement("input");
  box.className = "cell-editor" + (v.kind === "numeric" || (!S.labels && v.kind === "categorical") ? " num" : "");
  box.value = initial;
  box.spellcheck = false;
  box.style.cssText = `left:${NUM_W + c * COL_W}px;top:${HEAD_H + r * RH}px;width:${COL_W}px;height:${RH}px`;
  box.title = v.has_value_labels ? "Type a code or one of its labels · Enter to save · Esc to cancel" : "Enter to save · Esc to cancel · empty = missing";
  inner.appendChild(box);
  EDIT.cell = { r, c, box, initial };
  box.focus(); box.select();
  box.onkeydown = (e) => {
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); finishCellEdit(false); }
    else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      const next = e.key === "Enter" ? [r + (e.shiftKey ? -1 : 1), c] : [r, c + (e.shiftKey ? -1 : 1)];
      finishCellEdit(true).then((ok) => {
        if (ok === false) return;
        const [nr, nc] = next;
        if (nr >= 0 && nr < S.ds.n_rows && nc >= 0 && nc < S.ds.n_cols) {
          ensureCellVisible(nr, nc);
          setTimeout(() => startCellEdit(nr, nc), 60);
        }
      });
    }
  };
  box.onblur = () => setTimeout(() => EDIT.cell && EDIT.cell.box === box && finishCellEdit(true), 0);
}

async function finishCellEdit(save) {
  const cur = EDIT.cell;
  if (!cur) return;
  EDIT.cell = null;
  const value = cur.box.value;
  cur.box.remove();
  if (!save || value === cur.initial) return;
  const name = S.ds.variables[cur.c].name;
  try {
    await edit({ op: "set_cell", row: cur.r, var: name, value }, true);
    status(`${name}, row ${cur.r + 1}: ${value === "" ? "." : value} · Ctrl+Z to undo`);
    return true;
  } catch (e) { fail(e); return false; }
}

function ensureCellVisible(r, c) {
  const sc = $("#grid-scroll"), RH = rowH();
  const top = HEAD_H + r * RH, left = NUM_W + c * COL_W;
  if (top < sc.scrollTop + HEAD_H) sc.scrollTop = top - HEAD_H;
  if (top + RH > sc.scrollTop + sc.clientHeight) sc.scrollTop = top + RH - sc.clientHeight;
  if (left < sc.scrollLeft + NUM_W) sc.scrollLeft = left - NUM_W;
  if (left + COL_W > sc.scrollLeft + sc.clientWidth) sc.scrollLeft = left + COL_W - sc.clientWidth;
}

// ---------------------------------------------------------------- properties pane: name and label in place
function drawerEditHTML(v) {
  return `<div class="drawer-sec">
      <div class="field" style="margin-top:0"><label for="dr-name">Name</label>
        <input class="input mono" id="dr-name" value="${esc(v.name)}" spellcheck="false" autocomplete="off"></div>
      <div class="field"><label for="dr-label">Label</label>
        <textarea class="input" id="dr-label" rows="2" spellcheck="false">${esc(v.label)}</textarea></div>
      <div class="dr-actions">
        <button class="btn btn-sm" id="dr-vl">Value labels…</button>
        <button class="btn btn-sm" id="dr-recode">Recode…</button>
        <button class="btn btn-sm" id="dr-compute" title="A new variable made from this one">New from this…</button>
        <span class="spacer"></span>
        <button class="icon-btn danger" id="dr-del" title="Delete this variable">${ICON.trash}</button>
      </div>
    </div>`;
}

function wireDrawerEdit(v) {
  const commit = async (inp, op) => {
    const val = inp.value.trim();
    if (val === inp.defaultValue.trim()) return;
    try { await edit(op(val)); } catch (e) { fail(e); inp.value = inp.defaultValue; }
  };
  const nm = $("#dr-name"), lb = $("#dr-label");
  nm.onkeydown = (e) => { if (e.key === "Enter") nm.blur(); if (e.key === "Escape") { nm.value = nm.defaultValue; nm.blur(); } };
  nm.onblur = () => commit(nm, (to) => ({ op: "rename", var: v.name, to }));
  lb.onkeydown = (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); lb.blur(); } if (e.key === "Escape") { lb.value = lb.defaultValue; lb.blur(); } };
  lb.onblur = () => commit(lb, (label) => ({ op: "label", var: v.name, label }));
  $("#dr-vl").onclick = () => editVarDialog(v.name, true);
  $("#dr-recode").onclick = () => recodeDialog(v.name);
  $("#dr-compute").onclick = () => computeDialog({ expr: refName(v.name), after: v.name });
  $("#dr-del").onclick = () => deleteVarsDialog([v.name]);
}

// ---------------------------------------------------------------- rename, label, value labels
async function editVarDialog(name, focusLabels) {
  let v;
  try { v = await api(`/api/variable/${encodeURIComponent(name)}`); } catch (e) { return fail(e); }
  let rows = v.value_labels.map((x) => ({ code: String(x.code), label: x.label }));
  const canLabel = v.numeric_storage;
  const draw = (m) => {
    $("#vl-rows", m).innerHTML = rows.map((r, i) => `
      <div class="vl-row" data-i="${i}">
        <input class="input mono" data-k="code" value="${esc(r.code)}" placeholder="Code" inputmode="decimal">
        <input class="input" data-k="label" value="${esc(r.label)}" placeholder="Label">
        <button class="icon-btn" data-del="${i}" title="Remove">${ICON.x}</button>
      </div>`).join("") || `<div class="muted vl-empty">No value labels.</div>`;
    m.querySelectorAll(".vl-row input").forEach((inp) => inp.oninput = () => { rows[+inp.closest(".vl-row").dataset.i][inp.dataset.k] = inp.value; });
    m.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => { rows.splice(+b.dataset.del, 1); draw(m); });
  };
  modal(dlg(`Variable ${esc(v.name)}`, `
    <div class="two">
      <div class="field" style="margin-top:0"><label for="ev-name">Name</label><input class="input mono" id="ev-name" value="${esc(v.name)}" spellcheck="false"></div>
      <div class="field" style="margin-top:0"><label for="ev-label">Label</label><input class="input" id="ev-label" value="${esc(v.label)}"></div>
    </div>
    <div class="field"><label>Value labels</label>
      ${canLabel ? `<div class="vl-head"><span>Code</span><span>Label</span><span></span></div><div id="vl-rows" class="vl-rows"></div>
      <div class="row-btns"><button class="btn btn-sm" id="vl-add">Add a label</button>
        ${!rows.length && v.top && v.top.length ? `<button class="btn btn-sm" id="vl-fill" title="One line for each value in the data">Add a line for each value</button>` : ""}</div>
      <p class="hint">Labels say what each code means, e.g. 1 = Male. They are shown in tables and saved with Stata and SPSS files.</p>`
      : `<p class="hint">${esc(v.name)} holds text, so it needs no value labels. To turn its answers into number codes, use Recode.</p>`}
    </div>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="ev-ok">Save</button>`),
  (m) => {
    if (canLabel) {
      draw(m);
      $("#vl-add", m).onclick = () => { rows.push({ code: "", label: "" }); draw(m); m.querySelector(".vl-row:last-child [data-k=code]").focus(); };
      $("#vl-fill", m) && ($("#vl-fill", m).onclick = async () => {
        try {
          const cb = await api(`/api/codebook/${encodeURIComponent(name)}`);
          rows = (cb.codes || []).map((c) => ({ code: c.code, label: c.label || "" }));
          draw(m);
        } catch (e) { fail(e); }
      });
      if (focusLabels) setTimeout(() => (m.querySelector(".vl-row [data-k=label]") || $("#vl-add", m)).focus(), 30);
    }
    $("#ev-ok", m).onclick = async () => {
      const newName = $("#ev-name", m).value.trim(), label = $("#ev-label", m).value.trim();
      const before = JSON.stringify(v.value_labels.map((x) => [String(x.code), x.label]));
      const after = JSON.stringify(rows.filter((r) => r.code.trim() || r.label.trim()).map((r) => [r.code.trim(), r.label.trim()]));
      try {
        let cur = v.name;
        if (canLabel && before !== after) await edit({ op: "value_labels", var: cur, labels: rows }, true);
        if (label !== (v.label || "")) await edit({ op: "label", var: cur, label }, true);
        if (newName !== v.name) { await edit({ op: "rename", var: cur, to: newName }, true); cur = newName; }
        closeModal();
        toast(`Saved ${cur}.`, "", { label: "Undo", run: () => undoRedo("undo") });
      } catch (e) { fail(e); }
    };
  }, null, "wide");
}

// ---------------------------------------------------------------- deleting
function deleteVarsDialog(names) {
  names = names || [...S.checked].filter((n) => !isMR(n));
  if (!names.length && S.selected && !isMR(S.selected)) names = [S.selected];
  if (!names.length) return toast("Tick the variables to delete in the list, or select one first.", "notice");
  const list = names.slice(0, 12).map((n) => `<span class="mono chip-s">${esc(n)}</span>`).join(" ") + (names.length > 12 ? ` and ${names.length - 12} more` : "");
  modal(dlg(names.length === 1 ? `Delete ${esc(names[0])}?` : `Delete ${names.length} variables?`, `
    <p>${list}</p>
    <p>${names.length === 1 ? "The variable is" : "They are"} removed from the data in this window. Your file is not changed until you save the data, and Edit › Undo brings ${names.length === 1 ? "it" : "them"} back.</p>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-danger" id="dv-ok">Delete</button>`),
  (m) => {
    $("#dv-ok", m).onclick = async () => {
      try { await edit({ op: "drop_vars", vars: names }); names.forEach((n) => S.checked.delete(n)); closeModal(); renderSidebar(); } catch (e) { fail(e); }
    };
    setTimeout(() => $("#dv-ok", m).focus(), 0);
  });
}

function deleteRowsDialog() {
  const sel = [...EDIT.selRows].sort((a, b) => a - b);
  let timer = 0;
  modal(dlg("Delete rows", `
    ${sel.length ? `<label class="choice on"><input type="radio" name="dr-how" value="sel" checked><span>The ${plural(sel.length, "selected row")} (${esc(sel.slice(0, 6).map((r) => r + 1).join(", "))}${sel.length > 6 ? "…" : ""})</span></label>` : ""}
    <label class="choice ${sel.length ? "" : "on"}"><input type="radio" name="dr-how" value="if" ${sel.length ? "" : "checked"}><span>Every row where…</span></label>
    <div class="field"><input class="input mono" id="dr-if" placeholder='e.g. age < 18   or   consent == "No"   or   missing(id)' spellcheck="false" autocomplete="off">
      <p class="hint" id="dr-count">Write a condition. Rows where it is true are deleted; rows where it can't be known (a value is missing) are kept.</p></div>
    <p class="hint">${sel.length ? "" : "To delete particular rows, click their numbers in the data editor (Shift or Ctrl for several). "}Edit › Undo brings deleted rows back.</p>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-danger" id="dr-ok">Delete rows</button>`),
  (m) => {
    const how = () => m.querySelector("input[name=dr-how]:checked").value;
    m.querySelectorAll("input[name=dr-how]").forEach((r) => r.onchange = () => m.querySelectorAll(".choice").forEach((c) => c.classList.toggle("on", c.contains(m.querySelector("input[name=dr-how]:checked")))));
    const inp = $("#dr-if", m), out = $("#dr-count", m);
    inp.onfocus = () => { const r = m.querySelector("input[value=if]"); r.checked = true; r.onchange(); };
    inp.oninput = () => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        if (!inp.value.trim()) { out.className = "hint"; out.textContent = "Write a condition."; return; }
        try {
          const r = await api("/api/condition/count", { if: inp.value });
          out.className = "hint"; out.innerHTML = `This deletes <b>${nf0.format(r.n)}</b> of ${nf0.format(r.total)} rows.`;
        } catch (e) { out.className = "hint warn-text"; out.textContent = e.message; }
      }, 250);
    };
    if (!sel.length) setTimeout(() => inp.focus(), 0);
    $("#dr-ok", m).onclick = async () => {
      try {
        if (how() === "sel") await edit({ op: "drop_rows", rows: sel });
        else await edit({ op: "drop_rows", if: inp.value });
        closeModal();
      } catch (e) { fail(e); }
    };
  }, null, "wide");
}

// ---------------------------------------------------------------- new variable: formula or if / else
function computeDialog(opt = {}) {
  if (!S.ds) return;
  const st = {
    mode: opt.mode || "formula", name: opt.name || "", label: "", expr: opt.expr || "", cond: "", after: opt.after || null,
    cases: [{ if: "", value: "1", label: "" }, { if: "", value: "2", label: "" }], other: { value: "", label: "" },
  };
  let last = null, timer = 0, seq = 0, exists = false;
  const vars = S.ds.variables;
  const body = `
    <div class="cmp">
      <div class="cmp-main">
        <div class="two">
          <div class="field" style="margin-top:0"><label for="c-name">Name</label><input class="input mono" id="c-name" placeholder="e.g. income_pc" spellcheck="false" autocomplete="off" value="${esc(st.name)}"></div>
          <div class="field" style="margin-top:0"><label for="c-label">Label <span class="muted">(optional)</span></label><input class="input" id="c-label" placeholder="e.g. Income per person"></div>
        </div>
        <div class="cmp-tabs"><span class="segmented" id="c-mode"><button data-m="formula">Formula</button><button data-m="cases">If / else</button></span>
          <span class="muted" id="c-mode-help"></span></div>
        <div id="c-formula">
          <div class="field" style="margin-top:6px"><label for="c-expr">Value <span class="muted">=</span></label>
            <textarea class="input mono c-expr" id="c-expr" rows="3" spellcheck="false" placeholder="e.g. income / hh_size     or     age >= 18 & sex == &quot;Female&quot;     or     rowsum(q8_*)">${esc(st.expr)}</textarea></div>
          <div class="field"><label for="c-if">Only rows where <span class="muted">(optional; other rows stay missing, or keep their value when replacing)</span></label>
            <input class="input mono" id="c-if" spellcheck="false" autocomplete="off" placeholder="e.g. age >= 18"></div>
        </div>
        <div id="c-cases" hidden>
          <div class="case-head"><span>If</span><span>Value</span><span>Label <span class="muted">(optional)</span></span><span></span></div>
          <div id="c-case-rows"></div>
          <div class="case-row other"><span class="mono muted c-else">Otherwise</span><input class="input mono" id="c-else" placeholder=". (missing)"><input class="input" id="c-else-label" placeholder="Label"><span></span></div>
          <div class="row-btns"><button class="btn btn-sm" id="c-add">Add a condition</button><span class="hint" style="margin:0">The first condition that is true gives the value.</span></div>
        </div>
        <div class="preview" id="c-preview"><div class="muted">Type a formula to see the result here.</div></div>
      </div>
      <div class="cmp-side">
        <span class="segmented side-tabs" id="c-side"><button data-t="vars" class="on">Variables</button><button data-t="funcs">Functions</button></span>
        <div class="search">${ICON.search}<input id="c-find" placeholder="Filter" spellcheck="false" autocomplete="off"></div>
        <div class="pick-list" id="c-pick"></div>
        <p class="hint">Click to insert. ${"&"} and, | or, ! not, == equal, != not equal. Text in "quotes", . is missing.</p>
      </div>
    </div>`;
  modal(dlg("New variable", body, `<span class="left muted" id="c-note"></span><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="c-ok">Create variable</button>`),
  async (m) => {
    const q = (s) => $(s, m);
    const setMode = (md) => {
      st.mode = md;
      m.querySelectorAll("#c-mode button").forEach((b) => b.classList.toggle("on", b.dataset.m === md));
      q("#c-formula").hidden = md !== "formula"; q("#c-cases").hidden = md !== "cases";
      q("#c-mode-help").textContent = md === "formula" ? "One formula for every row" : "Different values for different rows, e.g. age groups";
      preview();
    };
    const drawCases = () => {
      q("#c-case-rows").innerHTML = st.cases.map((c, i) => `
        <div class="case-row" data-i="${i}">
          <input class="input mono" data-k="if" value="${esc(c.if)}" placeholder="${i === 0 ? "e.g. age < 18" : i === 1 ? "e.g. age < 60" : "condition"}" spellcheck="false" autocomplete="off">
          <input class="input mono" data-k="value" value="${esc(c.value)}" placeholder="value">
          <input class="input" data-k="label" value="${esc(c.label)}" placeholder="${i === 0 ? "e.g. Under 18" : ""}">
          <button class="icon-btn" data-del="${i}" title="Remove" ${st.cases.length < 2 ? "disabled" : ""}>${ICON.x}</button>
        </div>`).join("");
      m.querySelectorAll(".case-row[data-i] input").forEach((inp) => {
        inp.oninput = () => { st.cases[+inp.closest(".case-row").dataset.i][inp.dataset.k] = inp.value; preview(); };
        inp.onfocus = () => { last = inp; };
      });
      m.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => { st.cases.splice(+b.dataset.del, 1); drawCases(); preview(); });
    };
    const insert = (text) => {
      const el = last && m.contains(last) ? last : (st.mode === "formula" ? q("#c-expr") : m.querySelector(".case-row [data-k=if]"));
      const a = el.selectionStart ?? el.value.length, b = el.selectionEnd ?? el.value.length;
      const before = el.value.slice(0, a), pad = before && !/[\s(,]$/.test(before) && !/^[),]/.test(text) ? " " : "";
      el.value = before + pad + text + el.value.slice(b);
      const pos = a + pad.length + text.length - (text.endsWith("()") ? 1 : 0);
      el.focus(); el.setSelectionRange(pos, pos);
      el.dispatchEvent(new Event("input"));
    };
    let side = "vars";
    const drawPick = () => {
      const f = q("#c-find").value.trim().toLowerCase();
      if (side === "vars") {
        const hits = vars.filter((v) => !f || v.name.toLowerCase().includes(f) || (v.label || "").toLowerCase().includes(f)).slice(0, 400);
        q("#c-pick").innerHTML = hits.map((v) => `<button class="pick" data-ins="${esc(refName(v.name))}" title="${esc(v.title)}"><span class="vicon k-${v.kind}">${ICON[v.kind]}</span><span class="mono">${esc(v.name)}</span><span class="muted">${esc(v.label || "")}</span></button>`).join("") || `<div class="muted pick-empty">No match.</div>`;
      } else {
        const fs = (EDIT.funcs || []).filter((x) => !f || x.name.includes(f) || x.help.toLowerCase().includes(f));
        q("#c-pick").innerHTML = fs.map((x) => `<button class="pick fn" data-ins="${esc(x.name)}()" title="${esc(x.help)}"><span class="mono">${esc(x.name)}()</span><span class="muted">${esc(x.help.split(": ").slice(1).join(": "))}</span></button>`).join("");
      }
      m.querySelectorAll("#c-pick [data-ins]").forEach((b) => { b.onmousedown = (e) => e.preventDefault(); b.onclick = () => insert(b.dataset.ins); });
    };
    const opFor = () => {
      const name = q("#c-name").value.trim();
      const base = { op: "compute", name, label: q("#c-label").value.trim(), replace: exists, after: st.after };
      if (st.mode === "formula") return { ...base, expr: q("#c-expr").value, if: q("#c-if").value };
      return { ...base, cases: st.cases.filter((c) => c.if.trim() || c.value.trim()), else: { value: q("#c-else").value, label: q("#c-else-label").value } };
    };
    function preview() {
      clearTimeout(timer);
      timer = setTimeout(runPreview, 220);
    }
    async function runPreview() {
      const my = ++seq, name = q("#c-name").value.trim();
      exists = !!name && !!varByName(name);
      q("#c-ok").textContent = exists ? `Replace values of ${name}` : "Create variable";
      q("#c-ok").classList.toggle("btn-warn", exists);
      q("#c-note").innerHTML = exists ? `<span class="warn-text">${esc(name)} exists: its values will be replaced.</span>` : "";
      const op = opFor();
      if (st.mode === "formula" && !op.expr.trim()) { q("#c-preview").innerHTML = `<div class="muted">Type a formula to see the result here.</div>`; return; }
      if (st.mode === "cases" && !op.cases.some((c) => c.if.trim())) { q("#c-preview").innerHTML = `<div class="muted">Write the first condition, e.g. age &lt; 18.</div>`; return; }
      let r;
      try { r = await api("/api/compute/preview", { ...op, name: name && /^[A-Za-z_][A-Za-z0-9_]*$/.test(name) ? name : "" }); }
      catch (e) { if (my === seq) q("#c-preview").innerHTML = `<div class="pv-error">${esc(e.message)}</div>`; return; }
      if (my !== seq) return;
      q("#c-preview").innerHTML = previewHTML(r);
    }
    q("#c-mode").onclick = (e) => { const b = e.target.closest("button"); if (b) setMode(b.dataset.m); };
    q("#c-side").onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      side = b.dataset.t;
      m.querySelectorAll("#c-side button").forEach((x) => x.classList.toggle("on", x === b));
      drawPick();
    };
    q("#c-find").oninput = drawPick;
    ["#c-name", "#c-label", "#c-expr", "#c-if", "#c-else", "#c-else-label"].forEach((s) => {
      q(s).addEventListener("input", preview);
      q(s).addEventListener("focus", (e) => { if (s !== "#c-name" && s !== "#c-label") last = e.target; });
    });
    q("#c-add").onclick = () => { st.cases.push({ if: "", value: String(st.cases.length + 1), label: "" }); drawCases(); m.querySelector(".case-row[data-i]:last-of-type [data-k=if]")?.focus(); };
    q("#c-expr").onkeydown = (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); q("#c-ok").click(); } };
    q("#c-ok").onclick = async () => {
      const op = opFor();
      if (!op.name) { q("#c-name").focus(); return toast("Give the new variable a name.", "notice"); }
      try {
        const res = await edit(op);
        closeModal();
        if (S.view === "data") selectVar(res.new || op.name, true);
      } catch (e) { q("#c-preview").innerHTML = `<div class="pv-error">${esc(e.message)}</div>`; }
    };
    drawCases();
    setMode(st.mode);
    if (!EDIT.funcs) { try { EDIT.funcs = (await api("/api/formula/help")).functions; } catch (e) { EDIT.funcs = []; } }
    drawPick();
    setTimeout(() => (st.name ? q("#c-expr") : q("#c-name")).focus(), 0);
    last = q("#c-expr");
  }, null, "xwide");
}

function previewHTML(r) {
  const s = r.summary;
  const kind = { numeric: "Numbers", text: "Text", date: "Dates" }[s.kind] || "";
  let facts = `<b>${nf0.format(s.valid)}</b> value${s.valid === 1 ? "" : "s"}, <b>${nf0.format(s.missing)}</b> missing · ${kind}`;
  if (s.kind === "numeric" && s.valid) facts += ` · ${fmtStat(s.min)} to ${fmtStat(s.max)}, mean ${fmtStat(s.mean)}`;
  if (r.exists) facts += ` · <span class="warn-text">${nf0.format(r.changed)} value${r.changed === 1 ? "" : "s"} change</span>`;
  const top = s.top && s.top.length ? `<div class="pv-top">${s.top.map((t) => `<span class="pv-chip"><span class="mono">${esc(t.value)}</span>${t.label ? ` ${esc(t.label)}` : ""}<b>${nf0.format(t.n)}</b></span>`).join("")}${s.n_unique > s.top.length ? `<span class="muted">+${nf0.format(s.n_unique - s.top.length)} more</span>` : ""}</div>` : "";
  const smp = r.sample;
  const rows = smp && smp.rows.length ? `<table class="pv-table"><thead><tr><th>Row</th>${smp.columns.map((c) => `<th class="mono">${esc(c)}</th>`).join("")}<th class="res">Result</th></tr></thead>
    <tbody>${smp.rows.map((x) => `<tr><td class="muted">${x.row}</td>${x.inputs.map((v) => `<td>${v === "" ? '<span class="muted">.</span>' : esc(v)}</td>`).join("")}<td class="res">${x.value === "" ? '<span class="muted">.</span>' : esc(x.value)}</td></tr>`).join("")}</tbody></table>` : "";
  return `<div class="pv-facts">${facts}</div>${top}${rows}`;
}

// ---------------------------------------------------------------- recode
async function recodeDialog(name) {
  if (!S.ds) return;
  const vars = S.ds.variables;
  if (!name) name = vars[0].name;
  let rules = [{ old: "", new: "", label: "" }], timer = 0, seq = 0, numeric = true;
  const freeName = (b) => { let n = `${b}_r`, k = 2; while (varByName(n)) n = `${b}_r${k++}`; return n; };
  const options = vars.map((v) => `<option value="${esc(v.name)}" ${v.name === name ? "selected" : ""}>${esc(v.name)}${v.label ? " · " + esc(v.label.slice(0, 60)) : ""}</option>`).join("");
  modal(dlg("Recode", `
    <div class="two">
      <div class="field" style="margin-top:0"><label for="r-var">Variable</label><select class="select" id="r-var" style="width:100%">${options}</select></div>
      <div class="field" style="margin-top:0"><label>Put the result</label>
        <div class="r-into"><label class="radio"><input type="radio" name="r-into" value="new" checked>into a new variable</label>
          <input class="input mono" id="r-new" spellcheck="false" autocomplete="off">
          <label class="radio"><input type="radio" name="r-into" value="same">into the same variable</label></div></div>
    </div>
    <div class="rc-head"><span>Old value(s)</span><span></span><span>New value</span><span>Label <span class="muted">(optional)</span></span><span class="num">Rows</span><span></span></div>
    <div id="r-rules"></div>
    <div class="row-btns"><button class="btn btn-sm" id="r-add">Add a rule</button><button class="btn btn-sm" id="r-each" title="One rule for each value found in the data">A rule for each value</button>
      <span class="spacer"></span><span class="muted">All other values</span>
      <select class="select" id="r-else"><option value="copy">keep their value</option><option value="missing">become missing</option></select></div>
    <p class="hint" id="r-help"></p>
    <div class="preview" id="r-preview"></div>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="r-ok">Recode</button>`),
  (m) => {
    const q = (s) => $(s, m);
    const draw = (counts) => {
      q("#r-rules").innerHTML = rules.map((r, i) => `
        <div class="rc-row" data-i="${i}">
          <input class="input mono" data-k="old" value="${esc(r.old)}" placeholder="${numeric ? (i === 0 ? "e.g. 18/24 or 1 2 3" : "") : (i === 0 ? "e.g. Dhaka, Gazipur" : "")}" spellcheck="false" autocomplete="off">
          <span class="muted">→</span>
          <input class="input mono" data-k="new" value="${esc(r.new)}" placeholder="${i === 0 ? "e.g. 1" : ""}">
          <input class="input" data-k="label" value="${esc(r.label)}">
          <span class="num muted" data-count>${counts && counts[i] !== undefined ? nf0.format(counts[i]) : ""}</span>
          <button class="icon-btn" data-del="${i}" title="Remove" ${rules.length < 2 ? "disabled" : ""}>${ICON.x}</button>
        </div>`).join("");
      m.querySelectorAll(".rc-row input").forEach((inp) => inp.oninput = () => { rules[+inp.closest(".rc-row").dataset.i][inp.dataset.k] = inp.value; preview(); });
      m.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => { rules.splice(+b.dataset.del, 1); draw(); preview(); });
    };
    const setVar = (n) => {
      name = n;
      const v = varByName(n);
      numeric = v.numeric_storage;
      q("#r-new").value = freeName(n);
      q("#r-help").innerHTML = numeric
        ? "Old values: one number (<span class='mono'>3</span>), several (<span class='mono'>1 2 3</span>), a range with both ends included (<span class='mono'>18/24</span>, <span class='mono'>min/17</span>, <span class='mono'>60/max</span>) or <span class='mono'>missing</span>. New value <span class='mono'>.</span> makes it missing."
        : "Old values: answers separated by commas (<span class='mono'>Dhaka, Gazipur</span>), or <span class='mono'>missing</span>. New values can be numbers (then add labels) or text.";
      rules = [{ old: "", new: "", label: "" }];
      draw(); preview();
    };
    const opFor = () => ({ op: "recode", var: name, into: m.querySelector("input[name=r-into]:checked").value === "new" ? q("#r-new").value.trim() : "", rules: rules.filter((r) => r.old.trim() || r.new.trim()), else: q("#r-else").value, label: "" });
    function preview() { clearTimeout(timer); timer = setTimeout(runPreview, 220); }
    async function runPreview() {
      const my = ++seq, op = opFor();
      if (!op.rules.length) { q("#r-preview").innerHTML = `<div class="muted">Add a rule, e.g. old 1/2 → new 1 “Low”.</div>`; return; }
      try {
        const r = await api("/api/recode/preview", op);
        if (my !== seq) return;
        let i = 0;
        m.querySelectorAll(".rc-row").forEach((row) => {
          const rr = rules[+row.dataset.i];
          row.querySelector("[data-count]").textContent = (rr.old.trim() || rr.new.trim()) ? nf0.format(r.counts[i++] || 0) : "";
        });
        q("#r-preview").innerHTML = `<div class="pv-facts">${r.rest ? `${nf0.format(r.rest)} other value${r.rest === 1 ? "" : "s"} ${op.else === "copy" ? "keep their value" : "become missing"} · ` : ""}Result: <b>${nf0.format(r.summary.valid)}</b> values, <b>${nf0.format(r.summary.missing)}</b> missing</div>`
          + (r.summary.top ? `<div class="pv-top">${r.summary.top.map((t) => `<span class="pv-chip"><span class="mono">${esc(t.value)}</span>${t.label ? ` ${esc(t.label)}` : ""}<b>${nf0.format(t.n)}</b></span>`).join("")}</div>` : "");
      } catch (e) { if (my === seq) q("#r-preview").innerHTML = `<div class="pv-error">${esc(e.message)}</div>`; }
    }
    q("#r-var").onchange = (e) => setVar(e.target.value);
    m.querySelectorAll("input[name=r-into]").forEach((r) => r.onchange = () => { q("#r-new").disabled = r.value === "same" && r.checked; preview(); });
    q("#r-new").oninput = preview;
    q("#r-else").onchange = preview;
    q("#r-add").onclick = () => { rules.push({ old: "", new: "", label: "" }); draw(); m.querySelector(".rc-row:last-child [data-k=old]").focus(); };
    q("#r-each").onclick = async () => {
      try {
        const cb = await api(`/api/codebook/${encodeURIComponent(name)}`);
        const list = cb.codes || (cb.top || []).map((t) => ({ code: t.label, label: "" }));
        if (!list.length) return toast(cb.all_unique ? "Every row has a different value, so a rule for each value would not help." : "This variable has too many different values to list.", "notice");
        rules = list.slice(0, 60).map((c, i) => numeric ? { old: c.code, new: c.code, label: c.label || "" } : { old: c.code || c.label, new: String(i + 1), label: c.code || c.label });
        draw(); preview();
      } catch (e) { fail(e); }
    };
    q("#r-ok").onclick = async () => {
      try { await edit(opFor()); closeModal(); } catch (e) { q("#r-preview").innerHTML = `<div class="pv-error">${esc(e.message)}</div>`; }
    };
    setVar(name);
    setTimeout(() => m.querySelector(".rc-row [data-k=old]").focus(), 0);
  }, null, "xwide");
}

// ---------------------------------------------------------------- log of changes
async function renderLogPane() {
  const pane = $("#logpane");
  if (!pane) return;
  const show = !!S.ds && EDIT.logOpen;
  pane.hidden = !show;
  const sb = $("#status-log");
  if (sb) {
    const n = hist().n;
    sb.hidden = !S.ds || (!n && !EDIT.logOpen);
    sb.innerHTML = `${ICON.log}<span>${n ? plural(n, "change") : "No changes"}${hist().unsaved ? " · not saved" : ""}</span>`;
    sb.classList.toggle("unsaved", !!hist().unsaved);
  }
  if (!show) return;
  let entries = [];
  try { entries = (await api("/api/log")).entries; } catch (e) { /* closed meanwhile */ }
  const h = hist();
  pane.innerHTML = `
    <div class="pane-title">Log of changes <span class="count">(${entries.length})</span>
      <span class="right">
        <button class="icon-btn" id="lg-undo" title="Undo${h.undo ? ": " + esc(h.undo) : ""} (Ctrl+Z)" ${h.undo ? "" : "disabled"}>${ICON.undo}</button>
        <button class="icon-btn" id="lg-redo" title="Redo${h.redo ? ": " + esc(h.redo) : ""} (Ctrl+Y)" ${h.redo ? "" : "disabled"}>${ICON.redo}</button>
        <button class="btn btn-sm" id="lg-copy" ${entries.length ? "" : "disabled"}>Copy</button>
        <button class="btn btn-sm" id="lg-save" ${entries.length ? "" : "disabled"}>Save log…</button>
        <button class="icon-btn" id="lg-close" title="Close (Ctrl+L)">${ICON.x}</button></span></div>
    <div class="log-list" id="log-list">${entries.length ? entries.map((e, i) => `
      <div class="log-row"><span class="log-n">${i + 1}</span><span class="log-t">${esc(e.time.slice(11, 19))}</span><pre class="log-c">${esc(e.cmd)}</pre></div>`).join("")
      : `<div class="log-empty">No changes yet. Edit a cell (double-click), rename a variable, or make a new one with Data › New variable. Every change is written here.</div>`}</div>`;
  const list = $("#log-list");
  list.scrollTop = list.scrollHeight;
  $("#lg-undo").onclick = () => undoRedo("undo");
  $("#lg-redo").onclick = () => undoRedo("redo");
  $("#lg-close").onclick = () => run("log");
  $("#lg-copy").onclick = async () => {
    const t = (await api("/api/log")).text;
    try { await navigator.clipboard.writeText(t); toast("Log copied."); } catch (e) { fail(e); }
  };
  $("#lg-save").onclick = saveLog;
}

function dataBase() {
  return (S.ds.name || "data").split(" · ")[0].replace(/\.[^.]+$/, "").replace(/[\\/:*?"<>|]+/g, " ").trim() || "data";
}

async function saveLog() {
  if (!S.ds) return;
  const name = `${dataBase()} changes.log`;
  try {
    if (desktop()) {
      const path = await window.pywebview.api.save_path(name, "log", workFolder());
      if (!path) return;
      await api("/api/log/save", { path });
      toast(`Saved ${path.split(/[\\/]/).pop()}.`);
    } else {
      const r = await api("/api/log/save", { filename: name }, { raw: true });
      download(await r.blob(), name);
    }
  } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- saving the data
async function saveDataDialog() {
  if (!S.ds) return;
  let info;
  try { info = await api("/api/data/formats"); } catch (e) { return fail(e); }
  const orig = info.original;
  const order = ["dta", "sav", "xlsx", "csv"];
  let pick = orig || "xlsx";
  const n = hist().n;
  modal(dlg("Save data as", `
    <p>Saves the data as it is now in this window${n ? `, with your ${plural(n, "change")}` : ""}, to a new file. The file you opened stays as it was.</p>
    <div class="choice-list">${order.map((f) => `
      <label class="choice ${f === pick ? "on" : ""}"><input type="radio" name="sd-fmt" value="${f}" ${f === pick ? "checked" : ""}>
        <span>${esc(info.formats[f].name)}${f === orig ? ' <span class="tag-s">same as the opened file</span>' : ""}</span>
        <span class="muted sd-what">${{ dta: "variable and value labels kept", sav: "variable and value labels kept", xlsx: "a Variables sheet lists the labels", csv: "values only, no labels" }[f]}</span></label>`).join("")}
    </div>
    <label class="check" id="sd-lab-row"><input type="checkbox" id="sd-labels"> Write value labels instead of codes (e.g. Male instead of 1)</label>
    <label class="check"><input type="checkbox" id="sd-log" ${n ? "checked" : ""} ${n ? "" : "disabled"}> Also save the log of changes next to it (.log)</label>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="sd-ok">Save…</button>`),
  (m) => {
    const sync = () => {
      pick = m.querySelector("input[name=sd-fmt]:checked").value;
      m.querySelectorAll(".choice").forEach((c) => c.classList.toggle("on", c.contains(m.querySelector("input[name=sd-fmt]:checked"))));
      $("#sd-lab-row", m).hidden = !(pick === "xlsx" || pick === "csv");
    };
    m.querySelectorAll("input[name=sd-fmt]").forEach((r) => r.onchange = sync);
    sync();
    $("#sd-ok", m).onclick = async () => {
      const opts = { format: pick, labels_as_text: $("#sd-labels", m).checked && (pick === "xlsx" || pick === "csv"), with_log: $("#sd-log", m).checked };
      closeModal();
      await writeData(opts);
    };
  });
}

async function writeData(opts, path) {
  const ext = "." + opts.format;
  const suggested = `${dataBase()}${hist().n ? "_edited" : ""}${ext}`;
  try {
    if (desktop()) {
      path = path || await window.pywebview.api.save_path(suggested, opts.format, workFolder());
      if (!path) return;
      showSaving(true);
      const r = await api("/api/data/save", { ...opts, path });
      showSaving(false);
      if (r.confirm_overwrite) {
        return modal(dlg("Replace the original file?", `<p><span class="mono">${esc(path)}</span> is the file you opened. Saving here replaces it, and the data as it was before your changes is gone.</p><p>Choose another name to keep both.</p>`,
          `<button class="btn" data-close>Cancel</button><button class="btn btn-danger" id="ow-ok">Replace it</button>`),
        (m) => { $("#ow-ok", m).onclick = async () => { closeModal(); await writeData({ ...opts, overwrite: true }, path); }; });
      }
      S.ds = r.dataset; renderLogPane(); renderFileInfo();
      status(`Data saved: ${path}`);
      toast(`Saved ${path.split(/[\\/]/).pop()}${r.log ? " and its log" : ""}.`);
      (r.notes || []).forEach((t) => toast(t, "notice"));
    } else {
      const r = await api("/api/data/save", { ...opts, filename: suggested }, { raw: true });
      download(await r.blob(), suggested);
      if (opts.with_log) { const l = await api("/api/log/save", { filename: suggested.replace(/\.[^.]+$/, ".log") }, { raw: true }); download(await l.blob(), suggested.replace(/\.[^.]+$/, ".log")); }
      const notes = r.headers.get("X-Notes");
      if (notes) notes.split(" | ").forEach((t) => toast(t, "notice"));
      toast(`Saved ${suggested}.`);
    }
  } catch (e) { showSaving(false); fail(e); }
}

function showSaving(on) { status(on ? "Saving the data…" : "Ready"); document.body.classList.toggle("busy", on); }
