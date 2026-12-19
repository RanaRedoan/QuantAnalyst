/* QuantAnalyst window. Plain JavaScript, no build step. Talks to the local engine at /api/… */
"use strict";

// ---------------------------------------------------------------- state
const S = {
  info: null,            // /api/state
  ds: null,              // open dataset
  view: "data",
  search: "",
  selected: null,        // variable shown in the properties pane / highlighted in the grid
  checked: new Set(),    // variables ticked in the list (several at once)
  anchor: null,          // last ticked variable, for Shift+click ranges
  expanded: new Set(),   // multiple-response sets opened in the list
  labels: true,          // grid shows value labels instead of codes
  rows: [], cols: [],
  nested: false, showMissing: false,
  display: "both",       // both | n | pct
  pct: "c",              // c | r | t
  results: [],
  flags: {},             // row variable -> {table, reading, tests, chart}: what goes into the export
  cardOpts: {},          // row variable -> its own Show / Percent of / Missing / Columns; the bar above is the default
  building: false,
  testCache: {},         // "test|row|col" -> result
  chartOpen: {},         // row variable -> chart opened with its Chart button
  chartType: {},         // row variable -> chart type the user picked (bar, donut, …)
  models: [],            // regression results (Statistics › Regression), shown after the tables
  projectPath: "",       // where the open project was saved
  panes: { sidebar: true, drawer: true },
};

const PREF_DEFAULTS = { theme: "system", themeChosen: false, fs: 12, decimals: 1, charts: false, chartsExport: false, heat: true };
const PREFS = Object.assign({}, PREF_DEFAULTS, JSON.parse(localStorage.getItem("qa-prefs") || "{}"));
// The theme follows Windows (light or dark) until the user picks one; versions before 1.7.3 saved "light" without asking.
if (!PREFS.themeChosen) PREFS.theme = "system";

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const desktop = () => !!(window.pywebview && window.pywebview.api);
const rowH = () => Math.round(PREFS.fs * 1.85);

const ICON = {
  categorical: '<svg class="i" viewBox="0 0 24 24"><path d="M5 20V10M12 20V4M19 20v-7"/></svg>',
  numeric: '<svg class="i" viewBox="0 0 24 24"><path d="M9 4 7 20M17 4l-2 16M4 9h16M3 15h16"/></svg>',
  text: '<svg class="i" viewBox="0 0 24 24"><path d="M4 7V5h16v2M12 5v14M9 19h6"/></svg>',
  mr: '<svg class="i" viewBox="0 0 24 24"><path d="m4 7 2 2 3.5-3.5M4 15l2 2 3.5-3.5M13 8h7M13 16h7"/></svg>',
  date: '<svg class="i" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
  search: '<svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/></svg>',
  x: '<svg class="i" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  edit: '<svg class="i" viewBox="0 0 24 24"><path d="M5 19h4L19.5 8.5a2.1 2.1 0 0 0-3-3L6 16z"/></svg>',
  model: '<svg class="i" viewBox="0 0 24 24"><path d="M4 20h16M4 20V4"/><circle cx="8" cy="15" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="16" cy="10" r="1"/><path d="m6 17 13-10"/></svg>',
  play: '<svg class="i" viewBox="0 0 24 24"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
  upload: '<svg class="i" viewBox="0 0 24 24"><path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 14v3.5A2.5 2.5 0 0 0 7.5 20h9a2.5 2.5 0 0 0 2.5-2.5V14"/></svg>',
  excel: '<svg class="i" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9.5 12.5l5 5M14.5 12.5l-5 5"/></svg>',
  file: '<svg class="i" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M8.5 13h7M8.5 16.5h7"/></svg>',
  arrow: '<svg class="i" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  copy: '<svg class="i" viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="1.5"/><path d="M16 8V5.5A1.5 1.5 0 0 0 14.5 4h-9A1.5 1.5 0 0 0 4 5.5v9A1.5 1.5 0 0 0 5.5 16H8"/></svg>',
  check: '<svg class="i" viewBox="0 0 24 24"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>',
  caret: '<svg class="i" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg>',
  undo: '<svg class="i" viewBox="0 0 24 24"><path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/></svg>',
  redo: '<svg class="i" viewBox="0 0 24 24"><path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/></svg>',
  trash: '<svg class="i" viewBox="0 0 24 24"><path d="M5 7h14M10 7V5h4v2M7 7l1 12.5h8L17 7M10.5 11v5M13.5 11v5"/></svg>',
  log: '<svg class="i" viewBox="0 0 24 24"><path d="M8 6h11M8 12h11M8 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01"/></svg>',
  logo: '<svg viewBox="0 0 32 32"><rect x="1" y="1" width="30" height="30" rx="7" fill="currentColor"/><rect x="8.5" y="15" width="3.6" height="9" rx="1" fill="#fff"/><rect x="14.2" y="8" width="3.6" height="16" rx="1" fill="#fff" opacity=".92"/><rect x="19.9" y="12" width="3.6" height="12" rx="1" fill="#fff" opacity=".8"/></svg>',
};

// ---------------------------------------------------------------- engine calls
async function api(path, body, opts = {}) {
  const init = { method: body === undefined ? "GET" : "POST", headers: {} };
  if (body instanceof FormData) init.body = body;
  else if (body !== undefined) { init.body = JSON.stringify(body); init.headers["Content-Type"] = "application/json"; }
  const r = await fetch(path, init);
  if (opts.raw) {
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Something went wrong.");
    return r;
  }
  const data = await r.json().catch(() => ({ error: "The app did not answer properly." }));
  if (!r.ok || data.error) throw new Error(data.error || "Something went wrong.");
  return data;
}

function toast(msg, kind = "", action) {
  const el = document.createElement("div");
  el.className = "toast " + kind;
  el.innerHTML = `<span>${esc(msg)}</span>`;
  if (action) {
    const b = document.createElement("button");
    b.textContent = action.label;
    b.onclick = () => { action.run(); el.remove(); };
    el.appendChild(b);
  }
  $("#toasts").appendChild(el);
  setTimeout(() => el.remove(), kind === "error" || kind === "notice" ? Math.max(7000, msg.length * 70) : 4500);
}
const fail = (e) => toast(e.message || String(e), "error");
const status = (text) => { $("#status").textContent = text || "Ready"; };

// ---------------------------------------------------------------- formatting
const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
function fmtN(n) {
  if (n === null || n === undefined) return "–";
  return Number.isInteger(n) ? nf0.format(n) : nf1.format(n);
}
const fmtP = (p) => (p === null || p === undefined ? "–" : (PREFS.decimals === 2 ? nf2 : PREFS.decimals === 0 ? nf0 : nf1).format(p) + "%");
function fmtStat(v, key) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  if (key === "n") return fmtN(v);
  if (key === "r" || key === "rho") return v.toFixed(3);
  if (key === "pct") return v.toFixed(2) + "%";
  if (key === "p") return fmtPv(v);
  if (key === "b" || key === "or") return Math.abs(v) >= 1e4 ? nf0.format(v) : v.toFixed(3);
  return Math.abs(v) >= 1e6 ? nf0.format(v) : nf2.format(v);
}
const fmtPv = (p) => (p === null || p === undefined ? "–" : p < 0.001 ? "< 0.001" : p.toFixed(3));
const plural = (n, w) => `${nf0.format(n)} ${w}${n === 1 ? "" : "s"}`;

// ---------------------------------------------------------------- preferences
function savePrefs() { localStorage.setItem("qa-prefs", JSON.stringify(PREFS)); }
function applyPrefs() {
  const root = document.documentElement;
  const dark = PREFS.theme === "dark" || (PREFS.theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  root.dataset.theme = dark ? "dark" : "light";
  root.style.setProperty("--fs", PREFS.fs + "px");
  root.style.setProperty("--row-h", rowH() + "px");
}
function setPref(key, value) {
  PREFS[key] = value;
  if (key === "theme") PREFS.themeChosen = true;
  savePrefs(); applyPrefs();
  if (S.ds) render(); else renderWelcome();
  renderMenubar();
}
function fontStep(d) { setPref("fs", d === 0 ? PREF_DEFAULTS.fs : Math.min(16, Math.max(10, PREFS.fs + d))); status(`Text size ${PREFS.fs}px`); }

// ---------------------------------------------------------------- start
async function start() {
  applyPrefs();
  matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => PREFS.theme === "system" && applyPrefs());
  try {
    S.info = await api("/api/state");
    if (S.info.dataset) setDataset(S.info.dataset, false);
  } catch (e) { fail(e); }
  wireGlobal();
  renderMenubar();
  render();
  if (S.info?.startup_project) openProjectPath(S.info.startup_project);
  setTimeout(() => checkUpdate(false), 1200);
  // the app often stays open all day: look again every 30 minutes (the engine asks GitHub at most hourly)
  setInterval(() => { if (!UPDATE || !UPDATE.update) checkUpdate(false, true); }, 30 * 60 * 1000);
}

// ---------------------------------------------------------------- menu bar
const tick = (on) => `<span class="tick">${on ? ICON.check : ""}</span>`;
function menus() {
  const has = !!S.ds, tables = S.results.some((t) => t.kind !== "error");
  const anyChecked = S.checked.size > 0;
  return [
    { label: "File", items: [
      { label: "Open data or project…", key: "Ctrl+O", cmd: "open" },
      { label: "Open project…", cmd: "open-project" },
      { label: "Open sample data", cmd: "sample" },
      "-",
      { label: "Save project", key: "Ctrl+S", cmd: "save", off: !has },
      { label: "Save project as…", key: "Ctrl+Shift+S", cmd: "save-as", off: !has },
      "-",
      { label: "Save data as…", key: "Ctrl+Shift+D", cmd: "save-data", off: !has },
      { label: "Save log of changes…", cmd: "save-log", off: !has || !hist().n },
      "-",
      { label: "Export tables to Excel…", key: "Ctrl+E", cmd: "export", off: !tables },
      "-",
      { label: "Close data", cmd: "close", off: !has },
    ] },
    { label: "Edit", items: [
      { label: hist().undo ? `Undo: ${hist().undo}` : "Undo", key: "Ctrl+Z", cmd: "undo", off: !has || !hist().undo },
      { label: hist().redo ? `Redo: ${hist().redo}` : "Redo", key: "Ctrl+Y", cmd: "redo", off: !has || !hist().redo },
      "-",
      { label: "Copy all tables", key: "Ctrl+Shift+C", cmd: "copy", off: !tables },
      { label: "Clear all tables", cmd: "clear-tables", off: !S.rows.length && !S.cols.length },
      { label: "Clear ticked variables", cmd: "clear-checked", off: !anyChecked },
      "-",
      { label: "Preferences…", key: "Ctrl+,", cmd: "prefs" },
    ] },
    { label: "View", items: [
      { label: "Data editor", key: "Ctrl+1", cmd: "view-data", check: has && S.view === "data", off: !has },
      { label: "Tables & tests", key: "Ctrl+2", cmd: "view-analyze", check: has && S.view === "analyze", off: !has },
      "-",
      { label: "Show value labels", cmd: "labels", check: S.labels, off: !has },
      { label: "Log of changes", key: "Ctrl+L", cmd: "log", check: has && EDIT.logOpen, off: !has },
      "-",
      { head: "Theme" },
      { label: "Light", cmd: "theme-light", check: PREFS.theme === "light" },
      { label: "Dark", cmd: "theme-dark", check: PREFS.theme === "dark" },
      { label: "Same as Windows", cmd: "theme-system", check: PREFS.theme === "system" },
      "-",
      { label: "Larger text", key: "Ctrl+=", cmd: "font-up" },
      { label: "Smaller text", key: "Ctrl+-", cmd: "font-down" },
      { label: `Reset text size (${PREF_DEFAULTS.fs}px)`, key: "Ctrl+0", cmd: "font-reset" },
    ] },
    { label: "Data", items: [
      { label: "New variable (formula)…", key: "Ctrl+G", cmd: "compute", off: !has },
      { label: "New variable from conditions (if / else)…", cmd: "compute-cases", off: !has },
      { label: "Recode…", cmd: "recode", off: !has },
      "-",
      { label: "Rename and labels…", cmd: "edit-var", off: !has || !(S.selected || anyChecked) },
      { label: "Delete variables…", cmd: "delete-vars", off: !has || !(S.selected || anyChecked) },
      { label: "Delete rows…", cmd: "delete-rows", off: !has },
      "-",
      { label: "Define multiple response…", cmd: "mr", off: !has },
      { label: "Multiple response from answer codes…", cmd: "mr-split", off: !has },
      { label: "Manage multiple-response sets…", cmd: "mr-manage", off: !has || !(S.ds.mr_sets || []).length },
      "-",
      { label: "Weight…", cmd: "weight", off: !has },
      { label: "Variable properties", cmd: "details", off: !has || !(S.selected || anyChecked) },
    ] },
    { label: "Statistics", items: [
      { label: "Tables of ticked variables (rows)", cmd: "add-rows", off: !anyChecked },
      { label: "Split tables by ticked variables (columns)", cmd: "add-cols", off: !anyChecked },
      "-",
      { label: "Run suggested tests for all tables", cmd: "run-tests", off: !tables },
      { label: "Regression…", cmd: "regression", off: !has },
      "-",
      { label: "Show missing answers", cmd: "missing", check: S.showMissing, off: !has },
      { label: "Nest column variables", cmd: "nested", check: S.nested, off: S.cols.length < 2 },
    ] },
    { label: "Graphics", items: [
      { label: "Open all charts", cmd: "charts", check: PREFS.charts },
      { label: "Export new tables with their chart", cmd: "charts-export", check: PREFS.chartsExport },
      { label: "Highlight crosstab cells", cmd: "heat", check: PREFS.heat },
    ] },
    { label: "Window", items: [
      { label: "Variables pane", cmd: "pane-sidebar", check: S.panes.sidebar },
      { label: "Properties pane", cmd: "pane-drawer", check: S.panes.drawer },
      "-",
      { label: "Reset layout", cmd: "reset-layout" },
    ] },
    { label: "Help", items: [
      { label: "Quick guide", key: "F1", cmd: "guide" },
      { label: "Check for updates", cmd: "updates" },
      "-",
      { label: "Contact the developer", cmd: "contact" },
      { label: "About QuantAnalyst", cmd: "about" },
    ] },
  ];
}

let MENU_OPEN = -1;
function renderMenubar() {
  const bar = $("#menubar");
  bar.innerHTML = menus().map((m, i) => `<button class="mtop ${MENU_OPEN === i ? "open" : ""}" data-menu="${i}" role="menuitem">${esc(m.label)}</button>`).join("");
  bar.querySelectorAll(".mtop").forEach((b) => {
    b.onmousedown = (e) => { e.preventDefault(); MENU_OPEN === +b.dataset.menu ? closeMenu() : openMenu(+b.dataset.menu); };
    b.onmouseenter = () => { if (MENU_OPEN >= 0 && MENU_OPEN !== +b.dataset.menu) openMenu(+b.dataset.menu); };
  });
}
function openMenu(i) {
  closeMenu(true);
  MENU_OPEN = i;
  renderMenubar();
  const btn = $(`#menubar [data-menu="${i}"]`);
  const r = btn.getBoundingClientRect();
  const el = document.createElement("div");
  el.className = "menu"; el.id = "menu";
  el.style.left = r.left + "px"; el.style.top = r.bottom + 2 + "px";
  el.innerHTML = menus()[i].items.map((it) => {
    if (it === "-") return '<div class="sep"></div>';
    if (it.head) return `<div class="mhead">${esc(it.head)}</div>`;
    return `<button class="mi" data-cmd="${it.cmd}" ${it.off ? "disabled" : ""}>${tick(it.check)}<span>${esc(it.label)}</span>${it.key ? `<span class="key">${it.key}</span>` : ""}</button>`;
  }).join("");
  document.body.appendChild(el);
  el.querySelectorAll(".mi").forEach((b) => b.onclick = () => { closeMenu(); run(b.dataset.cmd); });
}
function closeMenu(keep) {
  $("#menu")?.remove();
  if (!keep) { MENU_OPEN = -1; renderMenubar(); }
}

// every menu item, toolbar button and shortcut goes through here
function run(cmd) {
  const C = {
    open: () => guardUnsaved(() => openFile("any")), "open-project": () => guardUnsaved(() => openFile("project")), sample: () => guardUnsaved(loadSample),
    save: () => saveProject(false), "save-as": () => saveProject(true), export: exportDialog, close: () => guardUnsaved(closeData),
    copy: () => copyTables(S.results.filter((t) => t.kind !== "error" && flagsOf(t).table)),
    "clear-tables": () => { S.rows = []; S.cols = []; S.models = []; S.results = []; rebuild(); },
    "clear-checked": () => { S.checked.clear(); renderSidebar(); },
    prefs: prefsDialog,
    "view-data": () => setView("data"), "view-analyze": () => { setView("analyze"); if (S.rows.length) rebuild(); },
    labels: () => { S.labels = !S.labels; render(); },
    "theme-light": () => setPref("theme", "light"), "theme-dark": () => setPref("theme", "dark"), "theme-system": () => setPref("theme", "system"),
    "font-up": () => fontStep(1), "font-down": () => fontStep(-1), "font-reset": () => fontStep(0),
    mr: () => mrDialog("dummies"), "mr-split": () => mrDialog("split"), "mr-manage": () => mrDialog("sets"),
    weight: () => { $("#weight-sel")?.focus(); $("#weight-sel")?.showPicker?.(); },
    details: () => { const n = S.selected || [...S.checked][0]; if (n) { S.panes.drawer = true; setView("data"); selectVar(n, true); } },
    "add-rows": () => addChecked("rows"), "add-cols": () => addChecked("cols"),
    "run-tests": runAllTests, regression: () => regressionDialog(),
    missing: () => { S.showMissing = !S.showMissing; rebuild(); },
    nested: () => { S.nested = !S.nested; rebuild(); },
    charts: () => setPref("charts", !PREFS.charts), "charts-export": () => setPref("chartsExport", !PREFS.chartsExport),
    heat: () => setPref("heat", !PREFS.heat),
    "pane-sidebar": () => { S.panes.sidebar = !S.panes.sidebar; render(); },
    "pane-drawer": () => { S.panes.drawer = !S.panes.drawer; render(); },
    "reset-layout": resetLayout,
    guide: guideDialog, updates: () => checkUpdate(true), contact: contact, about: aboutDialog,
    ...editCommands(),
  };
  const f = C[cmd];
  if (f) Promise.resolve(f()).catch(fail);
  renderMenubar();
}

// ---------------------------------------------------------------- updates
let UPDATE = null;
async function checkUpdate(force, quiet) {
  try {
    UPDATE = await api("/api/update/check" + (force ? "?force=1" : ""));
  } catch (e) { if (force) fail(e); return; }
  // shown in the toolbar and the status bar, and as a box every time the app opens
  for (const btn of [$("#update-btn"), $("#status-update")]) {
    btn.hidden = !UPDATE.update;
    btn.onclick = updateDialog;
  }
  if (UPDATE.update) $("#status-update span").textContent = `Update available: ${UPDATE.version}`;
  if (UPDATE.update && !quiet && !document.querySelector(".modal")) updateDialog();
  else if (UPDATE.update && quiet) toast(`QuantAnalyst ${UPDATE.version} is available.`, "notice", { label: "See what's new", run: updateDialog });
  else if (force && !UPDATE.update) toast(`You have the latest version (${UPDATE.current}).`);
}

function updateDialog() {
  const u = UPDATE;
  if (!u || !u.update) return;
  const notes = (u.notes || []).length ? `<ul class="update-notes">${u.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "";
  modal(dlg(`QuantAnalyst ${esc(u.version)} is available`, `
    <p>You have version ${esc(u.current)}. ${u.can_install ? "Updating takes about a minute. The app closes and opens again by itself; your data files are not touched." : "Download the new installer from the release page and run it."}</p>
    ${notes ? `<div class="field"><label>What's new</label><div class="notes-box">${notes}</div></div>` : ""}
    <div id="update-progress" hidden><div class="progress"><div id="update-bar"></div></div><p class="muted" id="update-text" style="margin:8px 0 0"></p></div>`,
  `<span id="update-actions" style="display:flex;gap:6px"><button class="btn" id="update-later">Later</button>
      ${u.can_install ? `<button class="btn btn-primary" id="update-now">Update now</button>`
        : `<button class="btn btn-primary" id="update-page">Open download page</button>`}</span>`),
  (m) => {
    $("#update-later", m).onclick = () => closeModal(); // asks again next time the app opens
    $("#update-page", m) && ($("#update-page", m).onclick = () => { openUrl(u.url); closeModal(); });
    $("#update-now", m) && ($("#update-now", m).onclick = () => runUpdate(m));
  });
}

async function runUpdate(m) {
  $("#update-actions", m).hidden = true;
  $("#update-progress", m).hidden = false;
  const text = $("#update-text", m), bar = $("#update-bar", m);
  try {
    let st = await api("/api/update/start", {});
    while (st.state === "downloading") {
      bar.style.width = (st.percent || 2) + "%";
      text.textContent = `Downloading the update… ${st.percent || 0}%`;
      await new Promise((r) => setTimeout(r, 500));
      st = await api("/api/update/status");
    }
    if (st.state !== "ready") throw new Error(st.error || "The download did not finish.");
    bar.style.width = "100%";
    text.textContent = "Installing. QuantAnalyst will close and open again in a moment…";
    const res = await api("/api/update/install", {});
    if (!res.ok) throw new Error(res.error || "The update could not start.");
  } catch (e) {
    text.textContent = "";
    $("#update-progress", m).hidden = true;
    $("#update-actions", m).hidden = false;
    fail(e);
  }
}

function openUrl(url) { if (desktop()) window.pywebview.api.open_url(url); else window.open(url, "_blank"); }
function contact() { openUrl("mailto:redoanhossain630@gmail.com"); }

// ---------------------------------------------------------------- panes
function wireResizers() {
  const root = document.documentElement;
  const saved = JSON.parse(localStorage.getItem("qa-sizes") || "{}");
  if (saved.sidebar) root.style.setProperty("--sidebar", saved.sidebar + "px");
  if (saved.drawer) root.style.setProperty("--drawer", saved.drawer + "px");
  document.querySelectorAll(".resizer").forEach((h) => {
    h.onmousedown = (e) => {
      e.preventDefault();
      const which = h.dataset.resize;
      const startX = e.clientX;
      const start = parseFloat(getComputedStyle(root).getPropertyValue("--" + which));
      h.classList.add("dragging");
      document.body.classList.add("resizing");
      const move = (ev) => {
        const dx = ev.clientX - startX;
        const w = which === "sidebar" ? Math.min(620, Math.max(200, start + dx)) : Math.min(640, Math.max(240, start - dx));
        root.style.setProperty("--" + which, w + "px");
        if (S.view === "data") drawGrid();
      };
      const up = () => {
        document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up);
        h.classList.remove("dragging"); document.body.classList.remove("resizing");
        const sizes = JSON.parse(localStorage.getItem("qa-sizes") || "{}");
        sizes[which] = parseFloat(getComputedStyle(root).getPropertyValue("--" + which));
        localStorage.setItem("qa-sizes", JSON.stringify(sizes));
      };
      document.addEventListener("mousemove", move); document.addEventListener("mouseup", up);
    };
    h.ondblclick = () => {
      root.style.removeProperty("--" + h.dataset.resize);
      const sizes = JSON.parse(localStorage.getItem("qa-sizes") || "{}"); delete sizes[h.dataset.resize];
      localStorage.setItem("qa-sizes", JSON.stringify(sizes));
      if (S.view === "data") drawGrid();
    };
  });
}

function resetLayout() {
  localStorage.removeItem("qa-sizes");
  document.documentElement.style.removeProperty("--sidebar");
  document.documentElement.style.removeProperty("--drawer");
  S.panes = { sidebar: true, drawer: true };
  render();
}

function wireGlobal() {
  wireResizers();
  $("#footer-version").textContent = `Version ${S.info?.version || ""}`;
  $("#dev-link").onclick = (e) => { if (desktop()) { e.preventDefault(); contact(); } };
  $("#toolbar").addEventListener("click", (e) => { const b = e.target.closest("[data-cmd]"); if (b && !b.disabled) run(b.dataset.cmd); });
  $("#status-log").onclick = () => run("log");
  $("#file-input").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) upload(f); };
  document.addEventListener("mousedown", (e) => {
    if (MENU_OPEN >= 0 && !e.composedPath().some((el) => el.id === "menu" || el.id === "menubar")) closeMenu();
  });
  window.addEventListener("blur", () => MENU_OPEN >= 0 && closeMenu());
  window.addEventListener("resize", () => MENU_OPEN >= 0 && closeMenu());
  document.addEventListener("keydown", (e) => {
    if (editKeys(e)) return;
    const ctrl = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    const keys = {
      o: "open", s: e.shiftKey ? "save-as" : "save", e: "export", 1: "view-data", 2: "view-analyze",
      "=": "font-up", "+": "font-up", "-": "font-down", 0: "font-reset", ",": "prefs",
    };
    if (ctrl && e.shiftKey && k === "c" && S.view === "analyze") { e.preventDefault(); return run("copy"); }
    if (ctrl && keys[k] !== undefined && !(e.shiftKey && k !== "s")) {
      if (!S.ds && !["o", "=", "+", "-", "0", ","].includes(k)) return;
      e.preventDefault(); return run(keys[k]);
    }
    if (e.key === "F1") { e.preventDefault(); return run("guide"); }
    if (e.key === "Escape") { if ($("#ctx")) $("#ctx").remove(); else if (MENU_OPEN >= 0) closeMenu(); else if ($(".modal-back")) closeModal(true); else if (EDIT.selRows.size) { EDIT.selRows.clear(); drawGrid(); status(); } }
  });
  // drop a file anywhere
  let depth = 0;
  const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragenter", (e) => { if (hasFiles(e)) { depth++; $("#drop-overlay").hidden = false; } });
  window.addEventListener("dragleave", (e) => { if (hasFiles(e) && --depth <= 0) { depth = 0; $("#drop-overlay").hidden = true; } });
  window.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
  window.addEventListener("drop", (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); depth = 0; $("#drop-overlay").hidden = true;
    const f = e.dataTransfer.files[0];
    if (f) upload(f);
  });
  // chart tooltips
  document.addEventListener("mousemove", (e) => {
    const m = e.target.closest?.("[data-tip]");
    const tip = $("#tip");
    if (!m) { tip.hidden = true; return; }
    tip.innerHTML = m.dataset.tip;
    tip.hidden = false;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    // above the pointer and to its left: legends and value labels sit to the right of the marks
    tip.style.left = Math.max(8, Math.min(window.innerWidth - w - 8, e.clientX - w + 10)) + "px";
    tip.style.top = (e.clientY - h - 12 > 8 ? e.clientY - h - 12 : e.clientY + 18) + "px";
  });
}

// ---------------------------------------------------------------- opening data and projects
let PENDING_PROJECT = null; // a project waiting for its data file

async function openFile(kind = "any") {
  if (desktop()) {
    try {
      const path = await window.pywebview.api.open_file(kind === "project" ? "project" : "data", workFolder());
      if (!path) return;
      rememberFolder(path);
      if (path.toLowerCase().endsWith(".qap")) return openProjectPath(path);
      await opened(api("/api/open", { path }), path.split(/[\\/]/).pop());
    } catch (e) { fail(e); }
    return;
  }
  const exts = kind === "project" ? [".qap"] : kind === "data" ? (S.info?.extensions || []) : [...(S.info?.extensions || []), ".qap"];
  $("#file-input").accept = exts.join(",");
  $("#file-input").click();
}

async function upload(file) {
  if (file.name.toLowerCase().endsWith(".qap")) {
    const fd = new FormData(); fd.append("file", file);
    showBusy(`Opening ${file.name}…`);
    try { await projectOpened(await api("/api/project/read", fd), ""); } catch (e) { fail(e); render(); }
    return;
  }
  const fd = new FormData();
  fd.append("file", file);
  await opened(api("/api/upload", fd), file.name);
}

async function opened(promise, name) {
  showBusy(`Opening ${name}…`);
  try {
    const res = await promise;
    if (res.choose_sheet) return chooseSheet(res);
    if (PENDING_PROJECT) {
      const proj = PENDING_PROJECT; PENDING_PROJECT = null;
      const applied = await api("/api/project/apply", { project: proj });
      setDataset(applied.dataset, true, true);
      await restoreUi(proj, applied.warnings);
      return offerRecovery(applied);
    }
    S.projectPath = "";
    setDataset(res.dataset, true);
    offerRecovery(res);
  } catch (e) { fail(e); render(); }
}

async function openProjectPath(path) {
  showBusy(`Opening ${path.split(/[\\/]/).pop()}…`);
  try { await projectOpened(await api("/api/project/read", { path }), path); } catch (e) { fail(e); render(); }
}

async function projectOpened(res, path) {
  if (res.missing_data) {
    render();
    const proj = res.project;
    modal(dlg("Where is the data file?", `
      <p>This project uses <b>${esc(res.missing_data)}</b>, but it is no longer where it was saved${proj.data?.path ? ` (<span class="mono">${esc(proj.data.path)}</span>)` : ""}.</p>
      <p>Open the data file from its new place. Your tables, multiple-response sets, weight and settings are then put back.</p>`,
    `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="locate">Find the data file…</button>`),
    (m) => { $("#locate", m).onclick = () => { closeModal(); PENDING_PROJECT = proj; S.projectPath = path; openFile("data"); }; });
    return;
  }
  S.projectPath = path;
  rememberFolder(path);
  setDataset(res.dataset, true, true);
  await restoreUi(res.project, res.warnings);
  offerRecovery(res);
}

async function restoreUi(proj, warnings) {
  const ui = proj.ui || {};
  const known = (n) => !!varByName(n) || !!mrByName(n);
  Object.assign(S, {
    rows: (ui.rows || []).filter(known), cols: (ui.cols || []).filter(known),
    nested: !!ui.nested, showMissing: !!ui.showMissing, display: ui.display || "both", pct: ui.pct || "c",
    labels: ui.labels !== false, flags: ui.flags || {}, cardOpts: cleanCardOpts(ui.cardOpts, known), chartOpen: ui.charts || {}, chartType: ui.chartType || {}, view: ui.view === "analyze" ? "analyze" : "data",
  });
  for (const t of ui.tests || []) {
    try {
      const res = (await api("/api/test", t)).result;
      res._key = testKey(t); res._spec = t;
      S.testCache[res._key] = res;
    } catch (e) { /* a test that no longer fits the data is simply left out */ }
  }
  S.models = [];
  for (const spec of ui.models || []) {
    try { S.models.push((await api("/api/regression", spec)).result); } catch (e) { /* no longer fits the data */ }
  }
  toast(`Opened project: ${S.ds.name}${S.rows.length ? `, ${plural(S.rows.length, "table")}` : ""}.`);
  (warnings || []).forEach((w) => toast(w, "notice"));
  render(); renderMenubar();
  if (S.view === "analyze" && (S.rows.length || S.models.length)) rebuild();
}

function uiState() {
  return {
    view: S.view, rows: S.rows, cols: S.cols, nested: S.nested, showMissing: S.showMissing,
    display: S.display, pct: S.pct, labels: S.labels, flags: S.flags, cardOpts: S.cardOpts, charts: S.chartOpen, chartType: S.chartType,
    tests: Object.values(S.testCache).map((r) => r._spec).filter(Boolean),
    models: S.models.map((m) => m.spec),
  };
}

async function saveProject(as) {
  if (!S.ds) return;
  const base = (S.ds.name || "data").split(" · ")[0].replace(/\.[^.]+$/, "").replace(/[\\/:*?"<>|]+/g, " ").trim();
  try {
    if (desktop()) {
      let path = !as && S.projectPath;
      if (!path) path = await window.pywebview.api.save_path(`${base}.qap`, "qap", workFolder());
      if (!path) return;
      const saved = await api("/api/project/save", { path, ui: uiState() });
      if (saved.dataset) { S.ds = saved.dataset; renderLogPane(); }
      S.projectPath = path;
      status(`Project saved: ${path}`);
      toast(`Saved ${path.split(/[\\/]/).pop()}. Open it later to carry on from here.`);
    } else {
      const r = await api("/api/project/save", { ui: uiState(), filename: `${base}.qap` }, { raw: true });
      download(await r.blob(), `${base}.qap`);
      S.ds.history.unsaved = false; renderLogPane();
      toast(`Saved ${base}.qap. Open it later to carry on from here.`);
    }
    renderFileInfo();
  } catch (e) { fail(e); }
}

function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 4000);
}

async function loadSample() {
  showBusy("Opening the sample data…");
  S.projectPath = "";
  try { const res = await api("/api/sample", {}); setDataset(res.dataset, true); offerRecovery(res); } catch (e) { fail(e); render(); }
}

async function closeData() {
  try { await api("/api/close", {}); } catch (e) { /* closing never fails for the user */ }
  S.ds = null; S.projectPath = ""; S.results = []; S.rows = []; S.cols = [];
  setTitle("");
  render(); renderMenubar();
}

function setDataset(ds, fresh, quiet) {
  S.ds = ds;
  if (fresh) {
    Object.assign(S, { rows: [], cols: [], results: [], selected: null, search: "", testCache: {}, view: "data", flags: {}, cardOpts: {}, chartOpen: {}, chartType: {}, cbVar: null });
    S.checked = new Set(); S.expanded = new Set(); S.anchor = null;
    gridCache.clear();
    if (!quiet) toast(`Opened ${ds.name}: ${plural(ds.n_rows, "row")}, ${plural(ds.n_cols, "variable")}.`);
    status(`Opened ${ds.name}`);
  }
  setTitle(ds.name);
  render(); renderMenubar();
}

function setTitle(name) {
  const t = name ? `${name} — QuantAnalyst` : "QuantAnalyst";
  document.title = t;
  if (desktop() && window.pywebview.api.set_title) window.pywebview.api.set_title(t).catch?.(() => {});
}

function showBusy(text) {
  $("#main").innerHTML = `<div class="loading"><span class="spinner"></span>${esc(text)}</div>`;
}

function chooseSheet(res) {
  let pick = res.choose_sheet[0];
  modal(dlg("Which sheet?", `
    <p>${esc(res.name)} has ${res.choose_sheet.length} sheets. Choose the one that holds your data.</p>
    <div class="choice-list">${res.choose_sheet.map((s, i) => `
      <label class="choice ${i === 0 ? "on" : ""}"><input type="radio" name="sheet" value="${esc(s)}" ${i === 0 ? "checked" : ""}><span>${esc(s)}</span></label>`).join("")}
    </div>`, `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="sheet-ok">Open sheet</button>`),
  (m) => {
    m.querySelectorAll("input[name=sheet]").forEach((inp) => inp.onchange = () => {
      pick = inp.value;
      m.querySelectorAll(".choice").forEach((c) => c.classList.toggle("on", c.contains(inp)));
    });
    $("#sheet-ok", m).onclick = () => { closeModal(); opened(api("/api/open", { token: res.token, sheet: pick }), res.name); };
  }, () => { PENDING_PROJECT = null; render(); });
}

// ---------------------------------------------------------------- layout
function setView(v) { S.view = v; render(); renderMenubar(); }

function renderFileInfo() {
  const has = !!S.ds;
  $("#file-info").innerHTML = has ? `${ICON.file}
    <span class="file-name" title="${esc(S.projectPath || S.ds.path || S.ds.name)}">${esc(S.projectPath ? S.projectPath.split(/[\\/]/).pop() : S.ds.name)}</span>
    <span class="file-meta">${S.projectPath ? esc(S.ds.name) + " · " : ""}${nf0.format(S.ds.n_rows)} obs · ${nf0.format(S.ds.n_cols)} vars</span>` : "";
  $("#file-sep").hidden = !has;
}

function render() {
  const has = !!S.ds;
  renderFileInfo();
  $("#open-label").textContent = has ? "Open" : "Open data";
  $("#toolbar [data-cmd=open]").classList.toggle("tb-hl", !has);
  document.querySelectorAll("#toolbar [data-needs]").forEach((b) => {
    const nd = b.dataset.needs;
    b.disabled = nd === "ds" ? !has : nd === "undo" ? !has || !hist().undo : nd === "redo" ? !has || !hist().redo
      : !S.results.some((t) => t.kind !== "error" && flagsOf(t).table);
    if (nd === "undo" || nd === "redo") b.title = `${nd === "undo" ? "Undo" : "Redo"}${has && hist()[nd] ? ": " + hist()[nd] : ""} (Ctrl+${nd === "undo" ? "Z" : "Y"})`;
  });
  document.querySelectorAll("#toolbar [data-cmd=view-data]").forEach((b) => b.classList.toggle("on", has && S.view === "data"));
  document.querySelectorAll("#toolbar [data-cmd=view-analyze]").forEach((b) => b.classList.toggle("on", has && S.view === "analyze"));
  document.querySelectorAll("#toolbar [data-cmd=charts]").forEach((b) => { b.classList.toggle("on", PREFS.charts); b.title = PREFS.charts ? "Close all charts" : "Open all charts"; });
  $("#sidebar").hidden = !S.panes.sidebar;
  $("#rs-sidebar").hidden = !S.panes.sidebar;
  $("#weight-box").hidden = !has;
  renderLogPane();
  if (!has) { $("#drawer").hidden = true; $("#rs-drawer").hidden = true; return renderWelcome(); }
  renderWeight();
  renderSidebar();
  if (S.view === "data") renderData(); else renderAnalyze();
  renderDrawer();
}

// No data yet: the normal window, empty, with opening a file as the one thing to do
function renderWelcome() {
  const fmts = S.info ? Object.keys(S.info.formats) : [];
  const sb = $("#sidebar");
  delete sb.dataset.ready;
  sb.classList.remove("no-labels");
  sb.innerHTML = `
    <div class="pane-title">Variables <span class="count">(0)</span></div>
    <div class="side-tools"><div class="search">${ICON.search}<input placeholder="Filter by name or label" disabled></div></div>
    <div class="vhead is-empty"><input type="checkbox" disabled><span></span><span class="vh-name">Name</span><span class="vh-label">Label</span><span></span></div>
    <div class="var-list"><div class="var-empty">No dataset open.<br>Variables will be listed here.</div></div>`;
  $("#main").innerHTML = `
  <div class="analyze empty-start">
    <section class="builder" aria-hidden="true">
      <div class="zones">
        <div class="zone"><div class="zone-head"><b>Rows</b><span class="help">one table for each</span></div>
          <div class="chips"><div class="zone-empty">Open a data file, then click variables in the list to make tables.</div></div></div>
        <div class="zone"><div class="zone-head"><b>Columns</b><span class="help">split the tables by</span></div>
          <div class="chips"><div class="zone-empty">Optional.</div></div></div>
      </div>
      <div class="options">
        <span class="opt">Show <span class="segmented"><button class="on" disabled>N and %</button><button disabled>N</button><button disabled>%</button></span></span>
        <span class="spacer"></span>
        <button class="btn btn-primary" disabled>${ICON.excel}<span>Export to Excel</span></button>
      </div>
    </section>
    <div class="start-wrap"><div class="start-card" id="dropzone">
      <div class="big-icon">${ICON.upload}</div>
      <h2>Open a data file to start</h2>
      <p>Or drop it anywhere in this window.</p>
      <div class="start-actions">
        <button class="btn btn-primary btn-lg" id="welcome-open">Open data…<kbd>Ctrl+O</kbd></button>
        <button class="btn btn-lg" id="welcome-project">Open project</button>
      </div>
      <div class="start-foot">${fmts.map(esc).join(" · ")}</div>
    </div></div>
  </div>`;
  $("#welcome-open").onclick = () => openFile("any");
  $("#welcome-project").onclick = () => openFile("project");
  const dz = $("#dropzone");
  dz.ondragover = () => dz.classList.add("over");
  dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = () => dz.classList.remove("over");
}

function renderWeight() {
  const nums = S.ds.variables.filter((v) => v.kind === "numeric");
  $("#weight-box").innerHTML = `
    <span title="A weight makes some rows count more than others. Leave this as “No weight” if you are not sure.">Weight</span>
    <select class="select" id="weight-sel">
      <option value="">No weight</option>
      ${nums.map((v) => `<option value="${esc(v.name)}" ${S.ds.weight === v.name ? "selected" : ""}>${esc(v.name)}${v.label ? " · " + esc(v.label) : ""}</option>`).join("")}
    </select>`;
  $("#weight-sel").onchange = async (e) => {
    try {
      S.ds = (await api("/api/weight", { name: e.target.value || null })).dataset;
      S.testCache = {};
      toast(e.target.value ? `Tables are now weighted by ${e.target.value}.` : "Weighting turned off.");
      if (S.view === "analyze") rebuild(); else render();
    } catch (err) { fail(err); render(); }
  };
}

// ---------------------------------------------------------------- variables pane
function varByName(n) { return S.ds.variables.find((v) => v.name === n); }
function mrByName(n) { return (S.ds.mr_sets || []).find((m) => m.name === n); }
const isMR = (n) => typeof n === "string" && n.startsWith("$") && !!mrByName(n);
function titleOf(n) { const m = mrByName(n); if (m) return m.title; const v = varByName(n); return v ? v.title : n; }

function renderSidebar() {
  const sb = $("#sidebar");
  if (!sb.dataset.ready) {
    sb.innerHTML = `
      <div class="pane-title">Variables <span class="count" id="var-count"></span>
        <span class="right"><button class="icon-btn" data-cmd="mr" title="Define a multiple-response question">${ICON.mr}</button></span></div>
      <div class="side-tools"><div class="search">${ICON.search}<input id="var-search" placeholder="Filter by name or label" autocomplete="off" spellcheck="false"></div></div>
      <div class="vhead"><input type="checkbox" id="check-all" title="Tick all variables shown"><span></span><span class="vh-name">Name<span class="col-grip" title="Drag to make the Name column wider or narrower · double-click to reset"></span></span><span class="vh-label">Label</span><span></span></div>
      <div class="var-list" id="var-list"></div>
      <div class="selbar" id="selbar" hidden></div>
      <div class="side-hint" id="side-hint"></div>`;
    sb.dataset.ready = "1";
    $("#var-search").oninput = (e) => { S.search = e.target.value; renderVarList(); };
    $("#check-all").onchange = (e) => {
      const names = sidebarItems().items.map((it) => (it.type === "mr" ? it.m.name : it.v.name));
      names.forEach((n) => (e.target.checked ? S.checked.add(n) : S.checked.delete(n)));
      renderVarList();
    };
    sb.querySelector(".pane-title [data-cmd]").onclick = (e) => run(e.currentTarget.dataset.cmd);
    nameColumnGrip(sb);
  }
  // Excel and CSV headers are the questions themselves: without separate labels the Name column takes the whole width
  sb.classList.toggle("no-labels", !hasLabels());
  $("#var-search").value = S.search;
  $("#side-hint").textContent = S.view === "analyze"
    ? "Click: table · Ctrl/Shift+click or tick: select several"
    : "Click: properties · Double-click: table · Tick: select several";
  renderVarList();
}

function hasLabels() {
  return S.ds.variables.some((v) => v.label && v.label.trim() && v.label.trim() !== v.name);
}

function nameColumnGrip(sb) {
  const grip = sb.querySelector(".col-grip");
  const apply = () => { if (PREFS.nameW) sb.style.setProperty("--name-w", PREFS.nameW + "px"); else sb.style.removeProperty("--name-w"); };
  apply();
  grip.ondblclick = () => { PREFS.nameW = 0; savePrefs(); apply(); };
  grip.onmousedown = (e) => {
    e.preventDefault(); e.stopPropagation();
    const head = sb.querySelector(".vh-name"), x0 = e.clientX, w0 = head.getBoundingClientRect().width;
    const max = () => Math.max(80, sb.getBoundingClientRect().width - 90);
    document.body.classList.add("resizing"); grip.classList.add("dragging");
    const move = (ev) => { PREFS.nameW = Math.round(Math.min(max(), Math.max(50, w0 + ev.clientX - x0))); apply(); };
    const up = () => {
      document.removeEventListener("mousemove", move); document.removeEventListener("mouseup", up);
      document.body.classList.remove("resizing"); grip.classList.remove("dragging"); savePrefs();
    };
    document.addEventListener("mousemove", move); document.addEventListener("mouseup", up);
  };
}

function sidebarItems() {
  // variables in file order, with each multiple-response set placed before its first option
  const q = S.search.trim().toLowerCase();
  const match = (v) => !q || v.name.toLowerCase().includes(q) || v.label.toLowerCase().includes(q);
  const memberOf = {};
  const setVars = (m) => (m.source ? [m.source] : m.parent ? [m.parent] : []).concat(m.members);
  for (const m of S.ds.mr_sets || []) setVars(m).forEach((x) => { memberOf[x] = m; });
  const items = [], placed = new Set();
  let shown = 0;
  for (const v of S.ds.variables) {
    const m = memberOf[v.name];
    if (m && !placed.has(m.name)) {
      placed.add(m.name);
      const hitMembers = setVars(m).map(varByName).filter(match);
      const hitSet = !q || m.title.toLowerCase().includes(q) || m.name.toLowerCase().includes(q);
      if (hitSet || hitMembers.length) {
        items.push({ type: "mr", m });
        const open = S.expanded.has(m.name) || (q && hitMembers.length);
        if (open) (hitSet && !hitMembers.length ? setVars(m).map(varByName) : hitMembers).forEach((x) => { items.push({ type: "var", v: x, child: true, set: m.name, source: x.name === (m.source || m.parent) }); shown++; });
      }
    }
    if (m) continue;
    if (match(v)) { items.push({ type: "var", v }); shown++; }
  }
  return { items, shown, q };
}

let LIST_ORDER = [];
function renderVarList() {
  const { items, shown, q } = sidebarItems();
  $("#var-count").textContent = q ? `${shown} of ${S.ds.n_cols}` : `(${S.ds.n_cols})`;
  const list = $("#var-list");
  LIST_ORDER = items.map((it) => (it.type === "mr" ? it.m.name : it.v.name));
  const allTicked = LIST_ORDER.length && LIST_ORDER.every((n) => S.checked.has(n));
  $("#check-all").checked = !!allTicked;
  $("#check-all").indeterminate = !allTicked && LIST_ORDER.some((n) => S.checked.has(n));
  if (!items.length) { list.innerHTML = `<div class="empty-list">No variable matches “${esc(S.search)}”.</div>`; renderSelbar(); return; }
  const analyze = S.view === "analyze", noLabels = !hasLabels();
  list.innerHTML = items.map((it) => {
    if (it.type === "mr") {
      const m = it.m, inRows = S.rows.includes(m.name), open = S.expanded.has(m.name) || !!q;
      const on = S.checked.has(m.name);
      return `
      <div class="vrow mr ${inRows && analyze ? "active" : ""} ${on ? "checked" : ""}" tabindex="0" draggable="true" data-var="${esc(m.name)}" title="${esc(m.title)} · multiple response, ${m.n_options} options${m.kind === "split" ? " (from " + esc(m.source) + ")" : ""}">
        <input type="checkbox" data-tick ${on ? "checked" : ""}>
        <span class="vicon k-mr">${ICON.mr}</span>
        <span class="vn"><button class="caret ${open ? "open" : ""}" data-act="expand" title="${open ? "Hide" : "Show"} the options">${ICON.caret}</button>${esc(noLabels ? m.title : m.name)}</span>
        <span class="vl">${esc(m.title)}</span>
        <span class="tags">${analyze && inRows ? '<span class="vbadge">Row</span>' : ""}
          ${analyze ? `<button class="vact ${inRows ? "on" : ""}" data-act="row" title="One table with all the options">Row</button>` : ""}
          <button class="vact" data-act="ungroup" title="Stop treating these as one question">Ungroup</button></span>
      </div>`;
    }
    const v = it.v;
    const inRows = S.rows.includes(v.name), inCols = S.cols.includes(v.name), on = S.checked.has(v.name);
    const active = analyze ? inRows || inCols : S.selected === v.name;
    const badge = analyze ? (inRows ? '<span class="vbadge">Row</span>' : inCols ? '<span class="vbadge col">Col</span>' : "") : "";
    return `
    <div class="vrow ${it.child ? "child" : ""} ${active ? "active" : ""} ${on ? "checked" : ""}" tabindex="0" draggable="true" data-var="${esc(v.name)}" ${it.source && analyze ? `data-set="${esc(it.set)}"` : ""} title="${esc(v.name)}${v.label ? ": " + esc(v.label) : ""} · ${it.source ? "the answers as one text (e.g. “1 3 5”)" : esc(v.kind_name)}${v.binary ? " · option variable (1/0 or Yes/No)" : ""}">
      <input type="checkbox" data-tick ${on ? "checked" : ""}>
      <span class="vicon k-${v.kind}">${ICON[v.kind]}</span>
      <span class="vn">${esc(v.name)}</span>
      <span class="vl">${esc(v.label || (it.source ? "all answers" : ""))}</span>
      <span class="tags">${badge}${analyze ? `
        <button class="vact ${inRows ? "on" : ""}" data-act="row" title="Show a table for this question">Row</button>
        <button class="vact ${inCols ? "on" : ""}" data-act="col" title="Split other tables by this">Col</button>` : ""}</span>
    </div>`;
  }).join("");
  list.querySelectorAll(".vrow").forEach((el) => {
    const own = el.dataset.var, name = el.dataset.set || own;
    el.onclick = (e) => {
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (e.target.matches("[data-tick]") || e.ctrlKey || e.metaKey || e.shiftKey) {
        if (!e.target.matches("[data-tick]")) e.preventDefault();
        return tickVar(own, e.shiftKey, e.target.matches("[data-tick]") ? e.target.checked : undefined);
      }
      if (act === "expand" || (isMR(name) && S.view !== "analyze" && act !== "ungroup")) {
        S.expanded.has(name) ? S.expanded.delete(name) : S.expanded.add(name);
        return renderVarList();
      }
      if (act === "ungroup") return ungroupMR(name);
      if (S.view === "analyze") {
        if (act === "col") toggleIn("cols", name);
        else toggleIn("rows", name);
      } else selectVar(name);
    };
    el.ondblclick = (e) => {
      if (S.view !== "data" || e.target.closest("[data-act], [data-tick]")) return;
      if (!S.rows.includes(name)) S.rows = [...S.rows, name];
      S.cols = S.cols.filter((n) => n !== name);
      setView("analyze"); rebuild();
    };
    el.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); el.click(); } if (e.key === " ") { e.preventDefault(); tickVar(own, e.shiftKey); } };
    el.ondragstart = (e) => {
      const many = S.checked.has(own) && S.checked.size > 1 ? [...S.checked] : [name];
      e.dataTransfer.setData("text/qa-vars", JSON.stringify(many)); e.dataTransfer.effectAllowed = "copy"; el.classList.add("dragging");
    };
    el.ondragend = () => el.classList.remove("dragging");
    el.oncontextmenu = (e) => { if (!isMR(own)) varMenu(e, own); };
  });
  renderSelbar();
}

function tickVar(name, range, value) {
  if (range && S.anchor && LIST_ORDER.includes(S.anchor)) {
    const a = LIST_ORDER.indexOf(S.anchor), b = LIST_ORDER.indexOf(name);
    LIST_ORDER.slice(Math.min(a, b), Math.max(a, b) + 1).forEach((n) => S.checked.add(n));
  } else {
    const on = value === undefined ? !S.checked.has(name) : value;
    on ? S.checked.add(name) : S.checked.delete(name);
    S.anchor = name;
  }
  renderVarList(); renderMenubar();
}

function renderSelbar() {
  const bar = $("#selbar");
  const names = [...S.checked].filter((n) => varByName(n) || mrByName(n));
  S.checked = new Set(names);
  if (!names.length) { bar.hidden = true; return; }
  const vars = names.filter((n) => !isMR(n)).map(varByName);
  const bins = vars.filter((v) => v.binary);
  const codes = vars.length === 1 && vars[0].code_list && names.length === 1;
  bar.hidden = false;
  bar.innerHTML = `<div class="what"><span>${plural(names.length, "variable")} ticked</span><button class="link" id="sel-clear">Clear</button></div>
    <button class="btn btn-sm" id="sel-rows" title="A table for each">Add to rows</button>
    <button class="btn btn-sm" id="sel-cols" title="Split the tables by these">Add to columns</button>
    ${codes ? `<button class="btn btn-sm btn-primary" id="sel-split" title="Answers like “1 3 5” become one multiple-response table">Split codes into multiple response</button>`
      : `<button class="btn btn-sm ${bins.length >= 2 && bins.length === names.length ? "btn-primary" : ""}" id="sel-mr" title="These are the options of one select-all-that-apply question">Combine as multiple response…</button>`}`;
  $("#sel-clear").onclick = () => { S.checked.clear(); renderVarList(); renderMenubar(); };
  $("#sel-rows").onclick = () => addChecked("rows");
  $("#sel-cols").onclick = () => addChecked("cols");
  $("#sel-split") && ($("#sel-split").onclick = () => makeSplit(vars[0].name));
  $("#sel-mr") && ($("#sel-mr").onclick = () => {
    const notBin = names.filter((n) => isMR(n) || !varByName(n).binary);
    if (notBin.length) {
      const list = notBin.slice(0, 5).join(", ") + (notBin.length > 5 ? ` and ${notBin.length - 5} more` : "");
      const these = notBin.length === 1 ? `${list} is not an option variable` : `${list} are not option variables`;
      const rest = bins.length;
      const msg = `${these}. Each option of a multiple-response question needs exactly two values, ticked or not, such as 1/0 or Yes/No.`;
      const untick = () => { notBin.forEach((n) => S.checked.delete(n)); renderVarList(); renderMenubar(); };
      return toast(msg, "notice", rest >= 2
        ? { label: `Combine the other ${rest}`, run: () => { untick(); combineDialog(bins.map((v) => v.name)); } }
        : { label: notBin.length === 1 ? "Untick it" : "Untick them", run: untick });
    }
    if (bins.length < 2) return toast("Tick at least two option variables (1/0 or Yes/No) to combine.", "notice");
    combineDialog(bins.map((v) => v.name));
  });
}

function addChecked(which) {
  let names = [...S.checked].filter((n) => varByName(n) || mrByName(n));
  if (which === "cols") {
    const mr = names.filter(isMR);
    if (mr.length) toast("Multiple-response questions go in Rows only, so they were not added to Columns.", "notice");
    names = names.filter((n) => !isMR(n));
  }
  const other = which === "rows" ? "cols" : "rows";
  S[other] = S[other].filter((n) => !names.includes(n));
  S[which] = [...S[which], ...names.filter((n) => !S[which].includes(n))];
  S.checked.clear();
  S.view = "analyze";
  render(); renderMenubar(); rebuild();
}

async function ungroupMR(name) {
  try {
    S.ds = (await api(`/api/mrset/${encodeURIComponent(name)}/delete`, {})).dataset;
    S.rows = S.rows.filter((n) => n !== name);
    S.checked.delete(name);
    toast("The options are separate variables again.");
    rebuild();
  } catch (e) { fail(e); }
}

async function makeSplit(source, title = "") {
  try {
    const res = await api("/api/mrset", { source, title });
    S.ds = res.dataset;
    S.checked.clear();
    S.rows = [...S.rows.filter((n) => n !== source), res.name];
    S.view = "analyze";
    toast(`Made a multiple-response question from ${source}.`);
    render(); renderMenubar(); rebuild();
  } catch (e) { fail(e); }
}

// The question of a select-all set lives in its own variable (b2 for options b2_1, b2_2 …), often
// the answer string that survey tools save next to the options. Suggest it from the common stem.
// names the question of these options may have, best first (same rule as option_stems in data.py):
// take out the part that changes from option to option. q8_5_1, q8_5_2 … -> q8_5; in a repeated
// group S1_q18_1_1 … S1_q18_13_1 -> S1_q18_1 (the question in repeat 1), then the common start S1_q18
function optionStems(members) {
  const out = [];
  if (members.length < 2) return out;
  const parts = members.map((m) => m.split(/([_.\-])/));
  const len = parts[0].length;
  if (len >= 3 && parts.every((p) => p.length === len)) {
    const varies = (i) => new Set(parts.map((p) => p[i])).size > 1;
    const idx = [...Array(len).keys()];
    const differ = idx.filter((i) => i % 2 === 0 && varies(i));
    const sepsSame = idx.every((i) => i % 2 === 0 || !varies(i));
    if (differ.length === 1 && sepsSame) {
      const i = differ[0], t = parts[0];
      const name = (i ? [...t.slice(0, i - 1), ...t.slice(i + 1)] : t.slice(2)).join("").replace(/^[_.\-]+|[_.\-]+$/g, "");
      if (name.length >= 2) out.push(name);
    }
  }
  let common = members[0];
  for (const m of members.slice(1)) while (common && !m.startsWith(common)) common = common.slice(0, -1);
  const stem = common.replace(/[_.\-]+$/, "");
  if (stem.length >= 2 && !out.includes(stem)) out.push(stem);
  return out;
}
function guessParent(members) {
  return optionStems(members).find((n) => varByName(n) && !members.includes(n)) || "";
}
const parentTitle = (name) => { const v = varByName(name); return v ? v.label || v.name : ""; };

function parentFieldHTML(members, parent) {
  const suggested = guessParent(members);
  const others = S.ds.variables.filter((v) => !members.includes(v.name) && v.name !== suggested);
  const opt = (v, tag) => `<option value="${esc(v.name)}" ${v.name === parent ? "selected" : ""}>${esc(v.name)}${v.label ? ": " + esc(clip(v.label, 70)) : ""}${tag}</option>`;
  return `<div class="field"><label for="mr-parent">Question from variable</label>
    <select id="mr-parent" class="select" title="The variable that holds the question itself, e.g. b2 for b2_1, b2_2 …">
      <option value="" ${!parent ? "selected" : ""}>None: type the question below</option>
      ${suggested ? opt(varByName(suggested), " (suggested)") : ""}
      ${others.map((v) => opt(v, "")).join("")}</select>
    <div class="hint">Its label becomes the question of the table. You can still change the words below.</div></div>`;
}

// keeps the parent picker and the question box in step: picking a variable fills in its label,
// unless the user has typed their own words
function wireParent(m, state) {
  const sel = $("#mr-parent", m), box = $("#mr-title", m);
  if (!sel || !box) return;
  box.value = state.title;
  sel.onchange = () => {
    state.parent = sel.value; state.parentTouched = true;
    if (!state.titleTouched) { state.title = parentTitle(sel.value); box.value = state.title; }
  };
  box.oninput = () => { state.title = box.value; state.titleTouched = box.value.trim() !== ""; };
}

async function makeSet(members, title, parent = "") {
  const res = await api("/api/mrset", { members, title, parent });
  S.ds = res.dataset;
  const first = S.rows.findIndex((n) => members.includes(n));
  S.rows = S.rows.filter((n) => !members.includes(n));
  S.rows.splice(first < 0 ? S.rows.length : first, 0, res.name);
  S.checked.clear();
  S.view = "analyze";
  toast(`Combined ${members.length} variables into one multiple-response question.`);
  render(); renderMenubar(); rebuild();
}

function combineDialog(members) {
  const vars = members.map(varByName);
  modal(dlg("Combine as multiple response", `
    <p>Use this when these ${members.length} variables (each 1/0 or Yes/No) are the options of one “select all that apply” question. You get one table, like Stata's mrtab: how many people chose each option.</p>
    ${parentFieldHTML(members, guessParent(members))}
    <div class="field"><label for="mr-title">Question</label>
      <input id="mr-title" class="input" placeholder="e.g. Which keyboards do you use?"></div>
    <div class="field"><label>Options (${members.length})</label>
      <div class="pick-list" style="height:auto;max-height:180px">${vars.map((v) => `<div class="pick"><span></span><span class="vn">${esc(v.name)}</span><span class="vl">${esc(v.label)}</span></div>`).join("")}</div></div>`,
  `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="mr-ok">Combine</button>`),
  (m) => {
    const p0 = guessParent(members);
    const state = { parent: p0, title: parentTitle(p0), titleTouched: false };
    wireParent(m, state);
    $("#mr-title", m).focus();
    $("#mr-ok", m).onclick = async () => {
      try { await makeSet(members, state.title, state.parent); closeModal(); } catch (e) { fail(e); }
    };
  });
}

// Data › Define multiple response: pick yes/no variables (filter + tick all shown), or one answer-code variable
function mrDialog(tab = "dummies") {
  const bins = S.ds.variables.filter((v) => v.binary);
  const codeVars = S.ds.variables.filter((v) => v.code_list);
  const sets = S.ds.mr_sets || [];
  const picked = new Set([...S.checked].filter((n) => varByName(n)?.binary));
  let filter = "", source = codeVars[0]?.name || "";
  const ordered = () => S.ds.variables.map((v) => v.name).filter((n) => picked.has(n)); // file order
  const pstate = { parent: guessParent(ordered()), title: "", titleTouched: false, parentTouched: false };
  pstate.title = parentTitle(pstate.parent);
  const body = () => {
    if (tab === "dummies") {
      const q = filter.trim().toLowerCase();
      const shown = bins.filter((v) => !q || v.name.toLowerCase().includes(q) || v.label.toLowerCase().includes(q));
      return `<p>Tick the option variables (1/0 or Yes/No, one per answer) of one select-all question. Tip: type the question's stem, e.g. <span class="mono">q8_5</span>, then tick all shown.</p>
        <div style="display:flex;gap:6px;align-items:center"><div class="search" style="flex:1">${ICON.search}<input id="mr-filter" placeholder="Filter option variables" value="${esc(filter)}" spellcheck="false"></div>
          <label class="check"><input type="checkbox" id="mr-all" ${shown.length && shown.every((v) => picked.has(v.name)) ? "checked" : ""}>Tick all shown</label></div>
        <div class="pick-list" id="mr-list">${shown.length ? shown.map((v) => `
          <label class="pick ${picked.has(v.name) ? "on" : ""}"><input type="checkbox" data-pick="${esc(v.name)}" ${picked.has(v.name) ? "checked" : ""}><span class="vn">${esc(v.name)}</span><span class="vl">${esc(v.label)}</span></label>`).join("")
          : `<div class="empty-list">${bins.length ? "No option variable matches." : "This file has no variables with just two values such as 1/0 or Yes/No."}</div>`}</div>
        ${parentFieldHTML(ordered(), pstate.parent)}
        <div class="field"><label for="mr-title">Question</label><input id="mr-title" class="input" placeholder="e.g. Sources of income (select all that apply)"></div>`;
    }
    if (tab === "split") {
      return `<p>Some tools save a select-all question in one variable, with the chosen answers as codes, e.g. <span class="mono">1 3 5</span>. Choose that variable to count each code as an option.</p>
        <div class="pick-list">${codeVars.length ? codeVars.map((v) => `
          <label class="pick ${source === v.name ? "on" : ""}"><input type="radio" name="mr-src" value="${esc(v.name)}" ${source === v.name ? "checked" : ""}><span class="vn">${esc(v.name)}</span><span class="vl">${esc(v.label)}</span></label>`).join("")
          : '<div class="empty-list">No variable in this file holds answer codes like “1 3 5”.</div>'}</div>
        <div class="field"><label for="mr-title">Question (optional)</label><input id="mr-title" class="input" placeholder="Uses the variable label if left empty"></div>`;
    }
    return `<p>Multiple-response questions defined for this file. They are saved in the project file.</p>
      <div class="pick-list">${sets.length ? sets.map((s) => `
        <div class="pick" style="grid-template-columns:minmax(80px,30%) 1fr auto"><span class="vn">${esc(s.name)}</span><span class="vl">${esc(s.title)} <span class="muted">· ${s.n_options} options</span></span>
          <button class="btn btn-sm" data-remove-set="${esc(s.name)}">Ungroup</button></div>`).join("")
        : '<div class="empty-list">None yet.</div>'}</div>`;
  };
  const actions = () => tab === "sets" ? `<button class="btn" data-close>Close</button>`
    : `<span class="left muted" id="mr-count"></span><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="mr-ok">${tab === "split" ? "Make table" : "Combine"}</button>`;
  const draw = (m) => {
    $(".modal-body", m).innerHTML = `<div class="tabs">
        <button data-tab="dummies" class="${tab === "dummies" ? "on" : ""}">Yes/no variables</button>
        <button data-tab="split" class="${tab === "split" ? "on" : ""}">One variable with codes</button>
        <button data-tab="sets" class="${tab === "sets" ? "on" : ""}">Defined (${sets.length})</button></div>${body()}`;
    $(".actions", m).innerHTML = actions();
    wire(m);
  };
  const count = (m) => {
    const c = $("#mr-count", m); if (c && tab === "dummies") c.textContent = `${picked.size} ticked`;
    // follow the ticks with the suggested question, until the user picks one
    if (tab === "dummies" && !pstate.parentTouched) {
      const g = guessParent(ordered());
      if (g !== pstate.parent) {
        pstate.parent = g;
        if (!pstate.titleTouched) pstate.title = parentTitle(g);
        const f = $("#mr-parent", m)?.closest(".field");
        if (f) { f.outerHTML = parentFieldHTML(ordered(), g); wireParent(m, pstate); }
      }
    }
  };
  const wire = (m) => {
    m.querySelectorAll("[data-tab]").forEach((b) => b.onclick = () => { tab = b.dataset.tab; draw(m); });
    const f = $("#mr-filter", m);
    if (f) { f.oninput = () => { filter = f.value; const pos = f.selectionStart; draw(m); const g = $("#mr-filter", m); g.focus(); g.setSelectionRange(pos, pos); }; }
    $("#mr-all", m) && ($("#mr-all", m).onchange = (e) => {
      const q = filter.trim().toLowerCase();
      bins.filter((v) => !q || v.name.toLowerCase().includes(q) || v.label.toLowerCase().includes(q))
        .forEach((v) => (e.target.checked ? picked.add(v.name) : picked.delete(v.name)));
      draw(m);
    });
    m.querySelectorAll("[data-pick]").forEach((c) => c.onchange = () => {
      c.checked ? picked.add(c.dataset.pick) : picked.delete(c.dataset.pick);
      c.closest(".pick").classList.toggle("on", c.checked); count(m);
    });
    m.querySelectorAll("input[name=mr-src]").forEach((r) => r.onchange = () => { source = r.value; m.querySelectorAll(".pick").forEach((p) => p.classList.toggle("on", p.contains(r))); });
    m.querySelectorAll("[data-remove-set]").forEach((b) => b.onclick = async () => { closeModal(); await ungroupMR(b.dataset.removeSet); });
    if (tab === "dummies") wireParent(m, pstate);
    count(m);
    $("#mr-ok", m) && ($("#mr-ok", m).onclick = async () => {
      const title = $("#mr-title", m)?.value || "";
      try {
        if (tab === "split") { if (!source) return; closeModal(); await makeSplit(source, title); return; }
        const members = S.ds.variables.map((v) => v.name).filter((n) => picked.has(n)); // file order
        if (members.length < 2) return toast("Tick at least two options to make a question.", "notice");
        await makeSet(members, title, pstate.parent); closeModal();
      } catch (e) { fail(e); }
    });
  };
  modal(dlg("Multiple response", "", ""), draw, null, "wide");
}

function toggleIn(which, name) {
  if (which === "cols" && isMR(name)) return toast("A multiple-response question goes in Rows only: each of its options becomes a row.", "notice");
  const other = which === "rows" ? "cols" : "rows";
  const list = S[which];
  if (list.includes(name)) S[which] = list.filter((n) => n !== name);
  else { S[which] = [...list, name]; S[other] = S[other].filter((n) => n !== name); }
  rebuild();
}

// ---------------------------------------------------------------- data editor
const COL_W = 140, NUM_W = 56, HEAD_H = 38, CHUNK = 200;
const gridCache = new Map(); // `${labels}:${chunk}` -> rows

function renderData() {
  const ds = S.ds, RH = rowH();
  $("#main").innerHTML = `
    <div class="grid-wrap">
      <div class="grid-toolbar">
        <span class="segmented" id="lbl-toggle">
          <button data-l="1" class="${S.labels ? "on" : ""}">Labels</button>
          <button data-l="0" class="${!S.labels ? "on" : ""}">Codes</button>
        </span>
        <span class="muted grid-note">${ds.file_label ? esc(ds.file_label) + " · " : ""}Click a header for its properties · double-click a cell to edit · right-click for more</span>
        <span class="spacer"></span>
        <button class="btn btn-sm btn-primary" id="go-analyze">Make tables ${ICON.arrow}</button>
      </div>
      <div class="grid-scroll" id="grid-scroll">
        <div class="grid-inner" id="grid-inner" style="width:${NUM_W + ds.n_cols * COL_W}px;height:${HEAD_H + ds.n_rows * RH}px">
          <div class="grid-head" id="grid-head" style="width:${NUM_W + ds.n_cols * COL_W}px"><div class="gcorner"></div></div>
          <div id="grid-body"></div>
        </div>
      </div>
    </div>`;
  $("#lbl-toggle").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; S.labels = b.dataset.l === "1"; renderData(); renderMenubar(); };
  $("#go-analyze").onclick = () => {
    if (S.selected && !S.rows.length) S.rows = [S.selected];
    setView("analyze"); if (S.rows.length) rebuild();
  };
  const sc = $("#grid-scroll");
  let raf = 0;
  sc.onscroll = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(drawGrid); };
  new ResizeObserver(() => drawGrid()).observe(sc);
  wireGridEditing();
  drawGrid();
}

function drawGrid() {
  const sc = $("#grid-scroll");
  if (!sc || !S.ds) return;
  const RH = rowH();
  const vars = S.ds.variables;
  const c0 = Math.max(0, Math.floor(sc.scrollLeft / COL_W) - 1);
  const c1 = Math.min(S.ds.n_cols - 1, Math.ceil((sc.scrollLeft + sc.clientWidth) / COL_W) + 1);
  const head = $("#grid-head");
  let h = '<div class="gcorner"></div>';
  for (let j = c0; j <= c1; j++) {
    const v = vars[j];
    h += `<div class="gh ${S.selected === v.name ? "sel" : ""}" data-var="${esc(v.name)}" style="left:${NUM_W + j * COL_W}px;width:${COL_W}px" title="${esc(v.name)}${v.label ? ": " + esc(v.label) : ""}"><b>${esc(v.name)}</b><small>${esc(v.label || v.kind_name)}</small></div>`;
  }
  head.innerHTML = h;
  head.querySelectorAll(".gh").forEach((el) => el.onclick = () => selectVar(el.dataset.var));

  const top = Math.max(0, sc.scrollTop - HEAD_H);
  const r0 = Math.max(0, Math.floor(top / RH) - 5);
  const r1 = Math.min(S.ds.n_rows - 1, Math.ceil((top + sc.clientHeight) / RH) + 5);
  const need = new Set();
  for (let k = Math.floor(r0 / CHUNK); k <= Math.floor(r1 / CHUNK); k++) need.add(k);
  const missing = [...need].filter((k) => !gridCache.has(`${S.labels}:${k}`));
  if (missing.length) {
    Promise.all(missing.map((k) => api(`/api/rows?start=${k * CHUNK}&count=${CHUNK}&labels=${S.labels ? 1 : 0}`)
      .then((d) => gridCache.set(`${S.labels}:${k}`, d.rows)))).then(drawGrid).catch(fail);
  }
  const numeric = vars.map((v) => v.kind === "numeric" || (!S.labels && v.kind === "categorical"));
  const labelled = vars.map((v) => S.labels && v.has_value_labels);
  let b = "";
  for (let i = r0; i <= r1; i++) {
    const chunk = gridCache.get(`${S.labels}:${Math.floor(i / CHUNK)}`);
    const row = chunk ? chunk[i % CHUNK] : null;
    b += `<div class="grow${EDIT.selRows.has(i) ? " rsel" : ""}" style="top:${HEAD_H + i * RH}px;height:${RH}px;line-height:${RH}px;width:${NUM_W + S.ds.n_cols * COL_W}px"><div class="gnum" data-r="${i}" title="Click to select · Shift/Ctrl+click for several · right-click to delete">${i + 1}</div>`;
    for (let j = c0; j <= c1; j++) {
      const val = row ? row[j] : "";
      const sel = S.selected === vars[j].name ? " sel" : "";
      b += `<div class="gc${numeric[j] ? " num" : ""}${labelled[j] ? " lab" : ""}${row && val === "" ? " na" : ""}${sel}" data-r="${i}" data-c="${j}" style="left:${NUM_W + j * COL_W}px;width:${COL_W}px;height:${RH}px">${row ? (val === "" ? "." : esc(val)) : ""}</div>`;
    }
    b += "</div>";
  }
  $("#grid-body").innerHTML = b;
}

function selectVar(name, keep) {
  S.selected = !keep && S.selected === name && !$("#drawer").hidden ? null : name;
  if (S.selected) S.panes.drawer = true;
  if (S.view === "data") { renderVarList(); drawGrid(); scrollToVar(name); }
  renderDrawer(); renderMenubar();
}

function scrollToVar(name) {
  const sc = $("#grid-scroll");
  const j = S.ds.variables.findIndex((v) => v.name === name);
  if (!sc || j < 0) return;
  const x = NUM_W + j * COL_W;
  if (x < sc.scrollLeft + NUM_W || x + COL_W > sc.scrollLeft + sc.clientWidth) sc.scrollLeft = Math.max(0, x - NUM_W - 40);
}

// ---------------------------------------------------------------- properties pane
async function renderDrawer() {
  const dr = $("#drawer");
  if (!S.ds || !S.selected || S.view !== "data" || !S.panes.drawer || isMR(S.selected)) { dr.hidden = true; $("#rs-drawer").hidden = true; return; }
  const name = S.selected;
  dr.hidden = false; $("#rs-drawer").hidden = false;
  dr.innerHTML = `<div class="pane-title">Properties</div><div class="loading"><span class="spinner"></span>Loading…</div>`;
  let v;
  try { v = await api(`/api/variable/${encodeURIComponent(name)}`); } catch (e) { fail(e); dr.hidden = true; return; }
  if (S.selected !== name) return;
  const kinds = S.info.kinds;
  const valid = S.ds.n_rows - v.n_missing;
  let body = "";
  if (v.summary) {
    const s = v.summary;
    body = `<div class="drawer-sec"><h4>Summary</h4><table class="props">
      ${[["Mean", s.mean], ["Median", s.median], ["Std. deviation", s.sd], ["Min", s.min], ["Max", s.max], ["N", s.n]]
        .map(([k, x]) => `<tr><td>${k}</td><td>${fmtStat(x, k === "N" ? "n" : "")}</td></tr>`).join("")}
    </table></div>`;
  } else if (v.top) {
    const max = Math.max(...v.top.map((t) => t.pct || 0), 1);
    body = `<div class="drawer-sec"><h4>Answers</h4><div class="bars">
      ${v.top.map((t, ti) => `<div class="bar-row" style="--c:${colors()[ti % colors().length]}"><span class="lbl" title="${esc(t.label)}">${esc(t.label)}</span><span class="val">${fmtP(t.pct)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${(100 * (t.pct || 0)) / max}%"></div></div></div>`).join("")}
    </div>${v.n_unique > v.top.length ? `<p class="hint">Showing ${v.top.length} of ${nf0.format(v.n_unique)} answers.</p>` : ""}</div>`;
  }
  const codes = v.value_labels.length ? `<div class="drawer-sec"><h4>Value labels</h4><table class="codes">
      ${v.value_labels.slice(0, 80).map((c) => `<tr><td>${esc(c.code)}</td><td>${esc(c.label)}</td></tr>`).join("")}</table></div>` : "";
  dr.innerHTML = `
    <div class="pane-title">Properties<span class="right"><button class="icon-btn" id="dr-close" title="Close">${ICON.x}</button></span></div>
    <div class="drawer-scroll">
    <div class="drawer-head">
      <span class="vicon k-${v.kind}">${ICON[v.kind]}</span>
      <div style="flex:1;min-width:0"><h3>${esc(v.title)}</h3><div class="mono muted">${esc(v.name)}</div></div>
    </div>
    ${drawerEditHTML(v)}
    <div class="drawer-sec">
      <table class="props">
        <tr><td>Storage</td><td class="mono">${esc(v.dtype || "")}</td></tr>
        <tr><td>Answered</td><td>${nf0.format(valid)}</td></tr>
        <tr><td>Missing</td><td>${nf0.format(v.n_missing)}</td></tr>
        <tr><td>Distinct values</td><td>${nf0.format(v.n_unique)}</td></tr>
        ${v.binary ? "<tr><td>Yes/no answer</td><td>Yes</td></tr>" : ""}
      </table>
      <div class="field"><label for="kind-sel">Treat as</label>
        <select class="select" id="kind-sel" style="width:100%">
          ${Object.entries(kinds).map(([k, t]) => `<option value="${k}" ${v.kind === k ? "selected" : ""}>${t}${k === v.detected_kind ? " (detected)" : ""}</option>`).join("")}
        </select>
        <p class="hint">Categories get frequency tables and percentages. Numbers get averages.</p>
      </div>
      ${numberLike(v) ? `<div class="field"><button class="btn" id="dr-groups" style="width:100%;justify-content:center"><span>${v.groups ? "Edit ranges…" : "Group into ranges…"}</span></button>
        <p class="hint">${v.view === "groups" ? "Tables show this variable in your ranges." : "Show this number in ranges such as “1 to 4 members”."}</p></div>` : ""}
      ${v.code_list ? `<div class="field"><button class="btn" id="dr-split" style="width:100%;justify-content:center">${ICON.mr}<span>Use as multiple response (split codes)</span></button>
        <p class="hint">The answers look like codes such as “1 3 5”: one select-all question in one variable.</p></div>` : ""}
    </div>
    ${body}${codes}
    <div class="drawer-sec"><button class="btn btn-primary" id="dr-analyze" style="width:100%;justify-content:center">Make a table for this ${ICON.arrow}</button></div>
    </div>`;
  $("#dr-close").onclick = () => { S.selected = null; renderVarList(); drawGrid(); renderDrawer(); };
  wireDrawerEdit(v);
  $("#kind-sel").onchange = async (e) => {
    try {
      S.ds = (await api(`/api/variable/${encodeURIComponent(name)}/kind`, { kind: e.target.value })).dataset;
      S.testCache = {};
      renderSidebar(); drawGrid(); renderDrawer(); renderWeight();
    } catch (err) { fail(err); renderDrawer(); }
  };
  $("#dr-split") && ($("#dr-split").onclick = () => makeSplit(name));
  $("#dr-groups") && ($("#dr-groups").onclick = () => groupsDialog(name));
  $("#dr-analyze").onclick = () => {
    if (!S.rows.includes(name)) S.rows = [...S.rows.filter((n) => n !== name), name];
    S.cols = S.cols.filter((n) => n !== name);
    setView("analyze"); rebuild();
  };
}

// ---------------------------------------------------------------- tables & tests
function renderAnalyze() {
  const main = $("#main");
  const hasTables = S.results.some((t) => t.kind !== "error" && flagsOf(t).table);
  main.innerHTML = `
    <div class="analyze">
      <section class="builder">
        <div class="zones">
          <div class="zone" data-zone="rows">
            <div class="zone-head"><b>Rows</b><span class="help">one table for each</span>
              ${S.rows.length ? `<button class="link right" data-clear="rows">Clear</button>` : ""}</div>
            <div class="chips">${chips("rows")}</div>
          </div>
          <div class="zone" data-zone="cols">
            <div class="zone-head"><b>Columns</b><span class="help">split the tables by</span>
              ${S.cols.length > 1 ? `<span class="segmented right" id="nest-toggle">
                  <button data-n="0" class="${!S.nested ? "on" : ""}" title="Each column variable gets its own block">Side by side</button>
                  <button data-n="1" class="${S.nested ? "on" : ""}" title="Columns inside columns, in the order shown: the first is the outer one">Nested</button></span>` : ""}
              ${S.cols.length ? `<button class="link ${S.cols.length > 1 ? "" : "right"}" data-clear="cols">Clear</button>` : ""}</div>
            <div class="chips">${chips("cols")}</div>
          </div>
        </div>
        <div class="options">
          <span class="opt">Show
            <span class="segmented" id="disp">
              <button data-d="both" class="${S.display === "both" ? "on" : ""}">N and %</button>
              <button data-d="n" class="${S.display === "n" ? "on" : ""}">N</button>
              <button data-d="pct" class="${S.display === "pct" ? "on" : ""}">%</button>
            </span></span>
          <span class="opt" ${S.cols.length ? "" : "hidden"}>Percent of
            <span class="segmented" id="pctsel">
              <button data-p="c" class="${S.pct === "c" ? "on" : ""}" title="Each column adds up to 100%">Column</button>
              <button data-p="r" class="${S.pct === "r" ? "on" : ""}" title="Each row adds up to 100%">Row</button>
              <button data-p="t" class="${S.pct === "t" ? "on" : ""}" title="All cells add up to 100%">Total</button>
            </span></span>
          <label class="check" title="Add a row for people who did not answer"><input type="checkbox" id="miss" ${S.showMissing ? "checked" : ""}>Missing</label>
          <label class="check" title="Shade cells by their percentage to spot patterns" ${S.cols.length ? "" : "hidden"}><input type="checkbox" id="heat" ${PREFS.heat ? "checked" : ""}>Highlight</label>
          <label class="check" title="Open the recommended chart of every table"><input type="checkbox" id="charts" ${PREFS.charts ? "checked" : ""}>All charts</label>
          <span class="spacer"></span>
          <button class="btn btn-primary" id="export-btn" ${hasTables ? "" : "disabled"}>${ICON.excel}<span>Export to Excel</span></button>
        </div>
      </section>
      <div id="results-area"></div>
    </div>`;
  wireBuilder();
  renderResults();
}

function chips(which) {
  const list = S[which];
  if (!list.length) {
    return `<div class="zone-empty">${which === "rows"
      ? "Click variables in the list, tick several and use “Add to rows”, or drag them here."
      : "Optional. Drag a variable here, or use “Col” in the list."}</div>`;
  }
  return list.map((n, i) => `<span class="chip ${which === "cols" ? "col" : ""}" draggable="true" data-chip="${esc(n)}" data-from="${which}" title="${esc(n)}: ${esc(titleOf(n))}">
      ${which === "cols" && S.nested && list.length > 1 ? `<span class="ord">${i + 1}</span>` : ""}${isMR(n) ? ICON.mr : ""}<span>${esc(titleOf(n))}</span><button data-remove="${esc(n)}" data-from="${which}" title="Remove">${ICON.x}</button></span>`).join("");
}

function wireBuilder() {
  const main = $("#main");
  main.querySelectorAll("[data-remove]").forEach((b) => b.onclick = () => {
    S[b.dataset.from] = S[b.dataset.from].filter((n) => n !== b.dataset.remove); rebuild();
  });
  main.querySelectorAll("[data-clear]").forEach((b) => b.onclick = () => { S[b.dataset.clear] = []; rebuild(); });
  main.querySelectorAll("[data-chip]").forEach((c) => {
    c.ondragstart = (e) => { e.dataTransfer.setData("text/qa-vars", JSON.stringify([c.dataset.chip])); e.dataTransfer.setData("text/qa-from", c.dataset.from); };
    // dropping a chip on another chip in the same box puts it before that one (reorders nesting)
    c.ondragover = (e) => { if ([...e.dataTransfer.types].includes("text/qa-from")) e.preventDefault(); };
    c.ondrop = (e) => {
      const from = e.dataTransfer.getData("text/qa-from");
      const name = JSON.parse(e.dataTransfer.getData("text/qa-vars") || "[]")[0];
      if (from !== c.dataset.from || !name || name === c.dataset.chip) return;
      e.preventDefault(); e.stopPropagation();
      const list = S[from].filter((n) => n !== name);
      list.splice(list.indexOf(c.dataset.chip), 0, name);
      S[from] = list; rebuild();
    };
  });
  main.querySelectorAll(".zone").forEach((z) => {
    z.ondragover = (e) => { if ([...e.dataTransfer.types].includes("text/qa-vars")) { e.preventDefault(); z.classList.add("over"); } };
    z.ondragleave = () => z.classList.remove("over");
    z.ondrop = (e) => {
      z.classList.remove("over");
      let names = JSON.parse(e.dataTransfer.getData("text/qa-vars") || "[]");
      if (!names.length) return;
      e.preventDefault(); e.stopPropagation();
      const to = z.dataset.zone, other = to === "rows" ? "cols" : "rows";
      if (to === "cols" && names.some(isMR)) { toast("A multiple-response question goes in Rows only: each of its options becomes a row.", "notice"); names = names.filter((n) => !isMR(n)); }
      S[other] = S[other].filter((n) => !names.includes(n));
      S[to] = [...S[to], ...names.filter((n) => !S[to].includes(n))];
      if (names.length > 1) S.checked.clear();
      rebuild();
    };
  });
  $("#nest-toggle") && ($("#nest-toggle").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.nested = b.dataset.n === "1"; rebuild(); } });
  $("#disp").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.display = b.dataset.d; renderAnalyze(); } };
  $("#pctsel") && ($("#pctsel").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.pct = b.dataset.p; renderAnalyze(); } });
  $("#miss").onchange = (e) => { S.showMissing = e.target.checked; rebuild(); };
  $("#heat").onchange = (e) => setPref("heat", e.target.checked);
  $("#charts").onchange = (e) => setPref("charts", e.target.checked);
  $("#export-btn").onclick = exportDialog;
}

let buildSeq = 0;
async function rebuild() {
  if (S.view !== "analyze") { render(); renderMenubar(); return; }
  renderVarList();
  if (!S.rows.length) { S.results = [...S.models]; renderAnalyze(); renderToolbarState(); return; }
  const seq = ++buildSeq;
  S.building = true;
  renderAnalyze();
  try {
    // tables with their own Columns or Missing are made in their own batch
    const batches = new Map();
    for (const r of S.rows) {
      const o = cardOpts(r), key = JSON.stringify([o.cols, o.missing]);
      if (!batches.has(key)) batches.set(key, { rows: [], cols: o.cols, show_missing: o.missing });
      batches.get(key).rows.push(r);
    }
    const parts = await Promise.all([...batches.values()].map((b) => api("/api/tables", { ...b, nested: S.nested })));
    if (seq !== buildSeq) return;
    const made = parts.flatMap((p) => p.tables);
    made.sort((a, b) => S.rows.indexOf(a.row_var) - S.rows.indexOf(b.row_var));
    S.results = made.map((t) => {
      t.test_results = (t.tests || []).map((s) => S.testCache[testKey(s)]).filter(Boolean);
      return t;
    }).concat(S.models);
  } catch (e) { if (seq === buildSeq) { fail(e); S.results = []; } }
  if (seq === buildSeq) { S.building = false; renderAnalyze(); renderToolbarState(); }
}
function renderToolbarState() {
  document.querySelectorAll("#toolbar [data-needs=tables]").forEach((b) => b.disabled = !S.results.some((t) => t.kind !== "error" && flagsOf(t).table));
  renderMenubar();
}

// ---- each table's own settings: the bar above is the default, a card can choose otherwise
function cardOpts(name) {
  const o = S.cardOpts[name] || {};
  return {
    display: o.display ?? S.display, pct: o.pct ?? S.pct, missing: o.missing ?? S.showMissing,
    cols: o.cols ?? S.cols.filter((c) => c !== name),
  };
}
const ownOpts = (name) => Object.keys(S.cardOpts[name] || {}).length > 0;
function setCardOpt(name, key, value) {
  const base = { display: S.display, pct: S.pct, missing: S.showMissing, cols: S.cols.filter((c) => c !== name) }[key];
  const o = { ...(S.cardOpts[name] || {}) };
  if (JSON.stringify(value) === JSON.stringify(base)) delete o[key]; else o[key] = value;
  if (Object.keys(o).length) S.cardOpts[name] = o; else delete S.cardOpts[name];
}
function cleanCardOpts(saved, known) {
  const out = {};
  for (const [name, o] of Object.entries(saved || {})) {
    if (!known(name) || !o) continue;
    const c = {};
    if (["both", "n", "pct"].includes(o.display)) c.display = o.display;
    if (["c", "r", "t"].includes(o.pct)) c.pct = o.pct;
    if (typeof o.missing === "boolean") c.missing = o.missing;
    if (Array.isArray(o.cols)) c.cols = o.cols.filter(known);
    if (Object.keys(c).length) out[name] = c;
  }
  return out;
}

function cardOptsHTML(t, i) {
  if (t.kind === "error" || t.kind === "regression") return "";
  const o = cardOpts(t.row_var), own = S.cardOpts[t.row_var] || {};
  const counts = t.value_type === "counts", mr = t.kind === "mr";
  const seg = (key, list) => list.map(([v, label, tip]) => `<button data-co="${key}" data-v="${v}" class="${o[key] === v ? "on" : ""}" ${tip ? `title="${tip}"` : ""}>${label}</button>`).join("");
  const colsText = o.cols.length ? o.cols.map(titleOf).join(S.nested && o.cols.length > 1 ? " › " : ", ") : "None";
  return `<div class="card-opts ${ownOpts(t.row_var) ? "own" : ""}" data-opts="${i}">
    ${counts ? `<span class="opt">Show <span class="segmented">${seg("display", [["both", "N and %"], ["n", "N"], ["pct", "%"]])}</span></span>` : ""}
    ${counts && t.col_vars.length && o.display !== "n" ? `<span class="opt">Percent of <span class="segmented">${seg("pct", [["c", "Column", "Each column adds up to 100%"], ["r", "Row", "Each row adds up to 100%"], ["t", "Total", "All cells add up to 100%"]])}</span></span>` : ""}
    ${mr ? "" : `<label class="check" title="Add a row for people who did not answer"><input type="checkbox" data-co-miss ${o.missing ? "checked" : ""}>Missing</label>`}
    <span class="opt">Columns <button class="btn btn-sm co-cols" data-co-cols="${i}" title="Split this table by other variables than the ones above"><span>${esc(clip(colsText, 48))}</span>${ICON.caret}</button></span>
    <span class="spacer"></span>
    ${ownOpts(t.row_var) ? `<span class="own-tag" title="This table does not follow the settings at the top">Own settings</span>
      <button class="link" data-co-reset="${i}" title="Follow Show, Missing and Columns at the top again">Use the top settings</button>` : ""}
  </div>`;
}

function cardColsDialog(t) {
  const name = t.row_var;
  let picked = [...cardOpts(name).cols];
  let filter = "";
  const pool = S.ds.variables.filter((v) => v.name !== name);
  const listHTML = () => {
    const q = filter.toLowerCase();
    const shown = pool.filter((v) => !q || v.name.toLowerCase().includes(q) || (v.label || "").toLowerCase().includes(q));
    return shown.length ? shown.map((v) => `<label class="pick ${hasLabels() ? "" : "wide"} ${picked.includes(v.name) ? "on" : ""}">
        <input type="checkbox" data-pick="${esc(v.name)}" ${picked.includes(v.name) ? "checked" : ""}>
        <span class="vn">${esc(v.name)}</span><span class="vl">${esc(v.label)}</span></label>`).join("")
      : `<div class="empty-list">No variable matches “${esc(filter)}”.</div>`;
  };
  const sumText = () => picked.length ? `${picked.length} chosen: ${picked.map(titleOf).join(S.nested && picked.length > 1 ? " › " : ", ")}` : "No columns: one table of the answers only.";
  modal(dlg("Columns for this table", `
    <p>Split <b>${esc(t.title)}</b> by other variables than the ones at the top. The other tables keep the columns at the top.</p>
    <div class="search"><svg class="i" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg><input id="cc-q" placeholder="Filter by name or label"></div>
    <div class="pick-list" id="cc-list" style="margin-top:6px">${listHTML()}</div>
    <div class="hint" id="cc-sum" style="margin-top:6px">${esc(sumText())}</div>`,
  `<button class="btn" id="cc-top" title="Use the columns chosen at the top">Same as the top</button><button class="btn" id="cc-none">No columns</button><span class="spacer" style="flex:1"></span>
   <button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="cc-ok">Apply</button>`),
  (m) => {
    const wire = () => $("#cc-list", m).querySelectorAll("[data-pick]").forEach((c) => c.onchange = () => {
      const n = c.dataset.pick;
      picked = c.checked ? [...picked, n] : picked.filter((x) => x !== n);
      c.closest(".pick").classList.toggle("on", c.checked);
      $("#cc-sum", m).textContent = sumText();
    });
    wire();
    $("#cc-q", m).oninput = (e) => { filter = e.target.value; $("#cc-list", m).innerHTML = listHTML(); wire(); };
    $("#cc-q", m).focus();
    const done = (cols) => {
      if (cols === null) { const o = { ...(S.cardOpts[name] || {}) }; delete o.cols; if (Object.keys(o).length) S.cardOpts[name] = o; else delete S.cardOpts[name]; }
      else setCardOpt(name, "cols", cols);
      closeModal(); rebuild();
    };
    $("#cc-top", m).onclick = () => done(null);
    $("#cc-none", m).onclick = () => done([]);
    $("#cc-ok", m).onclick = () => done(picked);
  });
}

function flagsOf(t) {
  const key = t.row_var;
  if (!S.flags[key]) S.flags[key] = { table: true, reading: true, tests: true, what: PREFS.chartsExport ? "both" : "table" };
  const f = S.flags[key];
  if (!f.what) f.what = f.chart ? "both" : "table"; // projects saved before the export choice
  if (!t.chart && f.what !== "table") f.what = "table";
  return f;
}

function renderResults() {
  const area = $("#results-area");
  if (!area) return;
  if (S.building && !S.results.length) { area.innerHTML = `<div class="loading"><span class="spinner"></span>Making tables…</div>`; return; }
  if (!S.rows.length && !S.models.length) { area.innerHTML = guideHTML(); wireGuide(); return; }
  const n = S.results.length;
  const inc = S.results.filter((t) => flagsOf(t).table && t.kind !== "error").length;
  area.innerHTML = `
    <div class="results-head"><b>${plural(n, "table")}</b><span>· ${inc} in the export</span>
      ${S.building ? '<span class="spinner" style="margin-left:6px"></span>' : ""}</div>
    <div class="results">${S.results.map(cardHTML).join("")}</div>`;
  wireCards(area);
}

// ---------------------------------------------------------------- start page: dataset overview + codebook
// Everything here is counted from the open file; nothing is a made-up example.
function guideHTML() {
  return `<div class="start" id="start">
    <section class="card start-ov" id="start-ov"><div class="card-head"><h3>Dataset</h3></div>
      <div class="loading"><span class="spinner"></span>Reading the file…</div></section>
    <section class="card start-cb" id="start-cb"><div class="card-head"><h3>Codebook</h3></div>
      <div class="loading"><span class="spinner"></span>Loading…</div></section>
  </div>`;
}

function cbDefault() {
  const vars = S.ds.variables;
  if (S.cbVar && varByName(S.cbVar)) return S.cbVar;
  if (S.selected && varByName(S.selected)) return S.selected;
  const pick = vars.find((v) => v.kind === "categorical" && v.has_value_labels && !v.binary)
    || vars.find((v) => v.kind === "categorical") || vars[0];
  return pick && pick.name;
}

async function wireGuide() {
  fitStart();
  const ds = S.ds;
  let ov;
  try { ov = await api("/api/overview"); } catch (e) { fail(e); return; }
  const box = $("#start-ov");
  if (!box || S.ds !== ds) return;
  const k = ov.kinds;
  const nv = ds.n_cols;
  const ext = (ds.name.match(/\.(\w+)(?:\s|$)/) || [])[1];
  const fmt = { dta: "Stata", sav: "SPSS", zsav: "SPSS", por: "SPSS", sas7bdat: "SAS", xpt: "SAS", xlsx: "Excel", xls: "Excel", xlsm: "Excel", csv: "CSV", tsv: "TSV", txt: "Text", json: "JSON", ods: "OpenDocument" }[(ext || "").toLowerCase()];
  const vlink = (name, text) => `<button class="link vlink" data-cb="${esc(name)}" title="Show in the codebook">${esc(text ?? name)}</button>`;
  const shownN = hasLabels() ? 6 : 3;  // Excel/CSV names are whole questions: list fewer
  const names = (list, n) => list.slice(0, shownN).map((x) => vlink(x)).join(", ") + (n > shownN ? ` and ${nf0.format(n - shownN)} more` : "");
  const types = [["categorical", "Categories"], ["numeric", "Numbers"], ["text", "Text"], ["date", "Date"]]
    .filter(([key]) => k[key]).map(([key, t]) => `<span class="kind"><span class="vicon k-${key}">${ICON[key]}</span>${t} <b>${nf0.format(k[key])}</b></span>`).join("");
  const mr = ds.mr_sets.length;
  const checks = [];
  if (ov.n_empty) checks.push(`<li><b>${plural(ov.n_empty, "variable")}</b> ${ov.n_empty === 1 ? "has" : "have"} no answers at all: ${names(ov.empty, ov.n_empty)}</li>`);
  if (ov.n_constant) checks.push(`<li><b>${plural(ov.n_constant, "variable")}</b> ${ov.n_constant === 1 ? "has" : "have"} the same value in every row: ${names(ov.constant, ov.n_constant)}</li>`);
  box.classList.toggle("names-are-text", !hasLabels());  // Excel/CSV headers are the questions: not code-like names
  box.innerHTML = `
    <div class="card-head"><h3>Dataset</h3><span class="sub" title="${esc(ds.path || ds.name)}">${esc(ds.name)}${fmt ? ` · ${fmt}` : ""}${ds.file_label ? ` · ${esc(ds.file_label)}` : ""}</span></div>
    <div class="ov-body">
      <div class="ov-stats">
        <div><b>${nf0.format(ds.n_rows)}</b><span>observations</span></div>
        <div><b>${nf0.format(nv)}</b><span>variables</span></div>
        <div><b>${ov.answered_pct === null ? "–" : fmtP(ov.answered_pct)}</b><span>of cells answered</span></div>
      </div>
      <div class="kinds">${types}</div>
      <div class="kind-bar" title="Variables by type">${["categorical", "numeric", "text", "date"].filter((x) => k[x]).map((x) => `<span class="k-${x}" style="flex:${k[x]}"></span>`).join("")}</div>
      <table class="props ov-props">
        ${ov.with_label || ov.with_value_labels ? `<tr><td>Labelled</td><td>${nf0.format(ov.with_label)} of ${nf0.format(nv)}${ov.with_value_labels ? ` · ${nf0.format(ov.with_value_labels)} with value labels` : " · no value labels"}</td></tr>` : ""}
        <tr><td>No missing values</td><td>${plural(ov.complete_vars, "variable")}</td></tr>
        <tr><td>Weight</td><td>${ds.weight ? `<span class="mono">${esc(ds.weight)}</span>` : `<span class="muted">None</span>`}</td></tr>
        ${mr ? `<tr><td>Multiple response</td><td>${plural(mr, "question")}</td></tr>` : ""}
      </table>
      ${ov.most_missing.length ? `<h4 class="ov-h" title="Questions skipped by design (skip patterns) are often the reason">Most missing <span>% of the ${nf0.format(ds.n_rows)} rows with no answer</span></h4>
        <div class="miss-list">${ov.most_missing.map((m) => `<button class="miss-row" data-cb="${esc(m.name)}" title="${esc(m.title)}: ${nf0.format(m.n_missing)} missing. Show in the codebook">
          <span class="mono">${esc(m.name)}</span><span class="miss-track"><span class="${m.pct >= 75 ? "sev-h" : m.pct >= 40 ? "sev-m" : "sev-l"}" style="width:${m.pct}%"></span></span><span class="miss-val">${fmtP(m.pct)}</span></button>`).join("")}</div>` : `<h4 class="ov-h">Missing values</h4><p class="hint">Every variable is answered in every row.</p>`}
      ${checks.length ? `<h4 class="ov-h">Worth checking</h4><ul class="ov-checks">${checks.join("")}</ul>` : ""}
    </div>`;
  box.querySelectorAll("[data-cb]").forEach((b) => b.onclick = () => showCodebook(b.dataset.cb));
  showCodebook(cbDefault());
}

function fitStart() {
  const el = $("#start"), main = $("#main");
  if (!el || !main) return;
  const top = el.getBoundingClientRect().top - main.getBoundingClientRect().top + main.scrollTop;
  el.style.height = Math.max(300, main.clientHeight - top - 12) + "px";
  // the page itself must not scroll (only the cards' insides do): take off whatever still spills over,
  // e.g. the padding under the cards
  const over = main.scrollHeight - main.clientHeight;
  if (over > 0) el.style.height = Math.max(300, el.offsetHeight - over) + "px";
  if (main.scrollHeight <= main.clientHeight) main.scrollTop = 0;
}
window.addEventListener("resize", fitStart);

// The codebook's variable list: a searchable list that opens inside the codebook card
// (a native <select> with hundreds of long labels spills over the whole window).
function cbPicker(current) {
  const card = $("#start-cb");
  if (!card) return;
  const old = $("#cb-pop");
  if (old) { old.remove(); return; }
  const vars = S.ds.variables;
  const pop = document.createElement("div");
  pop.id = "cb-pop"; pop.className = "cb-pop" + (hasLabels() ? "" : " names-are-text");
  pop.innerHTML = `<div class="search">${ICON.search}<input id="cb-q" placeholder="Filter by name or label" spellcheck="false"></div><div class="cb-pop-list" role="listbox"></div>`;
  card.appendChild(pop);
  const list = $(".cb-pop-list", pop), q = $("#cb-q", pop);
  let shown = [], hot = 0;
  const draw = () => {
    const t = q.value.trim().toLowerCase();
    shown = vars.filter((v) => !t || v.name.toLowerCase().includes(t) || (v.label || "").toLowerCase().includes(t));
    hot = Math.max(0, shown.findIndex((v) => v.name === current));
    list.innerHTML = shown.length ? shown.map((v, i) => `<div class="cb-opt ${v.name === current ? "on" : ""} ${i === hot ? "hot" : ""}" role="option" data-i="${i}" title="${esc(v.name)}${v.label ? ": " + esc(v.label) : ""}">
        <span class="vicon k-${v.kind}">${ICON[v.kind]}</span><span class="mono">${esc(v.name)}</span>${v.label && v.label !== v.name ? `<span class="lbl">${esc(v.label)}</span>` : ""}</div>`).join("")
      : `<div class="empty-list">No variable matches.</div>`;
    list.querySelector(".hot")?.scrollIntoView({ block: "nearest" });
  };
  const setHot = (i) => {
    if (!shown.length) return;
    hot = Math.max(0, Math.min(shown.length - 1, i));
    list.querySelectorAll(".cb-opt").forEach((el) => el.classList.toggle("hot", +el.dataset.i === hot));
    list.querySelector(".hot")?.scrollIntoView({ block: "nearest" });
  };
  const close = () => { pop.remove(); document.removeEventListener("mousedown", outside, true); };
  const pick = (i) => { const v = shown[i]; close(); if (v) showCodebook(v.name); };
  const outside = (e) => { if (!pop.contains(e.target) && e.target.closest("#cb-var") === null) close(); };
  document.addEventListener("mousedown", outside, true);
  list.onclick = (e) => { const el = e.target.closest(".cb-opt"); if (el) pick(+el.dataset.i); };
  q.oninput = () => { current = null; draw(); };
  q.onkeydown = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setHot(hot + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHot(hot - 1); }
    else if (e.key === "PageDown") { e.preventDefault(); setHot(hot + 10); }
    else if (e.key === "PageUp") { e.preventDefault(); setHot(hot - 10); }
    else if (e.key === "Enter") { e.preventDefault(); pick(hot); }
    else if (e.key === "Escape") { e.preventDefault(); close(); }
  };
  draw(); q.focus();
}

// pandas storage types in words: "float64" means nothing to most people
function storageName(dtype) {
  const d = String(dtype || "");
  if (/^u?int/i.test(d)) return "Whole numbers";
  if (/^float/i.test(d)) return "Numbers (decimal)";
  if (/^bool/i.test(d)) return "True / False";
  if (/^datetime|^date/i.test(d)) return "Date and time";
  if (/^(str|string|object|category)/i.test(d)) return "Text";
  return esc(d);
}

async function showCodebook(name) {
  const box = $("#start-cb");
  if (!box || !name) return;
  S.cbVar = name;
  const vars = S.ds.variables;
  const i = vars.findIndex((v) => v.name === name);
  let c;
  try { c = await api(`/api/codebook/${encodeURIComponent(name)}`); } catch (e) { fail(e); return; }
  if (!$("#start-cb") || S.cbVar !== name) return;
  const pct = (x, n) => (n ? fmtP((100 * x) / n) : "–");
  const rows = c.codes || c.top || [];
  const coded = !!(c.codes && c.n_value_labels);
  const max = Math.max(1, ...rows.map((r) => r.n));
  let body = "";
  if (c.stats) {
    const st = c.stats;
    body = `<table class="props cb-stats">${[["Mean", st.mean], ["Std. deviation", st.sd], ["Minimum", st.min], ["Median", st.median], ["Maximum", st.max]]
      .map(([t, x]) => `<tr><td>${t}</td><td>${fmtStat(x, "")}</td></tr>`).join("")}</table>
      ${c.special && c.special.length ? `<h4 class="ov-h">Special codes <span>left out of the numbers above</span></h4><table class="cb-codes"><tbody>${c.special.map((r) => `<tr><td class="mono">${esc(r.code)}</td><td>${esc(r.label)}</td><td class="n">${nf0.format(r.n)}</td><td></td></tr>`).join("")}</tbody></table>` : ""}`;
  } else if (c.all_unique) {
    body = `<p class="hint">Every answered row has a different value (${nf0.format(c.valid)} distinct), as in an ID or free text, so there is nothing to count.</p>`;
  } else if (rows.length) {
    body = `${c.top ? `<p class="hint cb-note">${nf0.format(c.n_unique)} distinct answers; the ${rows.length} most common are shown.</p>` : ""}
      <table class="cb-codes"><thead><tr>${coded ? "<th>Code</th>" : ""}<th>${coded ? "Label" : "Value"}</th><th class="n">N</th><th class="n">% of valid</th></tr></thead><tbody>
      ${rows.map((r, ri) => `<tr style="--c:${colors()[ri % colors().length]}">${coded ? `<td class="mono">${esc(r.code)}</td>` : ""}<td>${coded ? (r.label ? esc(r.label) : `<span class="muted">no label</span>`) : esc(r.label || r.code)}</td>
        <td class="n">${nf0.format(r.n)}</td><td class="n pc"><span class="cb-bar" style="width:${(100 * r.n) / max}%"></span><span>${r.pct === null ? "–" : fmtP(r.pct)}</span></td></tr>`).join("")}
      </tbody></table>`;
  } else body = `<p class="hint">No answers.</p>`;
  const labelSet = c.n_value_labels ? `${c.label_set ? `<span class="mono">${esc(c.label_set)}</span> · ` : ""}${plural(c.n_value_labels, "label")}` : `<span class="muted">None</span>`;
  box.innerHTML = `
    <div class="card-head"><h3>Codebook</h3>
      <div class="tools">
        <button class="icon-btn" id="cb-prev" title="Previous variable" ${i <= 0 ? "disabled" : ""}><svg class="i" viewBox="0 0 24 24"><path d="m15 18-6-6 6-6"/></svg></button>
        <button class="select cb-pick" id="cb-var" title="Choose the variable to describe" aria-haspopup="listbox"><span>${esc(c.name)}${c.label && c.label !== c.name ? ` · ${esc(c.label)}` : ""}</span></button>
        <button class="icon-btn" id="cb-next" title="Next variable" ${i >= vars.length - 1 ? "disabled" : ""}><svg class="i" viewBox="0 0 24 24"><path d="m9 18 6-6-6-6"/></svg></button>
      </div></div>
    <div class="cb-head"><span class="vicon k-${c.kind}">${ICON[c.kind]}</span>
      <div class="cb-title"><b title="${esc(c.title)}">${esc(c.title)}</b>${c.title !== c.name ? `<span class="mono muted">${esc(c.name)}</span>` : ""}</div></div>
    <div class="cb-facts">
      <div><span>Type</span><b>${esc(c.kind_name)}${c.binary ? " · two values" : ""}</b></div>
      <div><span>Stored as</span><b title="${esc(c.dtype)}">${esc(c.storage || storageName(c.dtype))}</b></div>
      <div><span>Value labels</span><b>${labelSet}</b></div>
      <div><span>Valid</span><b>${nf0.format(c.valid)} <em>${pct(c.valid, c.n)}</em></b></div>
      <div><span>Missing</span><b>${nf0.format(c.missing)} <em>${pct(c.missing, c.n)}</em></b></div>
      <div><span>Distinct values</span><b>${nf0.format(c.n_unique)}</b></div>
    </div>
    <div class="cb-body">${body}</div>
    <div class="cb-foot">${c.kind === "date" && c.first ? `<span class="muted">${esc(c.first)} to ${esc(c.last)}</span>` : S.ds.weight ? `<span class="muted">Counts are not weighted.</span>` : ""}
      <span class="spacer"></span>
      <button class="btn btn-sm" id="cb-rows">Add to rows</button>
      <button class="btn btn-sm" id="cb-cols">Add to columns</button></div>`;
  $("#cb-var").onclick = (e) => { e.stopPropagation(); cbPicker(name); };
  $("#cb-prev").onclick = () => i > 0 && showCodebook(vars[i - 1].name);
  $("#cb-next").onclick = () => i < vars.length - 1 && showCodebook(vars[i + 1].name);
  $("#cb-rows").onclick = () => toggleIn("rows", name);
  $("#cb-cols").onclick = () => toggleIn("cols", name);
}

// ---------------------------------------------------------------- one result card
const incBox = (i, what, on, title) => `<label class="include" title="${esc(title)}"><input type="checkbox" data-flag="${what}" data-card-i="${i}" ${on ? "checked" : ""}>Include in export</label>`;

function cardHTML(t, i) {
  const f = flagsOf(t);
  const open = !!(t.chart && (PREFS.charts || S.chartOpen[t.row_var]));
  const exportSel = `<select class="select export-sel" data-export="${i}" title="What goes into the Excel file">
      <option value="table" ${f.table && f.what === "table" ? "selected" : ""}>Export: table</option>
      ${t.chart ? `<option value="chart" ${f.table && f.what === "chart" ? "selected" : ""}>Export: chart</option>
      <option value="both" ${f.table && f.what === "both" ? "selected" : ""}>Export: table + chart</option>` : ""}
      <option value="none" ${!f.table ? "selected" : ""}>Don't export</option></select>`;
  const tools = `<div class="tools">
      ${t.kind !== "error" && t.chart ? `<button class="tb ${open ? "on" : ""}" data-chart="${i}" title="${open ? "Close" : "Open"} the recommended chart"><svg class="i" viewBox="0 0 24 24"><path d="M4 19h16M7 16v-5M12 16V6M17 16v-8"/></svg><span>Chart</span></button>` : ""}
      ${t.kind !== "error" ? `${exportSel}
      <button class="icon-btn" data-copy="${i}" title="Copy this table (paste into Excel or Word)">${ICON.copy}</button>` : ""}
      <button class="icon-btn" data-drop="${i}" title="Remove this table">${ICON.x}</button></div>`;
  if (t.kind === "regression") return modelCardHTML(t, i, f);
  if (t.kind === "error") {
    return `<article class="card" data-card="${i}"><div class="card-head"><div><span class="num">${i + 1}</span><h3>${esc(t.title)}</h3></div>${tools}</div>
      <div class="card-error">${esc(t.message)}</div></article>`;
  }
  let chart = "";
  if (open) {
    const spec = chartView(t.chart, S.chartType[t.row_var]);
    const opts = t.chart.options || [t.chart.type];
    const picker = opts.length > 1 ? `<select class="select chart-type" data-chart-type="${i}" title="Chart type (the Excel export uses the same)">
        ${opts.map((o) => `<option value="${o}" ${o === spec.type ? "selected" : ""}>${CHART_NAMES[o] || o}${o === t.chart.type ? " (suggested)" : ""}</option>`).join("")}</select>` : "";
    chart = `<div class="chart-box" data-ci="${i}"><h5>Chart <span class="muted" style="text-transform:none;letter-spacing:0;font-weight:400">${esc(spec.measure || "")}</span>${picker}</h5>${chartHTML(spec)}</div>`;
  }
  const v = t.kind !== "mr" ? varByName(t.row_var) : null;
  const viewSwitch = v && numberLike(v) ? `<span class="segmented view-switch" title="How to show this numeric variable">
      <button data-view-var="${esc(v.name)}" data-mode="table" class="${v.view === "table" ? "on" : ""}" title="One row for each value">Full table</button>
      <button data-view-var="${esc(v.name)}" data-mode="summary" class="${v.view === "summary" ? "on" : ""}" title="N, mean, SD, median, mode, min, max">Summary</button>
      <button data-view-var="${esc(v.name)}" data-mode="groups" class="${v.view === "groups" ? "on" : ""}" title="Your own ranges, e.g. 1 to 4 members">Ranges…</button></span>` : "";
  // numbers in Columns get the same choice: one column per value, their average per row, or ranges
  const colVars = t.kind === "error" ? [] : cardOpts(t.row_var).cols.map(varByName).filter((c) => c && numberLike(c));
  const colSwitches = colVars.length ? `<div class="col-views">${colVars.map((c) => `
      <span class="cv-name">Columns: <b>${esc(c.title)}</b></span>
      <span class="segmented view-switch" title="How to use this number in the columns">
        <button data-view-var="${esc(c.name)}" data-mode="table" class="${c.view === "table" ? "on" : ""}" title="One column for each value">Full table</button>
        <button data-view-var="${esc(c.name)}" data-mode="summary" class="${c.view === "summary" ? "on" : ""}" title="Its average, median, SD … for each row">Summary</button>
        <button data-view-var="${esc(c.name)}" data-mode="groups" class="${c.view === "groups" ? "on" : ""}" title="One column for each of your ranges, e.g. 20 to 29 years">Ranges…</button></span>`).join("")}</div>` : "";
  return `<article class="card ${f.table ? "" : "excluded"}" data-card="${i}">
    <div class="card-head"><div><span class="num">${i + 1}</span><h3>${esc(t.title)}</h3><span class="sub">${esc(t.subtitle)}</span></div>${viewSwitch}${tools}</div>
    ${cardOptsHTML(t, i)}
    ${colSwitches}
    <div class="card-body"><div class="table-wrap">${tableHTML(t)}</div>${chart}</div>
    ${t.notes && t.notes.length ? `<div class="notes">${t.notes.map(esc).join(" ")}</div>` : ""}
    ${t.interpretation && t.interpretation.length ? `<div class="reading"><div class="sec-title">What this shows ${incBox(i, "reading", f.reading, "Put this explanation in the Excel file")}</div><ul>${t.interpretation.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div>` : ""}
    ${testsHTML(t, i)}
  </article>`;
}

// a regression result: its table of terms, how well the model fits, the reading and any cautions
function modelCardHTML(t, i, f) {
  const tools = `<div class="tools">
      <button class="tb" data-edit-model="${i}" title="Change the outcome or the explaining variables">${ICON.edit || ""}<span>Edit model</span></button>
      <select class="select export-sel" data-export="${i}" title="What goes into the Excel file">
        <option value="table" ${f.table ? "selected" : ""}>Export: table</option>
        <option value="none" ${!f.table ? "selected" : ""}>Don't export</option></select>
      <button class="icon-btn" data-copy="${i}" title="Copy this table (paste into Excel or Word)">${ICON.copy}</button>
      <button class="icon-btn" data-drop="${i}" title="Remove this model">${ICON.x}</button></div>`;
  return `<article class="card model-card ${f.table ? "" : "excluded"}" data-card="${i}">
    <div class="card-head"><div><span class="num">${i + 1}</span><h3>${esc(t.title)}</h3><span class="sub">${esc(t.subtitle)}</span></div>${tools}</div>
    <div class="card-body"><div class="table-wrap">${tableHTML(t)}</div></div>
    <div class="notes">${t.notes.map((n) => `<div>${esc(n)}</div>`).join("")}</div>
    ${(t.warnings || []).length ? `<div class="model-warn">${t.warnings.map((w) => `<div class="warn">${esc(w)}</div>`).join("")}</div>` : ""}
    <div class="reading"><div class="sec-title">What this shows ${incBox(i, "reading", f.reading, "Put this explanation in the Excel file")}</div><ul>${t.interpretation.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div>
  </article>`;
}

function tableHTML(t) {
  const counts = t.value_type === "counts";
  const { display, pct } = t.kind === "regression" ? { display: S.display, pct: S.pct } : cardOpts(t.row_var);
  const per = counts && display === "both" ? 2 : 1;
  const groups = t.groups;
  const gstart = groups.map((g, j) => j > 0 && g !== groups[j - 1]);
  const isFreq = (t.kind === "frequency" || t.kind === "mr") && !t.col_vars.length;
  const heat = PREFS.heat && counts && (t.kind === "crosstab" || t.kind === "mr") && t.col_vars.length && display !== "n";
  const header = t.header.filter((row) => row.some((c) => c.text));
  const needSub = counts && (per === 2 || !t.col_vars.length);
  // Nested columns (District › Date): each outer category gets a rule under its name that spans
  // its own columns, and a thin line separates it from the next one, so it is clear which inner
  // columns belong to which outer category. In the app only; the Excel export is unchanged.
  const nestedCols = t.nested && t.col_vars.length > 1;
  const isParentRow = (row, li) => nestedCols && li < header.length - 1 && !row.some((c) => c.var);
  header.forEach((row, li) => {
    if (!isParentRow(row, li)) return;
    let pos = 0;
    row.slice(1).forEach((c) => { if (pos > 0 && !c.total) gstart[pos] = true; pos += c.span; });
  });
  let h = "<thead>";
  header.forEach((row, li) => {
    const last = li === header.length - 1 && !needSub;
    const parentRow = isParentRow(row, li);
    h += `<tr${parentRow ? ' class="parents"' : ""}>`;
    h += `<th class="stub">${last ? esc(t.stub) : ""}</th>`;
    let pos = 0;
    row.slice(1).forEach((c) => {
      const cls = [c.var ? "varh" : "", gstart[pos] ? "gstart" : "", parentRow && c.text && !c.total ? "parent" : ""].join(" ");
      h += `<th colspan="${c.span * per}" class="${cls}">${esc(c.text)}</th>`;
      pos += c.span;
    });
    h += "</tr>";
  });
  if (needSub) {
    h += `<tr><th class="stub">${esc(t.stub)}</th>`;
    groups.forEach((g, j) => {
      const gs = gstart[j] ? " gstart" : "";
      if (per === 2) h += `<th class="sub${gs}">N</th><th class="sub">%</th>`;
      else h += `<th class="sub${gs}">${display === "n" ? "N" : "%"}</th>`;
    });
    h += "</tr>";
  }
  h += "</thead><tbody>";
  const statKeys = t.stat_columns;
  const optTest = (t.test_results || []).find((x) => x.test === "mr_chi2");
  const differs = new Set(optTest ? optTest.options.filter((o) => o.significant).map((o) => o.label) : []);
  for (const r of t.rows) {
    if (r.type === "group") { h += `<tr class="group"><td class="lbl" colspan="${1 + r.cells.length * per}">${esc(r.label)}</td></tr>`; continue; }
    const mark = differs.has(r.label) ? `<sup class="sig-mark" title="Differs between the groups of ${esc(optTest.col_title)} (adjusted p below ${optTest.alpha})">*</sup>` : "";
    h += `<tr class="${r.type}"><td class="lbl${r.indent ? " indent" : ""}" title="${esc(r.label)}">${esc(r.label)}${mark}</td>`;
    r.cells.forEach((c, j) => {
      const gs = gstart[j] ? " gstart" : "";
      if (counts) {
        const p = c[pct === "c" || isFreq ? "c" : pct];
        const bg = heat && r.type === "cat" && groups[j] !== 0 && p ? ` style="background:rgba(var(--heat),${Math.min(0.34, (p / 100) * 0.44).toFixed(3)})"` : "";
        if (display !== "pct") h += `<td class="${gs}"${display === "n" ? bg : ""}>${fmtN(c.n)}</td>`;
        if (display !== "n") h += `<td class="p${display === "pct" ? gs : ""}"${bg}>${fmtP(p)}</td>`;
      } else {
        const sig = r.sig && j === r.cells.length - 1 ? " sig" : "";
        h += `<td class="${gs}${sig}">${fmtStat(c.value, r.stat || (statKeys ? statKeys[j] : ""))}</td>`;
      }
    });
    h += "</tr>";
  }
  return `<table class="qt">${h}</tbody></table>`;
}

// ---------------------------------------------------------------- charts (SVG)
const PALETTE = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
};
const colors = () => PALETTE[document.documentElement.dataset.theme === "dark" ? "dark" : "light"];
function niceMax(v) {
  if (!(v > 0)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.2, 1.6, 2, 2.4, 3, 4, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}
const fmtV = (v, unit) => (v === null || v === undefined ? "–" : unit === "%" ? `${(Math.round(v * 10) / 10).toFixed(1)}%` : Math.abs(v) >= 1000 ? nf0.format(v) : nf2.format(v));
const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

const CHART_NAMES = { bar: "Bar", column: "Column", stacked: "Stacked bar (100%)", stacked_col: "Stacked column (100%)",
  pie: "Pie", donut: "Donut", line: "Line", hist: "Histogram" };

// the spec drawn as another of its types (same rules as charts.view in the engine)
function chartView(spec, kind) {
  const opts = spec.options || [spec.type];
  kind = opts.includes(kind) ? kind : spec.type === "grouped" ? "bar" : spec.type;
  const out = { ...spec, type: kind };
  if ((spec.transpose || []).includes(kind)) {
    out.categories = spec.series.map((s) => s.name);
    out.series = spec.categories.map((c, i) => ({ name: c, values: spec.series.map((s) => s.values[i]) }));
    out.note = "";
  }
  if (kind === "pie" || kind === "donut") out.series = out.series.slice(0, 1);
  return out;
}

// fit: the height (px) the drawing may use, so the chart is about as tall as the table beside it
function chartHTML(spec, fit = 0) {
  const C = colors();
  const fs = Math.max(10.5, (parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--fs")) || 12) - 1);
  const charW = fs * 0.56;
  let W = 460;
  const wrap = (html) => `<div class="chart-draw" style="width:${W}px">${html}</div>`;
  const unit = spec.unit;
  const series = spec.series, cats = spec.categories;
  const legend = series.length > 1 ? `<div class="legend">${series.map((s, k) => `<span><i style="background:${C[k % C.length]}"></i>${esc(s.name)}</span>`).join("")}</div>` : "";
  const note = spec.note ? `<div class="chart-note">${esc(spec.note)}</div>` : "";
  const tipText = (cat, s, v) => `<b>${esc(cat)}</b>${series.length > 1 ? ` · ${esc(s)}` : ""}: ${fmtV(v, unit)}`;
  const svg = (H, g) => `<svg class="chart" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${g}</svg>`;

  if (spec.type === "pie" || spec.type === "donut") {
    const vals = series[0].values.map((v) => Math.max(0, v || 0)), sum = vals.reduce((a, b) => a + b, 0) || 1;
    const step = Math.round(fs * 1.75);
    const R = Math.round(Math.max(48, Math.min(84, fit ? (fit - 6) / 2 : 70)));
    const H = Math.max(2 * R + 6, cats.length * step + 6);
    const cx = R + 3, cy = H / 2, r0 = spec.type === "donut" ? R * 0.58 : 0;
    const pt = (a, r) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
    let a = 0, g = "";
    vals.forEach((v, i) => {
      if (!v) return;
      const a1 = a + (2 * Math.PI * v) / sum, big = a1 - a > Math.PI ? 1 : 0;
      const [x0, y0] = pt(a, R), [x1, y1] = pt(Math.min(a1, a + 2 * Math.PI - 1e-4), R);
      let d = `M${x0},${y0} A${R},${R} 0 ${big} 1 ${x1},${y1}`;
      if (r0) { const [x2, y2] = pt(Math.min(a1, a + 2 * Math.PI - 1e-4), r0), [x3, y3] = pt(a, r0); d += ` L${x2},${y2} A${r0},${r0} 0 ${big} 0 ${x3},${y3} Z`; }
      else d += ` L${cx},${cy} Z`;
      g += `<path class="mark" data-tip="${esc(tipText(cats[i], "", v))}" d="${d}" fill="${C[i % C.length]}" stroke="var(--panel)" stroke-width="2"/>`;
      a = a1;
    });
    // legend with values, right beside the circle; the chart is only as wide as that
    const labs = cats.map((c) => clip(String(c), 30));
    const lx = 2 * R + 24, ly = cy - ((cats.length - 1) * step) / 2;
    const vx = lx + 16 + Math.max(...labs.map((c) => c.length)) * charW + 14 + 6 * charW;
    W = Math.ceil(vx + 2);
    labs.forEach((c, i) => {
      const y = ly + i * step;
      g += `<rect x="${lx}" y="${y - fs / 2 - 0.5}" width="10" height="10" rx="2" fill="${C[i % C.length]}"/>`
        + `<text class="lab" x="${lx + 16}" y="${y + fs * 0.36}">${esc(c)}</text>`
        + `<text x="${vx}" y="${y + fs * 0.36}" text-anchor="end">${fmtV(series[0].values[i], unit)}</text>`;
    });
    return wrap(svg(H, g) + note);
  }

  if (spec.type === "column" || spec.type === "stacked_col" || spec.type === "line") {
    const stacked = spec.type === "stacked_col", line = spec.type === "line", k = series.length, n = cats.length;
    const H = fit ? Math.round(Math.max(150, Math.min(250, fit))) : 210;
    const padL = 38, padR = 6, padT = 16;
    const every = Math.ceil(n / Math.max(1, Math.floor((W - padL) / 46)));
    const bw = (W - padL - padR) / n, maxChars = Math.max(3, Math.floor((bw * every - 4) / charW));
    const labLines = cats.map((c) => twoLines(String(c), maxChars));
    const padB = labLines.some((l) => l.length > 1) ? 22 + 2 * fs : 20 + fs, plotH = H - padT - padB;
    const all = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined);
    const max = stacked ? 100 : niceMax(Math.max(...all, 0));
    const y = (v) => padT + plotH * (1 - (v || 0) / max);
    let g = "";
    for (let q = 0; q <= 4; q++) {
      const yy = padT + plotH * (1 - q / 4);
      g += `<line class="grid" x1="${padL}" x2="${W - padR}" y1="${yy}" y2="${yy}"/><text x="${padL - 4}" y="${yy + 3.5}" text-anchor="end">${stacked ? (25 * q) + "%" : unit === "%" || max < 10 ? fmtV((max * q) / 4, unit).replace(".0%", "%") : nf0.format((max * q) / 4)}</text>`;
    }
    cats.forEach((c, i) => {
      if (i % every !== 0) return;
      const x = padL + i * bw + bw / 2;
      g += `<text class="lab" x="${x}" y="${H - padB + fs + 3}" text-anchor="middle">${labLines[i].map((l, j) => `<tspan x="${x}" dy="${j ? fs + 1 : 0}">${esc(l)}</tspan>`).join("")}</text>`;
    });
    const showVals = k === 1 && n <= 16;
    if (line) {
      series.forEach((s, j) => {
        const pts = s.values.map((v, i) => [padL + i * bw + bw / 2, y(v)]);
        g += `<polyline points="${pts.map((p) => p.join(",")).join(" ")}" fill="none" stroke="${C[j % C.length]}" stroke-width="2" stroke-linejoin="round"/>`;
        pts.forEach(([px, py], i) => {
          g += `<circle class="mark" data-tip="${esc(tipText(cats[i], s.name, s.values[i]))}" cx="${px}" cy="${py}" r="${n > 30 ? 2 : 3.5}" fill="${C[j % C.length]}" stroke="var(--panel)" stroke-width="1.5"/>`;
          if (showVals && n <= 12) g += `<text x="${px}" y="${py - 7}" text-anchor="middle">${fmtV(s.values[i], unit)}</text>`;
        });
      });
    } else if (stacked) {
      const cw = Math.min(46, bw * 0.62);
      cats.forEach((c, i) => {
        let base = 0;
        series.forEach((s, j) => {
          const v = s.values[i] || 0, top = y(base + v), h = y(base) - top;
          if (h > 0) g += `<rect class="mark" data-tip="${esc(tipText(c, s.name, v))}" x="${padL + i * bw + (bw - cw) / 2}" y="${top + (base ? 0 : 0)}" width="${cw}" height="${Math.max(0.5, h - 1)}" fill="${C[j % C.length]}"/>`;
          base += v;
        });
      });
    } else {
      const inner = Math.min(bw * 0.74, k * 26), cw = inner / k;
      cats.forEach((c, i) => {
        series.forEach((s, j) => {
          const v = s.values[i], top = y(v), x = padL + i * bw + (bw - inner) / 2 + j * cw;
          g += `<rect class="mark" data-tip="${esc(tipText(c, s.name, v))}" x="${x + (k > 1 ? 0.5 : 0)}" y="${top}" width="${Math.max(1, cw - (k > 1 ? 1 : 0))}" height="${Math.max(0, padT + plotH - top)}" rx="2" fill="${C[j % C.length]}"/>`;
          if (showVals) g += `<text x="${x + cw / 2}" y="${top - 4}" text-anchor="middle">${fmtV(v, unit)}</text>`;
        });
      });
    }
    g += `<line class="axis" x1="${padL}" x2="${W - padR}" y1="${padT + plotH}" y2="${padT + plotH}"/>`;
    return wrap(svg(H, g) + legend + note);
  }

  if (spec.type === "hist") {
    const H = fit ? Math.round(Math.max(130, Math.min(230, fit))) : 170, padL = 34, padB = 30, padT = 8;
    const vals = series[0].values, max = niceMax(Math.max(...vals));
    const bw = (W - padL - 6) / vals.length;
    let g = "";
    for (let t = 0; t <= 4; t++) {
      const y = padT + (H - padT - padB) * (1 - t / 4);
      g += `<line class="grid" x1="${padL}" x2="${W - 4}" y1="${y}" y2="${y}"/><text x="${padL - 4}" y="${y + 3.5}" text-anchor="end">${fmtV((max * t) / 4, unit).replace(".0%", "%")}</text>`;
    }
    vals.forEach((v, i) => {
      const h = ((H - padT - padB) * v) / max;
      g += `<rect class="mark" data-tip="${esc(tipText(cats[i], "", v))}" x="${padL + i * bw + 1}" y="${H - padB - h}" width="${Math.max(1, bw - 2)}" height="${h}" rx="1.5" fill="${C[0]}"/>`;
    });
    const edges = cats.map((c) => c.split("–")[0]).concat([cats[cats.length - 1].split("–")[1]]);
    const step = Math.ceil(edges.length / 6);
    edges.forEach((e, i) => { if (i % step === 0 || i === edges.length - 1) g += `<text x="${padL + i * bw}" y="${H - padB + 13}" text-anchor="middle">${esc(e)}</text>`; });
    g += `<line class="axis" x1="${padL}" x2="${W - 4}" y1="${H - padB}" y2="${H - padB}"/>`;
    return wrap(svg(H, g) + note);
  }

  if (spec.type === "stacked") {
    const labW = Math.min(150, Math.max(...cats.map((c) => c.length)) * charW + 8);
    const barH = 14, step = 22, padT = 4, H = padT + cats.length * step + 16;
    const x0 = labW, x1 = W - 8, span = x1 - x0;
    let g = "";
    [0, 25, 50, 75, 100].forEach((t) => {
      const x = x0 + (span * t) / 100;
      g += `<line class="grid" x1="${x}" x2="${x}" y1="${padT}" y2="${H - 16}"/><text x="${x}" y="${H - 4}" text-anchor="middle">${t}%</text>`;
    });
    cats.forEach((c, i) => {
      const y = padT + i * step + (step - barH) / 2;
      g += `<text class="lab" x="${labW - 6}" y="${y + barH / 2 + 3.5}" text-anchor="end">${esc(clip(c, 26))}</text>`;
      let x = x0;
      series.forEach((s, k) => {
        const v = s.values[i] || 0, w = (span * v) / 100;
        if (w > 0) g += `<rect class="mark" data-tip="${esc(tipText(c, s.name, v))}" x="${x + (x > x0 ? 1 : 0)}" y="${y}" width="${Math.max(0.5, w - (x > x0 ? 2 : 1))}" height="${barH}" fill="${C[k]}"/>`;
        x += w;
      });
    });
    return wrap(svg(H, g) + legend + note);
  }

  // horizontal bars: one series ("bar", "column") or several side by side ("grouped")
  const k = series.length;
  const labW = Math.min(170, Math.max(...cats.map((c) => c.length)) * charW + 8);
  const barH = k > 1 ? 7 : 13, gap = k > 1 ? 1 : 0, groupH = k * barH + (k - 1) * gap, step = groupH + (k > 1 ? 9 : 8);
  const padT = 4, H = padT + cats.length * step + 16;
  const all = series.flatMap((s) => s.values).filter((v) => v !== null && v !== undefined);
  const max = niceMax(Math.max(...all, 0));
  const valW = 42, x0 = labW, x1 = W - valW, span = x1 - x0;
  let g = "";
  for (let t = 0; t <= 4; t++) {
    const x = x0 + (span * t) / 4;
    g += `<line class="grid" x1="${x}" x2="${x}" y1="${padT}" y2="${H - 16}"/><text x="${x}" y="${H - 4}" text-anchor="middle">${unit === "%" || max < 10 ? fmtV((max * t) / 4, unit).replace(".0%", "%") : nf0.format((max * t) / 4)}</text>`;
  }
  cats.forEach((c, i) => {
    const y = padT + i * step + (step - groupH) / 2;
    g += `<text class="lab" x="${labW - 6}" y="${y + groupH / 2 + 3.5}" text-anchor="end">${esc(clip(c, 28))}</text>`;
    series.forEach((s, j) => {
      const v = s.values[i], w = v ? (span * v) / max : 0, yy = y + j * (barH + gap);
      g += `<rect class="mark" data-tip="${esc(tipText(c, s.name, v))}" x="${x0}" y="${yy}" width="${Math.max(0, w)}" height="${barH}" rx="2" fill="${C[j]}"/>`;
      if (k === 1) g += `<text x="${x0 + w + 4}" y="${yy + barH / 2 + 3.5}">${fmtV(v, unit)}</text>`;
    });
  });
  g += `<line class="axis" x1="${x0}" x2="${x0}" y1="${padT}" y2="${H - 16}"/>`;
  return wrap(svg(H, g) + legend + note);
}

// a label in at most two lines of n characters (the second clipped)
function twoLines(text, n) {
  if (text.length <= n) return [text];
  const words = text.split(" ");
  let first = "";
  while (words.length && (first ? first.length + 1 : 0) + words[0].length <= n) first += (first ? " " : "") + words.shift();
  if (!first) return [clip(text, n)];
  return [first, clip(words.join(" "), n)];
}

// size each open chart to the table beside it (measured once the cards are on screen)
function fitCharts(area) {
  area.querySelectorAll(".card-body").forEach((body) => {
    const box = body.querySelector(".chart-box[data-ci]"), tw = body.querySelector(".table-wrap");
    if (!box || !tw) return;
    const t = S.results[+box.dataset.ci];
    if (!t || !t.chart) return;
    const fit = tw.offsetHeight - box.querySelector("h5").offsetHeight - 4;
    const draw = box.querySelector(".chart-draw");
    if (draw) draw.outerHTML = chartHTML(chartView(t.chart, S.chartType[t.row_var]), fit);
  });
}

// ---------------------------------------------------------------- tests
const testKey = (s) => `${s.test}|${s.row}|${s.col || ""}`;

function testsHTML(t, i) {
  const sugg = t.tests || [];
  if (!sugg.length) return "";
  const done = new Map((t.test_results || []).map((r) => [r._key, r]));
  const pills = sugg.filter((s) => !done.has(testKey(s))).map((s) => `
    <button class="test-pill ${s.primary ? "" : "alt"}" data-test="${i}" data-key="${esc(testKey(s))}">
      <span class="play">${ICON.play}</span>
      <span><b>${s.primary ? "Run " : ""}${esc(s.name)}</b><small>${esc(s.why)}</small></span>
    </button>`).join("");
  const results = (t.test_results || []).map(resultHTML).join("");
  const anyPrimaryLeft = sugg.some((s) => s.primary && !done.has(testKey(s)));
  const f = flagsOf(t);
  return `<div class="tests"><div class="sec-title">${results ? "Statistical tests" : anyPrimaryLeft ? "Suggested test" : "Optional test"}
    ${results ? incBox(i, "tests", f.tests, "Put the test results in the Excel file") : ""}</div>
    ${results}${pills ? `<div class="test-pills" style="${results ? "margin-top:6px" : ""}">${pills}</div>` : ""}</div>`;
}

function resultHTML(r) {
  const stats = [];
  if (r.statistic_label && r.statistic !== null) stats.push(`${esc(r.statistic_label)} = <b>${r.statistic.toFixed(r.test === "correlation" ? 3 : 2)}</b>`);
  if (r.df !== null && r.df !== undefined && r.df !== "") stats.push(`df = <b>${esc(r.df)}</b>`);
  if (r.test === "mr_chi2") stats.push(`options tested = <b>${r.n_tested}</b>`, `differ = <b>${r.n_sig}</b>`, `smallest adjusted p = <b>${fmtPv(r.p)}</b>`);
  else stats.push(`p = <b>${fmtPv(r.p)}</b>`);
  if (r.effect !== null && r.effect !== undefined && r.effect_label !== r.statistic_label) stats.push(`${esc(r.effect_label)} = <b>${Math.abs(r.effect).toFixed(2)}</b>${r.effect_words ? ` (${esc(r.effect_words)})` : ""}`);
  if (r.spearman !== undefined && r.spearman !== null) stats.push(`Spearman ρ = <b>${r.spearman.toFixed(3)}</b>`);
  stats.push(`N = <b>${fmtN(r.n)}</b>`);
  return `<div class="test-result">
    <div class="verdict ${r.significant ? "sig" : "ns"}"><span class="dot"></span>${esc(verdictText(r))}<span class="tname">${esc(r.name)}</span>
      ${r.how && r._key ? `<button class="how-btn" data-how="${esc(r._key)}" title="How this test was worked out">i</button>` : ""}</div>
    <div class="test-body">
      <div class="test-stats">${stats.join("<span>·</span>")}</div>
      <ul>${r.interpretation.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
      ${r.options ? optionTestsHTML(r) : ""}
      ${(r.warnings || []).map((w) => `<div class="warn">${esc(w)}</div>`).join("")}
    </div></div>`;
}

// one row per option of a multiple response question: its share in each group and the adjusted p
function optionTestsHTML(r) {
  const head = `<tr><th class="stub">Option</th>${r.groups.map((g) => `<th>${esc(g)}</th>`).join("")}<th>χ²</th><th>Adjusted p</th></tr>`;
  const rows = r.options.map((o) => `<tr class="${o.significant ? "sig" : ""}">
      <td class="lbl" title="${esc(o.label)}">${esc(o.label)}${o.significant ? '<sup class="sig-mark">*</sup>' : ""}</td>
      ${o.pct.map((v) => `<td>${fmtP(v)}</td>`).join("")}
      <td>${o.statistic === null ? (o.method === "fisher" ? "Fisher" : "–") : o.statistic.toFixed(2)}</td>
      <td>${o.p_adj === null ? `<span class="muted">${esc(o.note || "–")}</span>` : fmtPv(o.p_adj)}</td></tr>`).join("");
  return `<table class="qt option-tests"><thead>${head}</thead><tbody>${rows}</tbody></table>
    <div class="muted small">* differs between the groups (adjusted p below ${r.alpha}). Fisher's exact test is used where few people chose an option.</div>`;
}

// the (i) next to a test: what it asks and each step of the calculation with this table's numbers
function howDialog(r) {
  const h = r.how;
  const tbl = (t) => `<div class="how-table"><table class="qt"><thead><tr>${t.head.map((c, k) => `<th class="${k ? "" : "stub"}">${esc(c)}</th>`).join("")}</tr></thead>
    <tbody>${t.rows.map((row) => `<tr>${row.map((c, k) => `<td class="${k ? "" : "lbl"}">${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
  const steps = h.steps.map((s, k) => `<li><div class="how-h"><span class="how-n">${k + 1}</span>${esc(s.h)}</div>
      ${s.text ? `<p>${esc(s.text)}</p>` : ""}
      ${s.formula ? `<div class="how-f">${s.formula.map((f) => `<div>${esc(f)}</div>`).join("")}</div>` : ""}
      ${s.table ? tbl(s.table) : ""}</li>`).join("");
  modal(dlg(`How this test was worked out`, `
    <div class="how-q"><b>${esc(h.question)}</b><span>${esc(r.name)}</span></div>
    <ol class="how-steps">${steps}</ol>
    <p class="hint">Numbers are rounded for display; the test itself uses the exact values. Tests use the unweighted data.</p>`,
  `<button class="btn btn-primary" data-close>Close</button>`), null, null, "wide");
}

function verdictText(r) {
  const sig = r.significant;
  switch (r.test) {
    case "chi2": case "fisher": return sig ? "Related: a real association" : "No clear relationship";
    case "gof": return sig ? "Answers are not equally common" : "Answers are about equally common";
    case "cochran": return sig ? "Options are not equally popular" : "Options are about equally popular";
    case "mr_chi2": return sig ? `${r.n_sig} of ${r.n_tested} options differ between groups` : "No option differs clearly between groups";
    case "correlation": return sig ? "A real relationship" : "No clear relationship";
    default: return sig ? "A real difference between groups" : "No clear difference between groups";
  }
}

async function runTest(t, s) {
  const res = (await api("/api/test", { test: s.test, row: s.row, col: s.col })).result;
  res._key = testKey(s); res._spec = { test: s.test, row: s.row, col: s.col };
  S.testCache[res._key] = res;
  t.test_results = [...(t.test_results || []).filter((r) => r._key !== res._key), res];
}

async function runAllTests() {
  status("Running suggested tests…");
  let n = 0;
  for (const t of S.results) {
    for (const s of (t.tests || []).filter((x) => x.primary && !S.testCache[testKey(x)])) {
      try { await runTest(t, s); n++; } catch (e) { /* shown per table when run by hand */ }
    }
  }
  status(`Ran ${plural(n, "test")}`);
  renderResults();
}

function wireCards(area) {
  $("#tip").hidden = true; // the mark under the pointer may have just been redrawn
  fitCharts(area);
  area.querySelectorAll("[data-opts]").forEach((bar) => {
    const i = +bar.dataset.opts, t = S.results[i];
    const redraw = () => { const card = area.querySelector(`[data-card="${i}"]`); if (card) { card.outerHTML = cardHTML(t, i); wireCards(area); } };
    bar.querySelectorAll("[data-co]").forEach((b) => b.onclick = () => { setCardOpt(t.row_var, b.dataset.co, b.dataset.v); redraw(); });
    const miss = bar.querySelector("[data-co-miss]");
    if (miss) miss.onchange = () => { setCardOpt(t.row_var, "missing", miss.checked); rebuild(); };
    bar.querySelector("[data-co-cols]").onclick = () => cardColsDialog(t);
    const reset = bar.querySelector("[data-co-reset]");
    if (reset) reset.onclick = () => {
      const had = S.cardOpts[t.row_var] || {};
      delete S.cardOpts[t.row_var];
      if ("cols" in had || "missing" in had) rebuild(); else redraw();
    };
  });
  area.querySelectorAll("[data-how]").forEach((b) => b.onclick = () => {
    const r = S.testCache[b.dataset.how];
    if (r && r.how) howDialog(r);
  });
  area.querySelectorAll("[data-flag]").forEach((c) => c.onchange = () => {
    const t = S.results[+c.dataset.cardI];
    flagsOf(t)[c.dataset.flag] = c.checked;
    if (c.dataset.flag === "table") { renderResults(); renderToolbarState(); $("#export-btn").disabled = !S.results.some((x) => x.kind !== "error" && flagsOf(x).table); }
  });
  area.querySelectorAll("[data-view-var]").forEach((b) => b.onclick = () => {
    if (b.dataset.mode === "groups") return groupsDialog(b.dataset.viewVar);
    setVarView(b.dataset.viewVar, { mode: b.dataset.mode });
  });
  area.querySelectorAll("[data-export]").forEach((sel) => sel.onchange = () => {
    const f = flagsOf(S.results[+sel.dataset.export]);
    f.table = sel.value !== "none";
    if (f.table) f.what = sel.value;
    renderResults(); renderToolbarState();
    $("#export-btn").disabled = !S.results.some((x) => x.kind !== "error" && flagsOf(x).table);
  });
  area.querySelectorAll("[data-chart]").forEach((b) => b.onclick = () => {
    const t = S.results[+b.dataset.chart];
    const open = PREFS.charts || S.chartOpen[t.row_var];
    if (PREFS.charts && open) { PREFS.charts = false; savePrefs(); S.results.forEach((x) => { S.chartOpen[x.row_var] = x !== t; }); }
    else S.chartOpen[t.row_var] = !open;
    renderResults(); renderMenubar(); render();
  });
  area.querySelectorAll("[data-chart-type]").forEach((sel) => sel.onchange = () => {
    const i = +sel.dataset.chartType, t = S.results[i];
    S.chartType[t.row_var] = sel.value;
    const card = area.querySelector(`[data-card="${i}"]`);
    if (card) { card.outerHTML = cardHTML(t, i); wireCards(area); }
  });
  area.querySelectorAll("[data-copy]").forEach((b) => b.onclick = () => copyTables([S.results[+b.dataset.copy]]));
  area.querySelectorAll("[data-edit-model]").forEach((b) => b.onclick = () => {
    const t = S.results[+b.dataset.editModel];
    regressionDialog(t.spec, S.models.indexOf(t));
  });
  area.querySelectorAll("[data-drop]").forEach((b) => b.onclick = () => {
    const t = S.results[+b.dataset.drop];
    S.results.splice(+b.dataset.drop, 1);
    if (t && t.kind === "regression") { S.models = S.models.filter((m) => m !== t); renderAnalyze(); renderToolbarState(); return; }
    if (t && S.rows.includes(t.row_var) && !S.results.some((x) => x.row_var === t.row_var)) S.rows = S.rows.filter((n) => n !== t.row_var);
    renderAnalyze(); renderVarList(); renderToolbarState();
  });
  area.querySelectorAll("[data-test]").forEach((b) => b.onclick = async () => {
    const t = S.results[+b.dataset.test];
    const s = t.tests.find((x) => testKey(x) === b.dataset.key);
    b.classList.add("busy");
    try { await runTest(t, s); } catch (e) { fail(e); }
    const card = area.querySelector(`[data-card="${b.dataset.test}"]`);
    if (card) { card.outerHTML = cardHTML(t, +b.dataset.test); wireCards(area); }
  });
}

// ---------------------------------------------------------------- numeric variables: full table, summary or ranges
// stored as numbers, and the numbers mean amounts (not codes such as 1 = Male)
// (the engine decides: no value labels, or only a few labelled special answers such as -99 "Don't know")
const numberLike = (v) => v.numeric_storage && !v.binary && v.kind !== "text" && v.kind !== "date" && (v.kind === "numeric" || v.amounts);

async function setVarView(name, body) {
  try {
    S.ds = (await api(`/api/variable/${encodeURIComponent(name)}/view`, body)).dataset;
    S.testCache = {};
    if (S.view === "analyze") rebuild(); else render();
    return true;
  } catch (e) { fail(e); return false; }
}

function suggestRanges(lo, hi, whole, k) {
  const out = [];
  if (whole) {
    const n = Math.max(1, Math.min(k, hi - lo + 1)), size = Math.ceil((hi - lo + 1) / n);
    for (let a = lo; a <= hi; a += size) out.push({ min: a, max: Math.min(hi, a + size - 1) });
  } else {
    const w = (hi - lo) / k, r = (x) => Math.round(x * 100) / 100;
    for (let i = 0; i < k; i++) out.push({ min: r(lo + i * w), max: i === k - 1 ? r(hi) : r(lo + (i + 1) * w - 0.01) });
  }
  return out.map((g) => ({ ...g, label: `${g.min} to ${g.max}`, auto: true }));
}

async function groupsDialog(name) {
  let v;
  try { v = await api(`/api/variable/${encodeURIComponent(name)}`); } catch (e) { return fail(e); }
  if (!v.range) return toast("This variable has no numbers, so there is nothing to group into ranges.", "notice");
  const [lo, hi] = v.range;
  let rows = (v.groups || []).map((g) => ({ ...g, auto: g.label === `${g.min} to ${g.max}` }));
  if (!rows.length) rows = suggestRanges(lo, hi, v.whole, 4);
  const draw = (m) => {
    $("#g-rows", m).innerHTML = rows.map((g, i) => `
      <div class="g-row" data-i="${i}">
        <input class="input mono" data-k="min" value="${esc(g.min)}" inputmode="decimal" aria-label="From">
        <span class="muted">to</span>
        <input class="input mono" data-k="max" value="${esc(g.max)}" inputmode="decimal" aria-label="To">
        <input class="input" data-k="label" value="${esc(g.label)}" placeholder="Label, e.g. 1 to 4 members" aria-label="Label">
        <button class="icon-btn" data-del="${i}" title="Remove this range">${ICON.x}</button>
      </div>`).join("");
    m.querySelectorAll(".g-row input").forEach((inp) => inp.oninput = () => {
      const g = rows[+inp.closest(".g-row").dataset.i], k = inp.dataset.k;
      g[k] = inp.value;
      if (k === "label") g.auto = false;
      else if (g.auto) { g.label = `${g.min} to ${g.max}`; inp.closest(".g-row").querySelector("[data-k=label]").value = g.label; }
    });
    m.querySelectorAll("[data-del]").forEach((b) => b.onclick = () => { rows.splice(+b.dataset.del, 1); draw(m); });
  };
  modal(dlg(`Ranges for ${esc(v.name)}`, `
    <p>${esc(v.title)} goes from <b>${esc(fmtStat(lo, v.whole ? "n" : ""))}</b> to <b>${esc(fmtStat(hi, v.whole ? "n" : ""))}</b>. Set each range's lowest and highest value (both included) and the label to show, e.g. 1 to 4 = “1 to 4 members”.</p>
    <div class="g-head"><span>From</span><span></span><span>To</span><span>Label</span><span></span></div>
    <div id="g-rows"></div>
    <div style="display:flex;gap:8px;align-items:center;margin-top:8px">
      <button class="btn btn-sm" id="g-add">Add a range</button>
      <span class="spacer" style="flex:1"></span>
      <span class="muted">Suggest</span><select class="select" id="g-k">${[2, 3, 4, 5, 6, 8, 10].map((k) => `<option ${k === 4 ? "selected" : ""}>${k}</option>`).join("")}</select>
      <button class="btn btn-sm" id="g-suggest">equal ranges</button>
    </div>
    <p class="hint">Values outside every range are left out of the table, with a note.</p>`,
  `${v.groups ? `<span class="left"><button class="link" id="g-off">Stop using ranges</button></span>` : ""}<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="g-ok">Use these ranges</button>`),
  (m) => {
    draw(m);
    $("#g-add", m).onclick = () => {
      const last = rows[rows.length - 1];
      const a = last ? +last.max + (v.whole ? 1 : 0.01) : lo;
      rows.push({ min: a, max: a, label: `${a} to ${a}`, auto: true }); draw(m);
      m.querySelector(".g-row:last-child [data-k=max]").focus();
    };
    $("#g-suggest", m).onclick = () => { rows = suggestRanges(lo, hi, v.whole, +$("#g-k", m).value); draw(m); };
    $("#g-off", m) && ($("#g-off", m).onclick = async () => { if (await setVarView(name, { mode: v.kind === "numeric" ? "summary" : "table" })) closeModal(); });
    $("#g-ok", m).onclick = async () => {
      const groups = rows.map((g) => ({ min: String(g.min).trim(), max: String(g.max).trim(), label: g.label }));
      if (await setVarView(name, { groups })) {
        closeModal();
        if (S.view === "data" && !S.rows.includes(name)) toast(`Tables of ${name} now use your ranges.`);
      }
    };
  }, null, "wide");
}

// ---------------------------------------------------------------- copy as text (pastes into Excel or Word as a table)
function tableText(t) {
  const counts = t.value_type === "counts";
  const isFreq = (t.kind === "frequency" || t.kind === "mr") && !t.col_vars.length;
  const lines = [t.title + (t.subtitle ? ` (${t.subtitle})` : "")];
  const { display, pct } = t.kind === "regression" ? { display: S.display, pct: S.pct } : cardOpts(t.row_var);
  const per = counts && display === "both" ? 2 : 1;
  t.header.filter((row) => row.some((c) => c.text)).forEach((row) => {
    const cells = [""];
    row.slice(1).forEach((c) => { cells.push(c.text); for (let k = 1; k < c.span * per; k++) cells.push(""); });
    lines.push(cells.join("\t"));
  });
  if (counts && per === 2) lines.push([t.stub].concat(t.groups.flatMap(() => ["N", "%"])).join("\t"));
  for (const r of t.rows) {
    const cells = [r.label];
    r.cells.forEach((c, j) => {
      if (counts) {
        const p = c[pct === "c" || isFreq ? "c" : pct];
        if (display !== "pct") cells.push(fmtN(c.n));
        if (display !== "n") cells.push(fmtP(p));
      } else cells.push(fmtStat(c.value, r.stat || (t.stat_columns ? t.stat_columns[j] : "")));
    });
    lines.push(cells.join("\t"));
  }
  (t.notes || []).forEach((n) => lines.push(n));
  return lines.join("\n");
}
async function copyTables(list) {
  if (!list.length) return toast("No tables to copy yet. Make a table first, or tick “Include in export” on one.", "notice");
  const text = list.map(tableText).join("\n\n");
  try { await navigator.clipboard.writeText(text); }
  catch (e) {
    const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
    document.execCommand("copy"); ta.remove();
  }
  toast(`Copied ${plural(list.length, "table")}. Paste into Excel or Word.`);
}

// ---------------------------------------------------------------- export
function exportDialog() {
  const list = S.results.filter((t) => t.kind !== "error" && flagsOf(t).table);
  if (!list.length) return toast("No tables to export yet. Make a table first, or tick “Include in export” on one.", "notice");
  let layout = "sheets";
  const mixed = list.some((t) => t.kind !== "regression" && cardOpts(t.row_var).display !== S.display);
  const shown = mixed ? "As chosen on each table" : { both: "Counts and percentages", n: "Counts only", pct: "Percentages only" }[S.display];
  const nRead = list.filter((t) => flagsOf(t).reading && (t.interpretation || []).length).length;
  const nTests = list.filter((t) => flagsOf(t).tests && (t.test_results || []).length).length;
  const nCharts = list.filter((t) => flagsOf(t).what !== "table" && t.chart).length;
  const nTables = list.filter((t) => flagsOf(t).what !== "chart").length;
  modal(dlg("Export to Excel", `
    <p>${plural(nTables, "table")} and ${plural(nCharts, "chart")} · shows ${esc(shown.toLowerCase())}, ${PREFS.decimals} decimal${PREFS.decimals === 1 ? "" : "s"}.<br>
      With ${nRead} explanation${nRead === 1 ? "" : "s"} and ${nTests} test result${nTests === 1 ? "" : "s"}. Choose table, chart or both on each table, and untick “Include in export” to leave an explanation or test out.</p>
    <div class="choice-list">
      <label class="choice on"><input type="radio" name="layout" value="sheets" checked><span><b>One sheet per table</b><small>Plus a contents sheet with links to each table.</small></span></label>
      <label class="choice"><input type="radio" name="layout" value="single"><span><b>All tables on one sheet</b><small>Easy to scroll, print or copy into a report.</small></span></label>
    </div>`, `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="do-export">${ICON.excel}<span>Save Excel file</span></button>`),
  (m) => {
    m.querySelectorAll("input[name=layout]").forEach((inp) => inp.onchange = () => {
      layout = inp.value; m.querySelectorAll(".choice").forEach((c) => c.classList.toggle("on", c.contains(inp)));
    });
    $("#do-export", m).onclick = () => { closeModal(); doExport(list, layout); };
  });
}

async function doExport(list, layout) {
  const base = (S.ds.name || "data").replace(/\.[^.]+$/, "").replace(/[\\/:*?"<>|·]+/g, " ").trim();
  const filename = `${base} - tables.xlsx`;
  const tables = list.map((t) => {
    const f = flagsOf(t);
    const o = t.kind === "regression" ? { display: S.display, pct: S.pct } : cardOpts(t.row_var);
    return { ...t, display: o.display, pct: o.pct, export_reading: f.reading, export_tests: f.tests, export_table: f.what !== "chart" || !t.chart,
      export_chart: !!(t.chart && f.what !== "table"), chart_type: t.chart ? chartView(t.chart, S.chartType[t.row_var]).type : null };
  });
  const body = { tables, display: S.display, pct: S.pct, layout, filename, decimals: PREFS.decimals };
  try {
    if (desktop()) {
      const path = await window.pywebview.api.save_path(filename, "xlsx", workFolder());
      if (!path) return;
      await api("/api/export", { ...body, path });
      status(`Exported ${plural(list.length, "table")} to ${path}`);
      toast(`Saved ${path.split(/[\\/]/).pop()}`, "", { label: "Show in folder", run: () => window.pywebview.api.open_folder(path) });
    } else {
      const r = await api("/api/export", body, { raw: true });
      download(await r.blob(), filename);
      toast(`Exported ${plural(list.length, "table")} to ${filename}`);
    }
  } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- dialogs
function prefsDialog() {
  const p = { ...PREFS };
  modal(dlg("Preferences", `
    <div class="pref-grid">
      <label>Theme</label><span class="segmented" id="pf-theme">${[["light", "Light"], ["dark", "Dark"], ["system", "Same as Windows"]].map(([k, t]) => `<button data-v="${k}" class="${p.theme === k ? "on" : ""}">${t}</button>`).join("")}</span>
      <label>Text size</label><span style="display:flex;align-items:center;gap:8px"><input type="range" id="pf-fs" min="10" max="16" step="1" value="${p.fs}"><span id="pf-fs-v" class="mono">${p.fs}px</span></span>
      <label>Percent decimals</label><span class="segmented" id="pf-dec">${[0, 1, 2].map((d) => `<button data-v="${d}" class="${p.decimals === d ? "on" : ""}">${d}</button>`).join("")}</span>
      <label>Charts</label><label class="check"><input type="checkbox" id="pf-charts" ${p.charts ? "checked" : ""}>Open the chart of every table automatically</label>
      <label></label><label class="check"><input type="checkbox" id="pf-cx" ${p.chartsExport ? "checked" : ""}>Export new tables as “table + chart”</label>
      <label>Crosstabs</label><label class="check"><input type="checkbox" id="pf-heat" ${p.heat ? "checked" : ""}>Highlight cells by their percentage</label>
    </div>
    <p class="hint" style="margin-top:12px">Saved on this computer. Shortcuts: Ctrl+= and Ctrl+- change the text size.</p>`,
  `<span class="left"><button class="link" id="pf-reset">Restore defaults</button></span><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="pf-ok">OK</button>`),
  (m) => {
    const seg = (id, key, num) => $(id, m).onclick = (e) => {
      const b = e.target.closest("button"); if (!b) return;
      p[key] = num ? +b.dataset.v : b.dataset.v;
      $(id, m).querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === b));
      if (key === "theme") { p.themeChosen = true; PREFS.theme = p.theme; applyPrefs(); }
    };
    seg("#pf-theme", "theme"); seg("#pf-dec", "decimals", true);
    $("#pf-fs", m).oninput = (e) => { p.fs = +e.target.value; $("#pf-fs-v", m).textContent = p.fs + "px"; PREFS.fs = p.fs; applyPrefs(); };
    $("#pf-reset", m).onclick = () => { Object.assign(PREFS, PREF_DEFAULTS); savePrefs(); applyPrefs(); closeModal(); render(); renderMenubar(); };
    $("#pf-ok", m).onclick = () => {
      Object.assign(PREFS, p, { charts: $("#pf-charts", m).checked, chartsExport: $("#pf-cx", m).checked, heat: $("#pf-heat", m).checked });
      savePrefs(); applyPrefs(); closeModal(); if (S.ds) render(); else renderWelcome(); renderMenubar();
    };
  }, () => { Object.assign(PREFS, JSON.parse(localStorage.getItem("qa-prefs") || "{}")); applyPrefs(); });
}

function guideDialog() {
  modal(dlg("Quick guide", `
    <ul class="update-notes">
      <li><b>Open</b> a data file (Excel, CSV, Stata, SPSS…) or a saved project (.qap) with File › Open, Ctrl+O, or by dropping it on the window.</li>
      <li><b>Data editor</b> shows the data like Stata's browser. Click a column or a variable for its properties.</li>
      <li><b>Tables</b>: click a variable to put it in Rows. Use “Col” to split tables by it. Tick several variables (or Ctrl/Shift+click) and use the buttons under the list.</li>
      <li><b>Nested columns</b> follow the order in the Columns box: the first is the outer one. Drag a chip onto another to reorder.</li>
      <li><b>Select-all questions</b>: tick the option variables (1/0 or Yes/No) (filter by the question's stem, then tick all shown) and choose “Combine as multiple response”. For one variable with codes like “1 3 5”, use “Split codes”.</li>
      <li><b>Charts</b>: click “Chart” on a table to open its recommended chart (Graphics › Open all charts opens every one).</li>
      <li><b>Export</b>: on each table choose table, chart or table + chart; explanations and test results have their own “Include in export” box.</li>
      <li><b>Edit the data</b>: double-click a cell to change it; rename a variable or change its labels in the Properties pane; right-click a column or a row number to delete it. Every change can be undone (Ctrl+Z) and is written in the log (Ctrl+L).</li>
      <li><b>New variables</b> (Ctrl+G): a formula such as <span class="mono">income / hh_size</span> or <span class="mono">age >= 18 & sex == "Female"</span>, different values for different rows (If / else), or Data › Recode for groups such as 18/24 → 1.</li>
      <li><b>Save data as</b> (Ctrl+Shift+D) writes the changed data to a new Stata, SPSS, Excel or CSV file. The file you opened is not changed.</li>
      <li><b>Save project</b> (Ctrl+S) to stop and carry on later from the same place. It keeps your changes too, and makes them again on the original file when you open it.</li>
    </ul>`, `<button class="btn btn-primary" data-close>Got it</button>`), null, null, "wide");
}

function aboutDialog() {
  modal(dlg("About QuantAnalyst", `
    <div style="display:flex;gap:14px;align-items:flex-start">
      <span class="about-logo">${ICON.logo}</span>
      <div><p style="margin:0 0 8px;color:var(--ink)"><b>QuantAnalyst ${esc(S.info?.version || "")}</b></p>
        <p class="about-text">QuantAnalyst turns any data file into clear tables, charts and tests, without the internet. Open Excel, CSV, Stata, SPSS, SAS or JSON files with their labels. Browse and edit the data with undo and a log of every change, make new variables with formulas or recodes, and save the data as Stata, SPSS, Excel or CSV. Make frequency tables, crosstabs, multiple-response tables, summaries, charts, suggested tests and regressions, each explained in plain words, and export them to Excel. Projects let you stop and carry on later. Your data never leaves this computer.</p>
        <p style="margin:0">Developed by Rana Redoan<br><button class="link" id="ab-mail">redoanhossain630@gmail.com</button> · <button class="link" id="ab-gh">GitHub</button><br>Free and open source (MIT licence).</p></div>
    </div>`, `<button class="btn btn-primary" data-close>Close</button>`),
  (m) => { $("#ab-mail", m).onclick = contact; $("#ab-gh", m).onclick = () => openUrl("https://github.com/RanaRedoan/QuantAnalyst"); }, null, "wide");
}

// ---------------------------------------------------------------- regression (Statistics › Regression…)
// Pick the outcome and what may explain it; the outcome decides the model, so nobody has to know which one.
function regressionDialog(spec = null, replace = -1) {
  // IDs and time stamps (a different number on every row) explain nothing, so they are left out
  const idLike = (v) => v.kind === "numeric" && v.n_unique > 50 && v.n_unique >= 0.98 * (S.ds.n_rows - v.n_missing);
  const usable = (v) => v.name !== S.ds.weight && !idLike(v) && (v.kind === "numeric" || (v.kind === "categorical" && v.n_unique <= 30));
  const outcomes = [
    ...(S.ds.mr_sets || []).map((m) => ({ name: m.name, title: `Number of answers: ${m.title}`, tag: "MR" })),
    ...S.ds.variables.filter(usable).map((v) => ({ name: v.name, title: v.label || v.name, tag: v.kind === "numeric" ? "#" : "" })),
  ];
  const preds = S.ds.variables.filter(usable);
  const first = spec?.outcome || [...S.rows].find((n) => outcomes.some((o) => o.name === n)) || "";
  const st = { outcome: first, info: null, event: spec?.event || null, picked: new Set(spec?.predictors || S.models.at(-1)?.spec.predictors || S.cols.filter((c) => preds.some((v) => v.name === c))),
    fo: "", fp: "" };
  st.first = new Set(st.picked); // the variables already chosen are listed first
  const match = (q, a, b) => !q || a.toLowerCase().includes(q) || (b || "").toLowerCase().includes(q);
  const outList = () => outcomes.filter((o) => match(st.fo.trim().toLowerCase(), o.name, o.title)).map((o) => `
    <label class="pick ${o.name === st.outcome ? "on" : ""}"><input type="radio" name="rg-out" value="${esc(o.name)}" ${o.name === st.outcome ? "checked" : ""}>
      <span class="vn">${esc(o.name)}</span><span class="vl">${o.tag ? `<i class="tag">${o.tag}</i>` : ""}${esc(o.title)}</span></label>`).join("") || `<div class="empty-list">No variable matches.</div>`;
  const predList = () => [...preds.filter((v) => st.first.has(v.name)), ...preds.filter((v) => !st.first.has(v.name))].filter((v) => v.name !== st.outcome && match(st.fp.trim().toLowerCase(), v.name, v.label)).map((v) => `
    <label class="pick ${st.picked.has(v.name) ? "on" : ""}"><input type="checkbox" data-rg-pick="${esc(v.name)}" ${st.picked.has(v.name) ? "checked" : ""}>
      <span class="vn">${esc(v.name)}</span><span class="vl">${v.kind === "numeric" ? '<i class="tag">#</i>' : ""}${esc(v.label || v.name)}</span></label>`).join("") || `<div class="empty-list">No variable matches.</div>`;
  const modelLine = () => {
    const i = st.info;
    if (!st.outcome) return `<span class="muted">Choose the outcome on the left.</span>`;
    if (!i) return `<span class="muted">Checking the outcome…</span>`;
    if (i.error) return `<span class="err">${esc(i.error)}</span>`;
    if (i.model === "linear") return `<b>Linear regression</b> <span class="muted">· the outcome is a number${S.ds.mr_sets?.some((m) => m.name === st.outcome) ? " (how many answers each person chose)" : ""}</span>`;
    return `<b>Logistic regression</b> <span class="muted">· explains the chance that the answer is</span>
      <select class="select" id="rg-event">${i.answers.map((a) => `<option ${a === (st.event || i.event) ? "selected" : ""}>${esc(a)}</option>`).join("")}</select>`;
  };
  const draw = (m) => {
    m.querySelector(".modal-body").innerHTML = `
      <p class="muted" style="margin-top:0">Find out what goes with an outcome, each part with the others held the same. Pick the outcome, then the variables that may explain it.</p>
      <div class="rg-model" id="rg-model">${modelLine()}</div>
      <div class="rg-cols">
        <div><div class="rg-head"><b>Outcome</b><span class="muted">what you want to explain</span></div>
          <div class="search">${ICON.search}<input id="rg-fo" placeholder="Filter" value="${esc(st.fo)}" spellcheck="false"></div>
          <div class="pick-list rg-list" id="rg-out">${outList()}</div></div>
        <div><div class="rg-head"><b>Explained by</b><span class="muted" id="rg-count">${st.picked.size} chosen</span></div>
          <div class="search">${ICON.search}<input id="rg-fp" placeholder="Filter" value="${esc(st.fp)}" spellcheck="false"></div>
          <div class="pick-list rg-list" id="rg-pred">${predList()}</div></div>
      </div>
      <p class="muted small" style="margin:6px 0 0"><i class="tag">#</i> number. Categories are compared with their first answer. Weights are not used.</p>`;
    wire(m);
  };
  const refreshModel = (m) => { $("#rg-model", m).innerHTML = modelLine(); const ev = $("#rg-event", m); if (ev) ev.onchange = () => { st.event = ev.value; }; };
  const loadInfo = async (m) => {
    st.info = null; refreshModel(m);
    if (!st.outcome) return;
    try { st.info = await api("/api/regression/outcome", { name: st.outcome }); }
    catch (e) { st.info = { error: e.message || String(e) }; }
    if (st.info.answers && !st.info.answers.includes(st.event)) st.event = st.info.event;
    refreshModel(m);
  };
  const wire = (m) => {
    $("#rg-fo", m).oninput = (e) => { st.fo = e.target.value; $("#rg-out", m).innerHTML = outList(); wireLists(m); };
    $("#rg-fp", m).oninput = (e) => { st.fp = e.target.value; $("#rg-pred", m).innerHTML = predList(); wireLists(m); };
    wireLists(m); refreshModel(m);
  };
  const wireLists = (m) => {
    m.querySelectorAll("input[name=rg-out]").forEach((r) => r.onchange = () => {
      st.outcome = r.value; st.event = null; st.picked.delete(r.value);
      $("#rg-out", m).innerHTML = outList(); $("#rg-pred", m).innerHTML = predList(); wireLists(m);
      $("#rg-count", m).textContent = `${st.picked.size} chosen`; loadInfo(m);
    });
    m.querySelectorAll("[data-rg-pick]").forEach((c) => c.onchange = () => {
      c.checked ? st.picked.add(c.dataset.rgPick) : st.picked.delete(c.dataset.rgPick);
      c.closest(".pick").classList.toggle("on", c.checked);
      $("#rg-count", m).textContent = `${st.picked.size} chosen`;
    });
  };
  modal(dlg("Regression", "", `<button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="rg-run">Run regression</button>`),
    (m) => {
      draw(m); loadInfo(m);
      $("#rg-out .pick.on", m)?.scrollIntoView({ block: "center" });
      $("#rg-run", m).onclick = async () => {
        if (!st.outcome) return toast("Choose the outcome first: the thing you want to explain.", "notice");
        if (!st.picked.size) return toast("Tick at least one variable that may explain the outcome.", "notice");
        const order = S.ds.variables.map((v) => v.name).filter((n) => st.picked.has(n));
        const body = { outcome: st.outcome, predictors: order, event: st.info?.model === "logistic" ? (st.event || st.info.event) : null,
          references: spec?.references || {} };
        $("#rg-run", m).disabled = true;
        try {
          const res = (await api("/api/regression", body)).result;
          if (replace >= 0) S.models[replace] = res; else S.models.push(res);
          closeModal();
          S.view = "analyze"; render(); renderMenubar(); await rebuild();
          const cards = document.querySelectorAll(".card.model-card");
          const card = [...cards].find((c) => S.results[+c.dataset.card] === res);
          card?.scrollIntoView({ block: "start", behavior: "smooth" });
        } catch (e) { fail(e); $("#rg-run", m).disabled = false; }
      };
    }, null, "xwide");
}

// ---------------------------------------------------------------- modal
const dlg = (title, body, actions) => `<div class="modal-title">${title}<button class="icon-btn" data-close title="Close">${ICON.x}</button></div>
  <div class="modal-body">${body}</div>${actions ? `<div class="actions">${actions}</div>` : `<div class="actions"></div>`}`;

let onModalClose = null;
function modal(html, wire, onClose, size) {
  closeModal();
  onModalClose = onClose || null;
  const back = document.createElement("div");
  back.className = "modal-back";
  back.innerHTML = `<div class="modal ${size || ""}" role="dialog" aria-modal="true">${html}</div>`;
  back.onmousedown = (e) => { if (e.target === back) closeModal(true); };
  back.onclick = (e) => { if (e.target.closest("[data-close]")) closeModal(true); };
  $("#modal-root").appendChild(back);
  wire && wire(back);
  back.querySelector(".btn-primary")?.focus();
}
function closeModal(cancelled) {
  const m = $("#modal-root").firstChild;
  if (m) m.remove();
  if (cancelled && onModalClose) onModalClose();
  onModalClose = null;
}

start();
