/* QuantAnalyst window. Plain JavaScript, no build step. Talks to the local engine at /api/… */
"use strict";

// ---------------------------------------------------------------- state
const S = {
  info: null,            // /api/state
  ds: null,              // open dataset
  view: "data",
  search: "",
  selected: null,        // variable shown in the details panel / highlighted in the grid
  labels: true,          // grid shows value labels instead of codes
  rows: [], cols: [],
  nested: false, showMissing: false,
  display: "both",       // both | n | pct
  pct: "c",              // c | r | t
  heat: true,
  results: [],
  building: false,
  testCache: {},         // "test|row|col" -> result
};

const $ = (sel, el = document) => el.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const desktop = () => !!(window.pywebview && window.pywebview.api);

const ICON = {
  categorical: '<svg class="i" viewBox="0 0 24 24"><path d="M5 20V10M12 20V4M19 20v-7"/></svg>',
  numeric: '<svg class="i" viewBox="0 0 24 24"><path d="M9 4 7 20M17 4l-2 16M4 9h16M3 15h16"/></svg>',
  text: '<svg class="i" viewBox="0 0 24 24"><path d="M4 7V5h16v2M12 5v14M9 19h6"/></svg>',
  mr: '<svg class="i" viewBox="0 0 24 24"><path d="m4 7 2 2 3.5-3.5M4 15l2 2 3.5-3.5M13 8h7M13 16h7"/></svg>',
  date: '<svg class="i" viewBox="0 0 24 24"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/></svg>',
  search: '<svg class="i" viewBox="0 0 24 24"><circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/></svg>',
  x: '<svg class="i" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>',
  play: '<svg class="i" viewBox="0 0 24 24"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5z"/></svg>',
  upload: '<svg class="i" viewBox="0 0 24 24"><path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M5 14v3.5A2.5 2.5 0 0 0 7.5 20h9a2.5 2.5 0 0 0 2.5-2.5V14"/></svg>',
  excel: '<svg class="i" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9.5 12.5l5 5M14.5 12.5l-5 5"/></svg>',
  spark: '<svg class="i" viewBox="0 0 24 24"><path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/></svg>',
  arrow: '<svg class="i" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg>',
  trash: '<svg class="i" viewBox="0 0 24 24"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3"/></svg>',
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
  setTimeout(() => el.remove(), kind === "error" ? 7000 : 4500);
}
const fail = (e) => toast(e.message || String(e), "error");

// ---------------------------------------------------------------- formatting
const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
function fmtN(n) {
  if (n === null || n === undefined) return "–";
  return Number.isInteger(n) ? nf0.format(n) : nf1.format(n);
}
const fmtP = (p) => (p === null || p === undefined ? "–" : nf1.format(p) + "%");
function fmtStat(v, key) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  if (key === "n") return fmtN(v);
  if (key === "r" || key === "rho") return v.toFixed(3);
  if (key === "pct") return v.toFixed(2) + "%";
  return Math.abs(v) >= 1e6 ? nf0.format(v) : nf2.format(v);
}
const fmtPv = (p) => (p === null || p === undefined ? "–" : p < 0.001 ? "< 0.001" : p.toFixed(3));
const plural = (n, w) => `${nf0.format(n)} ${w}${n === 1 ? "" : "s"}`;

// ---------------------------------------------------------------- start
async function start() {
  try {
    S.info = await api("/api/state");
    if (S.info.dataset) setDataset(S.info.dataset, false);
  } catch (e) { fail(e); }
  wireGlobal();
  render();
  setTimeout(() => checkUpdate(false), 1200);
}

// ---------------------------------------------------------------- updates
let UPDATE = null;
async function checkUpdate(force) {
  try {
    UPDATE = await api("/api/update/check" + (force ? "?force=1" : ""));
  } catch (e) { if (force) fail(e); return; }
  const btn = $("#update-btn");
  btn.hidden = !UPDATE.update;
  btn.onclick = updateDialog;
  if (UPDATE.update && (!UPDATE.snoozed || force)) updateDialog();
  else if (force && !UPDATE.update) toast(`You have the latest version (${UPDATE.current}).`);
}

function updateDialog() {
  const u = UPDATE;
  if (!u || !u.update) return;
  const notes = (u.notes || []).length ? `<ul class="update-notes">${u.notes.map((n) => `<li>${esc(n)}</li>`).join("")}</ul>` : "";
  modal(`
    <h3>QuantAnalyst ${esc(u.version)} is available</h3>
    <p>You have version ${esc(u.current)}. ${u.can_install ? "Updating takes about a minute. The app closes and opens again by itself; your data files are not touched." : "Download the new installer from the release page and run it."}</p>
    ${notes ? `<div class="field"><label>What's new</label>${notes}</div>` : ""}
    <div id="update-progress" hidden><div class="progress"><div id="update-bar"></div></div><p class="muted" id="update-text" style="margin:8px 0 0"></p></div>
    <div class="actions" id="update-actions">
      <button class="btn" id="update-later">Later</button>
      ${u.can_install ? `<button class="btn btn-primary" id="update-now">Update now</button>`
        : `<button class="btn btn-primary" id="update-page">Open download page</button>`}
    </div>`,
  (m) => {
    $("#update-later", m).onclick = () => { api("/api/update/later", { version: u.version }).catch(() => {}); closeModal(); };
    $("#update-page", m) && ($("#update-page", m).onclick = () => {
      if (desktop()) window.pywebview.api.open_url(u.url); else window.open(u.url, "_blank");
      closeModal();
    });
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
        const w = which === "sidebar" ? Math.min(560, Math.max(200, start + dx)) : Math.min(640, Math.max(260, start - dx));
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

function wireGlobal() {
  wireResizers();
  $("#footer-version").textContent = `QuantAnalyst ${S.info?.version || ""} · works offline, your data stays on this computer`;
  $("#dev-link").onclick = (e) => {
    if (desktop()) { e.preventDefault(); window.pywebview.api.open_url(e.currentTarget.href); }
  };
  $("#open-btn").onclick = openFile;
  $("#file-input").onchange = (e) => { const f = e.target.files[0]; e.target.value = ""; if (f) upload(f); };
  $("#views").onclick = (e) => { const b = e.target.closest("button[data-view]"); if (b) setView(b.dataset.view); };
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") { e.preventDefault(); openFile(); }
    if (e.key === "Escape") closeModal();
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
}

// ---------------------------------------------------------------- opening data
async function openFile() {
  if (desktop()) {
    try {
      const path = await window.pywebview.api.open_file();
      if (path) await opened(api("/api/open", { path }), path.split(/[\\/]/).pop());
    } catch (e) { fail(e); }
    return;
  }
  $("#file-input").accept = (S.info?.extensions || []).join(",");
  $("#file-input").click();
}

async function upload(file) {
  const fd = new FormData();
  fd.append("file", file);
  await opened(api("/api/upload", fd), file.name);
}

async function opened(promise, name) {
  showBusy(`Opening ${name}…`);
  try {
    const res = await promise;
    if (res.choose_sheet) return chooseSheet(res);
    setDataset(res.dataset, true);
  } catch (e) { fail(e); render(); }
}

async function loadSample() {
  showBusy("Opening the sample survey…");
  try { setDataset((await api("/api/sample", {})).dataset, true); } catch (e) { fail(e); render(); }
}

function setDataset(ds, fresh) {
  S.ds = ds;
  if (fresh) {
    Object.assign(S, { rows: [], cols: [], results: [], selected: null, search: "", testCache: {}, view: "data", expanded: new Set() });
    gridCache.clear();
    toast(`Opened ${ds.name}: ${plural(ds.n_rows, "row")}, ${plural(ds.n_cols, "variable")}.`);
  }
  render();
}

function showBusy(text) {
  $("#main").innerHTML = `<div class="loading"><span class="spinner"></span>${esc(text)}</div>`;
}

function chooseSheet(res) {
  let pick = res.choose_sheet[0];
  modal(`
    <h3>Which sheet?</h3>
    <p>${esc(res.name)} has ${res.choose_sheet.length} sheets. Choose the one that holds your data.</p>
    <div class="choice-list">${res.choose_sheet.map((s, i) => `
      <label class="choice ${i === 0 ? "on" : ""}"><input type="radio" name="sheet" value="${esc(s)}" ${i === 0 ? "checked" : ""}><span>${esc(s)}</span></label>`).join("")}
    </div>
    <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="sheet-ok">Open sheet</button></div>`,
  (m) => {
    m.querySelectorAll("input[name=sheet]").forEach((inp) => inp.onchange = () => {
      pick = inp.value;
      m.querySelectorAll(".choice").forEach((c) => c.classList.toggle("on", c.contains(inp)));
    });
    $("#sheet-ok", m).onclick = () => { closeModal(); opened(api("/api/open", { token: res.token, sheet: pick }), res.name); };
  }, () => render());
}

// ---------------------------------------------------------------- layout
function setView(v) { S.view = v; render(); }

function render() {
  const has = !!S.ds;
  $("#views").hidden = !has;
  $("#sidebar").hidden = !has;
  $("#weight-box").hidden = !has;
  $("#rs-sidebar").hidden = !has;
  document.querySelectorAll("#views button").forEach((b) => b.classList.toggle("on", b.dataset.view === S.view));
  $("#file-info").innerHTML = has ? `
    <span class="file-name" title="${esc(S.ds.path || S.ds.name)}">${esc(S.ds.name)}</span>
    <span class="file-meta">${plural(S.ds.n_rows, "row")} · ${plural(S.ds.n_cols, "variable")}</span>` : "";
  $("#open-btn span").textContent = has ? "Open another file" : "Open file";
  if (!has) { $("#drawer").hidden = true; $("#rs-drawer").hidden = true; return renderWelcome(); }
  renderWeight();
  renderSidebar();
  if (S.view === "data") renderData(); else renderAnalyze();
  renderDrawer();
}

function renderWelcome() {
  const fmts = S.info ? Object.entries(S.info.formats) : [];
  $("#main").innerHTML = `
  <div class="welcome"><div class="welcome-inner">
    <h1>Make sense of your data in a few clicks</h1>
    <p class="lead">Open a survey or spreadsheet, pick the questions you care about, and get clear tables, the right statistical tests and plain-English explanations. Everything stays on this computer.</p>
    <div class="dropzone" id="dropzone">
      <div class="big-icon">${ICON.upload}</div>
      <h2>Drop your data file here</h2>
      <p>or choose it from your computer</p>
      <button class="btn btn-primary btn-lg" id="welcome-open">Choose a file</button>
      <div class="formats">${fmts.map(([k, v]) => `<span class="chip-fmt" title="${esc(v.join(", "))}">${esc(k)}</span>`).join("")}</div>
    </div>
    <div class="or-sample">New here? <button class="link" id="try-sample">Try it with a sample survey</button></div>
    <div class="steps" id="steps">
      <div class="step"><b><span class="n">1</span>Open your data</b><span>Excel, CSV, Stata, SPSS and more. Labels like 1 = Male are read for you.</span></div>
      <div class="step"><b><span class="n">2</span>Pick questions</b><span>Click a question for its frequency table. Add a second one to cross them.</span></div>
      <div class="step"><b><span class="n">3</span>Read and export</b><span>Every table comes with a suggested test and a plain explanation. Export to Excel.</span></div>
    </div>
    <div class="version-line">Version ${esc(S.info?.version || "")} · <button class="link" id="check-updates">Check for updates</button></div>
  </div></div>`;
  $("#welcome-open").onclick = openFile;
  $("#try-sample").onclick = loadSample;
  $("#check-updates").onclick = () => checkUpdate(true);
  const dz = $("#dropzone");
  dz.ondragover = () => dz.classList.add("over");
  dz.ondragleave = () => dz.classList.remove("over");
  dz.ondrop = () => dz.classList.remove("over");
}

function renderWeight() {
  const nums = S.ds.variables.filter((v) => v.kind === "numeric");
  $("#weight-box").innerHTML = `
    <span title="Survey weights make some answers count more than others. Leave this as “No weight” if you are not sure.">Weight</span>
    <select class="select" id="weight-sel">
      <option value="">No weight</option>
      ${nums.map((v) => `<option value="${esc(v.name)}" ${S.ds.weight === v.name ? "selected" : ""}>${esc(v.title)}</option>`).join("")}
    </select>`;
  $("#weight-sel").onchange = async (e) => {
    try {
      S.ds = (await api("/api/weight", { name: e.target.value || null })).dataset;
      S.testCache = {};
      toast(e.target.value ? `Tables are now weighted by ${S.ds.variables.find((v) => v.name === e.target.value).title}.` : "Weighting turned off.");
      if (S.view === "analyze") rebuild(); else render();
    } catch (err) { fail(err); render(); }
  };
}

// ---------------------------------------------------------------- sidebar
function varByName(n) { return S.ds.variables.find((v) => v.name === n); }
function mrByName(n) { return (S.ds.mr_sets || []).find((m) => m.name === n); }
const isMR = (n) => typeof n === "string" && n.startsWith("$") && !!mrByName(n);
function titleOf(n) { const m = mrByName(n); if (m) return m.title; const v = varByName(n); return v ? v.title : n; }

function renderSidebar() {
  const sb = $("#sidebar");
  if (!sb.dataset.ready) {
    sb.innerHTML = `
      <div class="side-head">
        <div class="side-title"><h3>Variables</h3><span class="muted" id="var-count"></span></div>
        <div class="search">${ICON.search}<input id="var-search" placeholder="Search questions or names" autocomplete="off"></div>
      </div>
      <div class="side-hint" id="side-hint"></div>
      <div class="var-list" id="var-list"></div>`;
    sb.dataset.ready = "1";
    $("#var-search").oninput = (e) => { S.search = e.target.value; renderVarList(); };
  }
  $("#var-search").value = S.search;
  $("#side-hint").textContent = S.view === "analyze"
    ? "Click a question to add its table. Use + Col to cross it with others."
    : "Click a variable to see its details.";
  renderVarList();
}

S.expanded = new Set();

function sidebarItems() {
  // variables in file order, with each multiple-response set placed before its first option
  const q = S.search.trim().toLowerCase();
  const match = (v) => !q || v.name.toLowerCase().includes(q) || v.label.toLowerCase().includes(q);
  const memberOf = {};
  const setVars = (m) => (m.source ? [m.source] : []).concat(m.members);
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
        if (open) (hitSet && !hitMembers.length ? setVars(m).map(varByName) : hitMembers).forEach((x) => { items.push({ type: "var", v: x, child: true, set: m.name, source: x.name === m.source }); shown++; });
      }
    }
    if (m) continue;
    if (match(v)) { items.push({ type: "var", v }); shown++; }
  }
  return { items, shown, q };
}

function renderVarList() {
  const { items, shown, q } = sidebarItems();
  $("#var-count").textContent = q ? `${shown} of ${S.ds.n_cols}` : S.ds.n_cols;
  const list = $("#var-list");
  if (!items.length) { list.innerHTML = `<div class="empty-list">No variable matches “${esc(S.search)}”.</div>`; return; }
  const analyze = S.view === "analyze";
  list.innerHTML = items.map((it) => {
    if (it.type === "mr") {
      const m = it.m, inRows = S.rows.includes(m.name), open = S.expanded.has(m.name) || !!q;
      return `
      <div class="var mr ${inRows ? "active" : ""}" role="button" tabindex="0" draggable="true" data-var="${esc(m.name)}" title="${esc(m.title)} · multiple response, ${m.n_options} options">
        <button class="caret ${open ? "open" : ""}" data-act="expand" title="${open ? "Hide" : "Show"} the options"><svg class="i" viewBox="0 0 24 24"><path d="m9 6 6 6-6 6"/></svg></button>
        <span class="vicon k-mr">${ICON.mr}</span>
        <span class="vtitle">${esc(m.title)}</span>
        <span class="vname">${m.n_options} options</span>
        ${analyze ? `${inRows ? '<span class="vbadge">Row</span>' : ""}<span class="vactions">
          <button class="vact ${inRows ? "on" : ""}" data-act="row" title="One table with all the options">Row</button>
          ${m.kind === "dummies" ? `<button class="vact" data-act="ungroup" title="Stop treating these as one question">Ungroup</button>` : ""}</span>` : ""}
      </div>`;
    }
    const v = it.v;
    const inRows = S.rows.includes(v.name), inCols = S.cols.includes(v.name);
    const active = analyze ? inRows || inCols : S.selected === v.name;
    const badge = inRows ? '<span class="vbadge">Row</span>' : inCols ? '<span class="vbadge col">Col</span>' : "";
    return `
    <div class="var ${it.child ? "child" : ""} ${active ? "active" : ""}" role="button" tabindex="0" draggable="true" data-var="${esc(v.name)}" ${it.source && analyze ? `data-set="${esc(it.set)}"` : ""} title="${esc(v.title)}${v.label ? " (" + esc(v.name) + ")" : ""} · ${it.source ? "the answers as one text (e.g. “1 3 5”)" : esc(v.kind_name)}">
      <span class="vicon k-${v.kind}">${ICON[v.kind]}</span>
      <span class="vtitle">${esc(v.title)}</span>
      ${it.source ? `<span class="vname">${esc(v.name)} · all answers</span>` : v.label ? `<span class="vname">${esc(v.name)}</span>` : ""}
      ${analyze ? `${badge}<span class="vactions">
        <button class="vact ${inRows ? "on" : ""}" data-act="row" title="Show a table for this question">Row</button>
        <button class="vact ${inCols ? "on" : ""}" data-act="col" title="Split other tables by this">+ Col</button></span>` : ""}
    </div>`;
  }).join("");
  list.querySelectorAll(".var").forEach((el) => {
    const name = el.dataset.set || el.dataset.var;
    el.onclick = (e) => {
      const act = e.target.closest("[data-act]")?.dataset.act;
      if (act === "expand" || (isMR(name) && S.view !== "analyze")) {
        S.expanded.has(name) ? S.expanded.delete(name) : S.expanded.add(name);
        return renderVarList();
      }
      if (act === "ungroup") return ungroupMR(name);
      if (S.view === "analyze") {
        if (act === "col") toggleIn("cols", name);
        else toggleIn("rows", name);
      } else selectVar(name);
    };
    el.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); el.click(); } };
    el.ondragstart = (e) => { e.dataTransfer.setData("text/qa-var", name); e.dataTransfer.effectAllowed = "copy"; el.classList.add("dragging"); };
    el.ondragend = () => el.classList.remove("dragging");
  });
}

async function ungroupMR(name) {
  try {
    S.ds = (await api(`/api/mrset/${encodeURIComponent(name)}/delete`, {})).dataset;
    S.rows = S.rows.filter((n) => n !== name);
    toast("The options are separate variables again.");
    rebuild();
  } catch (e) { fail(e); }
}

function combineDialog(members) {
  const titles = members.map(titleOf);
  modal(`
    <h3>Combine into one multiple-response table</h3>
    <p>Use this when these ${members.length} yes/no variables are the options of one “select all that apply” question. You'll get one table that shows how many people chose each option.</p>
    <div class="field"><label for="mr-title">Question</label>
      <input id="mr-title" class="input" placeholder="e.g. Which keyboards do you use?" value=""></div>
    <p class="muted" style="margin:10px 0 0;font-size:12.5px">Options: ${esc(titles.slice(0, 6).join(", "))}${titles.length > 6 ? "…" : ""}</p>
    <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="mr-ok">Combine</button></div>`,
  (m) => {
    $("#mr-title", m).focus();
    $("#mr-ok", m).onclick = async () => {
      try {
        const res = await api("/api/mrset", { members, title: $("#mr-title", m).value });
        closeModal();
        S.ds = res.dataset;
        const first = S.rows.findIndex((n) => members.includes(n));
        S.rows = S.rows.filter((n) => !members.includes(n));
        S.rows.splice(Math.max(0, first), 0, res.name);
        rebuild();
      } catch (e) { fail(e); }
    };
  });
}

function toggleIn(which, name) {
  if (which === "cols" && isMR(name)) return toast("A multiple-response question can only go in Rows.", "error");
  const other = which === "rows" ? "cols" : "rows";
  const list = S[which];
  if (list.includes(name)) S[which] = list.filter((n) => n !== name);
  else { S[which] = [...list, name]; S[other] = S[other].filter((n) => n !== name); }
  rebuild();
}

// ---------------------------------------------------------------- data view
const ROW_H = 30, COL_W = 168, NUM_W = 64, CHUNK = 200;
const gridCache = new Map(); // `${labels}:${chunk}` -> rows

function renderData() {
  const ds = S.ds;
  $("#main").innerHTML = `
    <div class="grid-wrap">
      <div class="grid-toolbar">
        <div class="segmented" id="lbl-toggle">
          <button data-l="1" class="${S.labels ? "on" : ""}">Show labels</button>
          <button data-l="0" class="${!S.labels ? "on" : ""}">Show codes</button>
        </div>
        <span class="muted">${ds.file_label ? esc(ds.file_label) + " · " : ""}Click a column to see its details.</span>
        <span class="spacer"></span>
        <button class="btn btn-primary" id="go-analyze">${ICON.spark}<span>Make tables</span></button>
      </div>
      <div class="grid-scroll" id="grid-scroll">
        <div class="grid-inner" id="grid-inner" style="width:${NUM_W + ds.n_cols * COL_W}px;height:${48 + ds.n_rows * ROW_H}px">
          <div class="grid-head" id="grid-head" style="width:${NUM_W + ds.n_cols * COL_W}px"><div class="gcorner"></div></div>
          <div id="grid-body"></div>
        </div>
      </div>
    </div>`;
  $("#lbl-toggle").onclick = (e) => { const b = e.target.closest("button"); if (!b) return; S.labels = b.dataset.l === "1"; renderData(); };
  $("#go-analyze").onclick = () => {
    if (S.selected && !S.rows.length) S.rows = [S.selected];
    S.view = "analyze"; render(); if (S.rows.length) rebuild();
  };
  const sc = $("#grid-scroll");
  let raf = 0;
  sc.onscroll = () => { cancelAnimationFrame(raf); raf = requestAnimationFrame(drawGrid); };
  new ResizeObserver(() => drawGrid()).observe(sc);
  drawGrid();
}

function visibleCols(sc) {
  const first = Math.max(0, Math.floor((sc.scrollLeft) / COL_W) - 1);
  const last = Math.min(S.ds.n_cols - 1, Math.ceil((sc.scrollLeft + sc.clientWidth) / COL_W) + 1);
  return [first, last];
}

function drawGrid() {
  const sc = $("#grid-scroll");
  if (!sc || !S.ds) return;
  const vars = S.ds.variables;
  const [c0, c1] = visibleCols(sc);
  const head = $("#grid-head");
  let h = '<div class="gcorner"></div>';
  for (let j = c0; j <= c1; j++) {
    const v = vars[j];
    h += `<div class="gh ${S.selected === v.name ? "sel" : ""}" data-var="${esc(v.name)}" style="left:${NUM_W + j * COL_W}px;width:${COL_W}px" title="${esc(v.title)}"><b>${esc(v.name)}</b><small>${esc(v.label || v.kind_name)}</small></div>`;
  }
  head.innerHTML = h;
  head.querySelectorAll(".gh").forEach((el) => el.onclick = () => selectVar(el.dataset.var));

  const top = Math.max(0, sc.scrollTop - 48);
  const r0 = Math.max(0, Math.floor(top / ROW_H) - 5);
  const r1 = Math.min(S.ds.n_rows - 1, Math.ceil((top + sc.clientHeight) / ROW_H) + 5);
  const need = new Set();
  for (let k = Math.floor(r0 / CHUNK); k <= Math.floor(r1 / CHUNK); k++) need.add(k);
  const missing = [...need].filter((k) => !gridCache.has(`${S.labels}:${k}`));
  if (missing.length) {
    Promise.all(missing.map((k) => api(`/api/rows?start=${k * CHUNK}&count=${CHUNK}&labels=${S.labels ? 1 : 0}`)
      .then((d) => gridCache.set(`${S.labels}:${k}`, d.rows)))).then(drawGrid).catch(fail);
  }
  const numeric = vars.map((v) => v.kind === "numeric" || (!S.labels && v.kind === "categorical"));
  let b = "";
  for (let i = r0; i <= r1; i++) {
    const chunk = gridCache.get(`${S.labels}:${Math.floor(i / CHUNK)}`);
    const row = chunk ? chunk[i % CHUNK] : null;
    b += `<div class="grow" style="top:${48 + i * ROW_H}px;width:${NUM_W + S.ds.n_cols * COL_W}px"><div class="gnum">${i + 1}</div>`;
    for (let j = c0; j <= c1; j++) {
      const val = row ? row[j] : "";
      const sel = S.selected === vars[j].name ? " sel" : "";
      b += `<div class="gc${numeric[j] ? " num" : ""}${row && val === "" ? " na" : ""}${sel}" style="left:${NUM_W + j * COL_W}px;width:${COL_W}px">${row ? (val === "" ? "·" : esc(val)) : ""}</div>`;
    }
    b += "</div>";
  }
  $("#grid-body").innerHTML = b;
}

function selectVar(name) {
  S.selected = S.selected === name && !$("#drawer").hidden ? null : name;
  if (S.view === "data") { renderVarList(); drawGrid(); scrollToVar(name); }
  renderDrawer();
}

function scrollToVar(name) {
  const sc = $("#grid-scroll");
  const j = S.ds.variables.findIndex((v) => v.name === name);
  if (!sc || j < 0) return;
  const x = NUM_W + j * COL_W;
  if (x < sc.scrollLeft + NUM_W || x + COL_W > sc.scrollLeft + sc.clientWidth) sc.scrollLeft = Math.max(0, x - NUM_W - 40);
}

// ---------------------------------------------------------------- details drawer
async function renderDrawer() {
  const dr = $("#drawer");
  if (!S.ds || !S.selected || S.view !== "data") { dr.hidden = true; $("#rs-drawer").hidden = true; return; }
  const name = S.selected;
  dr.hidden = false; $("#rs-drawer").hidden = false;
  dr.innerHTML = `<div class="loading"><span class="spinner"></span>Loading…</div>`;
  let v;
  try { v = await api(`/api/variable/${encodeURIComponent(name)}`); } catch (e) { fail(e); dr.hidden = true; return; }
  if (S.selected !== name) return;
  const kinds = S.info.kinds;
  const valid = S.ds.n_rows - v.n_missing;
  let body = "";
  if (v.summary) {
    const s = v.summary;
    body = `<div class="drawer-sec"><h4>Summary</h4><div class="facts">
      ${[["Average", s.mean], ["Median", s.median], ["Lowest", s.min], ["Highest", s.max], ["Std. deviation", s.sd], ["Values", s.n]]
        .map(([k, x]) => `<div class="fact"><small>${k}</small><b>${fmtStat(x, k === "Values" ? "n" : "")}</b></div>`).join("")}
    </div></div>`;
  } else if (v.top) {
    const max = Math.max(...v.top.map((t) => t.pct || 0), 1);
    body = `<div class="drawer-sec"><h4>Answers</h4><div class="bars">
      ${v.top.map((t) => `<div class="bar-row"><span class="lbl" title="${esc(t.label)}">${esc(t.label)}</span><span class="val">${fmtP(t.pct)}</span>
        <div class="bar-track"><div class="bar-fill" style="width:${(100 * (t.pct || 0)) / max}%"></div></div></div>`).join("")}
    </div>${v.n_unique > v.top.length ? `<p class="muted" style="margin:10px 0 0">Showing ${v.top.length} of ${nf0.format(v.n_unique)} answers.</p>` : ""}</div>`;
  }
  const codes = v.value_labels.length ? `<div class="drawer-sec"><h4>Value labels</h4><table class="codes">
      ${v.value_labels.slice(0, 60).map((c) => `<tr><td>${esc(c.code)}</td><td>${esc(c.label)}</td></tr>`).join("")}</table></div>` : "";
  dr.innerHTML = `
    <div class="drawer-head">
      <span class="vicon k-${v.kind}">${ICON[v.kind]}</span>
      <div style="flex:1;min-width:0"><h3>${esc(v.title)}</h3><div class="mono muted">${esc(v.name)}</div></div>
      <button class="icon-btn" id="dr-close" title="Close">${ICON.x}</button>
    </div>
    <div class="drawer-sec">
      <div class="facts">
        <div class="fact"><small>Answered</small><b>${nf0.format(valid)}</b></div>
        <div class="fact"><small>Missing</small><b>${nf0.format(v.n_missing)}</b></div>
      </div>
      <div class="field"><label for="kind-sel">Treat as</label>
        <select class="select" id="kind-sel" style="width:100%">
          ${Object.entries(kinds).map(([k, t]) => `<option value="${k}" ${v.kind === k ? "selected" : ""}>${t}${k === v.detected_kind ? " (detected)" : ""}</option>`).join("")}
        </select>
        <p class="muted" style="margin:6px 0 0;font-size:12px">Categories get frequency tables and percentages. Numbers get averages.</p>
      </div>
    </div>
    ${body}${codes}
    <div class="drawer-sec"><button class="btn btn-primary" id="dr-analyze" style="width:100%;justify-content:center">${ICON.spark}<span>Make a table for this</span></button></div>`;
  $("#dr-close").onclick = () => { S.selected = null; renderVarList(); drawGrid(); renderDrawer(); };
  $("#kind-sel").onchange = async (e) => {
    try {
      S.ds = (await api(`/api/variable/${encodeURIComponent(name)}/kind`, { kind: e.target.value })).dataset;
      S.testCache = {};
      renderSidebar(); drawGrid(); renderDrawer(); renderWeight();
    } catch (err) { fail(err); renderDrawer(); }
  };
  $("#dr-analyze").onclick = () => {
    if (!S.rows.includes(name)) S.rows = [...S.rows.filter((n) => n !== name), name];
    S.cols = S.cols.filter((n) => n !== name);
    S.view = "analyze"; render(); rebuild();
  };
}

// ---------------------------------------------------------------- analyze view
function renderAnalyze() {
  const main = $("#main");
  main.innerHTML = `
    <div class="analyze">
      <section class="builder">
        <div class="zones">
          <div class="zone" data-zone="rows">
            <div class="zone-head"><b>Rows</b><span class="help">One table for each question</span>
              ${S.rows.length ? `<button class="link right" data-clear="rows">Clear</button>` : ""}</div>
            <div class="chips">${chips("rows")}</div>
          </div>
          <div class="zone" data-zone="cols">
            <div class="zone-head"><b>Columns</b><span class="help">Split the tables by</span>
              ${S.cols.length > 1 ? `<span class="segmented right" id="nest-toggle">
                  <button data-n="0" class="${!S.nested ? "on" : ""}" title="Each column variable gets its own block">Side by side</button>
                  <button data-n="1" class="${S.nested ? "on" : ""}" title="Columns inside columns, e.g. sex within each district">Nested</button></span>` : ""}
              ${S.cols.length ? `<button class="link ${S.cols.length > 1 ? "" : "right"}" data-clear="cols">Clear</button>` : ""}</div>
            <div class="chips">${chips("cols")}</div>
          </div>
        </div>
        ${combineBar()}
        <div class="options">
          <span class="opt">Show
            <span class="segmented" id="disp">
              <button data-d="both" class="${S.display === "both" ? "on" : ""}">N and %</button>
              <button data-d="n" class="${S.display === "n" ? "on" : ""}">N only</button>
              <button data-d="pct" class="${S.display === "pct" ? "on" : ""}">% only</button>
            </span></span>
          <span class="opt" ${S.cols.length ? "" : "hidden"}>Percent of
            <span class="segmented" id="pctsel">
              <button data-p="c" class="${S.pct === "c" ? "on" : ""}" title="Each column adds up to 100%">Column</button>
              <button data-p="r" class="${S.pct === "r" ? "on" : ""}" title="Each row adds up to 100%">Row</button>
              <button data-p="t" class="${S.pct === "t" ? "on" : ""}" title="All cells add up to 100%">Total</button>
            </span></span>
          <label class="switch" title="Add a row for people who did not answer"><input type="checkbox" id="miss" ${S.showMissing ? "checked" : ""}><span class="track"></span>Missing</label>
          <label class="switch" title="Shade cells by their percentage to spot patterns" ${S.cols.length ? "" : "hidden"}><input type="checkbox" id="heat" ${S.heat ? "checked" : ""}><span class="track"></span>Highlight</label>
          <span class="spacer"></span>
          <button class="btn btn-primary" id="export-btn" ${S.results.some((t) => t.kind !== "error") ? "" : "disabled"}>${ICON.excel}<span>Export to Excel</span></button>
        </div>
      </section>
      <div id="results-area"></div>
    </div>`;
  wireBuilder();
  renderResults();
}

function combineBar() {
  const bins = S.rows.filter((n) => !isMR(n) && varByName(n)?.binary);
  if (bins.length < 2) return "";
  return `<div class="combine-bar">${ICON.mr}<span><b>${bins.length} of your rows are yes/no answers.</b> If they are options of one “select all that apply” question, show them in one table.</span>
    <button class="btn btn-sm" id="combine-btn">Combine into one table</button></div>`;
}

function chips(which) {
  const list = S[which];
  if (!list.length) {
    return `<div class="zone-empty">${which === "rows"
      ? "Click questions in the list on the left, or drag them here."
      : "Optional. Drag a question here, or use “+ Column” in the list."}</div>`;
  }
  return list.map((n) => {
    return `<span class="chip ${which === "cols" ? "col" : ""} ${isMR(n) ? "mrchip" : ""}" draggable="true" data-chip="${esc(n)}" data-from="${which}" title="${esc(titleOf(n))}">
      ${isMR(n) ? ICON.mr : ""}<span>${esc(titleOf(n))}</span><button data-remove="${esc(n)}" data-from="${which}" title="Remove">${ICON.x}</button></span>`;
  }).join("");
}

function wireBuilder() {
  const main = $("#main");
  main.querySelectorAll("[data-remove]").forEach((b) => b.onclick = () => {
    S[b.dataset.from] = S[b.dataset.from].filter((n) => n !== b.dataset.remove); rebuild();
  });
  main.querySelectorAll("[data-clear]").forEach((b) => b.onclick = () => { S[b.dataset.clear] = []; rebuild(); });
  main.querySelectorAll("[data-chip]").forEach((c) => c.ondragstart = (e) => {
    e.dataTransfer.setData("text/qa-var", c.dataset.chip); e.dataTransfer.setData("text/qa-from", c.dataset.from);
  });
  main.querySelectorAll(".zone").forEach((z) => {
    z.ondragover = (e) => { if ([...e.dataTransfer.types].includes("text/qa-var")) { e.preventDefault(); z.classList.add("over"); } };
    z.ondragleave = () => z.classList.remove("over");
    z.ondrop = (e) => {
      z.classList.remove("over");
      const name = e.dataTransfer.getData("text/qa-var");
      if (!name) return;
      e.preventDefault(); e.stopPropagation();
      const to = z.dataset.zone, other = to === "rows" ? "cols" : "rows";
      if (to === "cols" && isMR(name)) return toast("A multiple-response question can only go in Rows.", "error");
      S[other] = S[other].filter((n) => n !== name);
      if (!S[to].includes(name)) S[to] = [...S[to], name];
      rebuild();
    };
  });
  $("#nest-toggle") && ($("#nest-toggle").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.nested = b.dataset.n === "1"; rebuild(); } });
  $("#disp").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.display = b.dataset.d; renderAnalyze(); } };
  $("#pctsel") && ($("#pctsel").onclick = (e) => { const b = e.target.closest("button"); if (b) { S.pct = b.dataset.p; renderAnalyze(); } });
  $("#miss").onchange = (e) => { S.showMissing = e.target.checked; rebuild(); };
  $("#heat").onchange = (e) => { S.heat = e.target.checked; renderResults(); };
  $("#export-btn").onclick = exportDialog;
  $("#combine-btn") && ($("#combine-btn").onclick = () => combineDialog(S.rows.filter((n) => !isMR(n) && varByName(n)?.binary)));
}

let buildSeq = 0;
async function rebuild() {
  if (S.view !== "analyze") { render(); return; }
  renderVarList();
  if (!S.rows.length) { S.results = []; renderAnalyze(); return; }
  const seq = ++buildSeq;
  S.building = true;
  renderAnalyze();
  try {
    const res = await api("/api/tables", { rows: S.rows, cols: S.cols, nested: S.nested, show_missing: S.showMissing });
    if (seq !== buildSeq) return;
    S.results = res.tables.map((t) => {
      t.test_results = (t.tests || []).map((s) => S.testCache[testKey(s)]).filter(Boolean);
      return t;
    });
  } catch (e) { if (seq === buildSeq) { fail(e); S.results = []; } }
  if (seq === buildSeq) { S.building = false; renderAnalyze(); }
}

function renderResults() {
  const area = $("#results-area");
  if (!area) return;
  if (S.building && !S.results.length) { area.innerHTML = `<div class="loading"><span class="spinner"></span>Making tables…</div>`; return; }
  if (!S.rows.length) { area.innerHTML = guideHTML(); wireGuide(); return; }
  const n = S.results.length;
  const inc = S.results.filter((t) => !t.exclude && t.kind !== "error").length;
  area.innerHTML = `
    <div class="results-head"><b>${plural(n, "table")}</b>${n > 1 ? `<span>· ${inc} selected for export</span>` : ""}
      ${S.building ? '<span class="spinner" style="margin-left:6px"></span>' : ""}</div>
    <div class="results">${S.results.map(cardHTML).join("")}</div>`;
  wireCards(area);
}

function guideHTML() {
  const vars = S.ds.variables;
  const cats = vars.filter((v) => v.kind === "categorical");
  const nums = vars.filter((v) => v.kind === "numeric" && v.name !== S.ds.weight);
  const ex = [];
  if (cats[0]) ex.push({ t: "See how answers are spread", d: `Click any question to get a frequency table with counts and percentages.`, rows: [cats[0].name], cols: [], label: `Try: ${cats[0].title}` });
  if (cats.length > 1) ex.push({ t: "Compare groups", d: "Put one question in Rows and another in Columns to make a crosstab, with a test to see if they are related.", rows: [cats[cats.length > 2 ? 2 : 1].name], cols: [cats[cats.length > 2 ? 1 : 0].name], label: `Try: ${cats[cats.length > 2 ? 2 : 1].title} by ${cats[cats.length > 2 ? 1 : 0].title}` });
  if (nums[0] && cats[0]) ex.push({ t: "Compare averages", d: "Put a number like age or income in Rows and a group in Columns to compare averages.", rows: [nums[nums.length > 2 ? 2 : 0].name], cols: [cats[0].name], label: `Try: ${nums[nums.length > 2 ? 2 : 0].title} by ${cats[0].title}` });
  GUIDE_EX = ex;
  return `<div class="guide">${ex.map((e, i) => `<div class="tip"><b>${esc(e.t)}</b><span>${esc(e.d)}</span><br><button class="link ex" data-ex="${i}">${esc(e.label)} ${ICON.arrow}</button></div>`).join("")}</div>`;
}
let GUIDE_EX = [];
function wireGuide() {
  document.querySelectorAll("[data-ex]").forEach((b) => b.onclick = () => {
    const e = GUIDE_EX[+b.dataset.ex]; S.rows = e.rows; S.cols = e.cols; rebuild();
  });
}

// ---------------------------------------------------------------- one result card
function cardHTML(t, i) {
  const tools = `<div class="tools">
      ${S.results.length > 1 && t.kind !== "error" ? `<label class="include" title="Include this table when exporting"><input type="checkbox" data-include="${i}" ${t.exclude ? "" : "checked"}>Export</label>` : ""}
      <button class="icon-btn" data-drop="${i}" title="Remove this table">${ICON.x}</button></div>`;
  if (t.kind === "error") {
    return `<article class="card" data-card="${i}"><div class="card-head"><div><h3>${esc(t.title)}</h3></div>${tools}</div>
      <div class="card-error">${esc(t.message)}</div></article>`;
  }
  return `<article class="card ${t.exclude ? "excluded" : ""}" data-card="${i}">
    <div class="card-head"><div><h3>${esc(t.title)}</h3><div class="sub">${esc(t.subtitle)}</div></div>${tools}</div>
    <div class="table-wrap">${tableHTML(t)}</div>
    ${t.notes && t.notes.length ? `<div class="notes">${t.notes.map(esc).join(" ")}</div>` : ""}
    ${t.interpretation && t.interpretation.length ? `<div class="reading"><h4>${ICON.spark} What this shows</h4><ul>${t.interpretation.map((s) => `<li>${esc(s)}</li>`).join("")}</ul></div>` : ""}
    ${testsHTML(t, i)}
  </article>`;
}

function tableHTML(t) {
  const counts = t.value_type === "counts";
  const per = counts && S.display === "both" ? 2 : 1;
  const groups = t.groups;
  const gstart = groups.map((g, j) => j > 0 && g !== groups[j - 1]);
  const isFreq = (t.kind === "frequency" || t.kind === "mr") && !t.col_vars.length;
  const heat = S.heat && counts && (t.kind === "crosstab" || t.kind === "mr") && t.col_vars.length && S.display !== "n";
  const header = t.header.filter((row) => row.some((c) => c.text));
  const needSub = counts && (per === 2 || !t.col_vars.length);
  let h = "<thead>";
  header.forEach((row, li) => {
    const last = li === header.length - 1 && !needSub;
    h += "<tr>";
    h += `<th class="stub">${last ? esc(t.stub) : ""}</th>`;
    let pos = 0;
    row.slice(1).forEach((c) => {
      const cls = [c.var ? "varh" : "", gstart[pos] ? "gstart" : ""].join(" ");
      h += `<th colspan="${c.span * per}" class="${cls}">${esc(c.text)}</th>`;
      pos += c.span;
    });
    if (isFreq) h += "<th></th>";
    h += "</tr>";
  });
  if (needSub) {
    h += `<tr><th class="stub">${esc(t.stub)}</th>`;
    groups.forEach((g, j) => {
      const gs = gstart[j] ? " gstart" : "";
      if (per === 2) h += `<th class="sub${gs}">N</th><th class="sub">%</th>`;
      else h += `<th class="sub${gs}">${S.display === "n" ? "N" : "%"}</th>`;
    });
    if (isFreq) h += "<th></th>";
    h += "</tr>";
  }
  h += "</thead><tbody>";
  const statKeys = t.stat_columns;
  for (const r of t.rows) {
    h += `<tr class="${r.type}"><td class="lbl" title="${esc(r.label)}">${esc(r.label)}</td>`;
    r.cells.forEach((c, j) => {
      const gs = gstart[j] ? " gstart" : "";
      if (counts) {
        const p = c[S.pct === "c" || isFreq ? "c" : S.pct];
        const bg = heat && r.type === "cat" && groups[j] !== 0 && p ? ` style="background:rgba(15,118,110,${Math.min(0.32, (p / 100) * 0.42).toFixed(3)})"` : "";
        if (S.display !== "pct") h += `<td class="${gs}"${S.display === "n" ? bg : ""}>${fmtN(c.n)}</td>`;
        if (S.display !== "n") h += `<td class="p${S.display === "pct" ? gs : ""}"${bg}>${fmtP(p)}</td>`;
      } else {
        h += `<td class="${gs}">${fmtStat(c.value, r.stat || (statKeys ? statKeys[j] : ""))}</td>`;
      }
    });
    if (isFreq) {
      const p = (counts ? r.cells[0].c : r.cells[2] && r.cells[2].value) || 0;
      h += r.type === "cat" ? `<td class="barcell"><div class="mini-bar"><div style="width:${p}%"></div></div></td>` : "<td></td>";
    }
    h += "</tr>";
  }
  return `<table class="qt">${h}</tbody></table>`;
}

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
  return `<div class="tests"><h4>${results ? "Statistical tests" : anyPrimaryLeft ? "Suggested test" : "Optional test"}</h4>
    ${results}${pills ? `<div class="test-pills" style="${results ? "margin-top:10px" : ""}">${pills}</div>` : ""}</div>`;
}

function resultHTML(r) {
  const sigText = verdictText(r);
  const stats = [];
  if (r.statistic_label && r.statistic !== null) stats.push(`${esc(r.statistic_label)} <b>${r.statistic.toFixed(r.test === "correlation" ? 3 : 2)}</b>`);
  if (r.df !== null && r.df !== undefined && r.df !== "") stats.push(`df <b>${esc(r.df)}</b>`);
  stats.push(`p <b>${fmtPv(r.p)}</b>`);
  if (r.effect !== null && r.effect !== undefined && r.effect_label !== r.statistic_label) stats.push(`${esc(r.effect_label)} <b>${Math.abs(r.effect).toFixed(2)}</b>${r.effect_words ? ` (${esc(r.effect_words)})` : ""}`);
  if (r.spearman !== undefined && r.spearman !== null) stats.push(`Spearman ρ <b>${r.spearman.toFixed(3)}</b>`);
  stats.push(`N <b>${fmtN(r.n)}</b>`);
  return `<div class="test-result">
    <div class="verdict ${r.significant ? "sig" : "ns"}"><span class="dot"></span>${esc(sigText)}<span class="tname">${esc(r.name)}</span></div>
    <div class="test-body">
      <div class="test-stats">${stats.join("<span>·</span>")}</div>
      <ul>${r.interpretation.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
      ${(r.warnings || []).map((w) => `<div class="warn">${esc(w)}</div>`).join("")}
    </div></div>`;
}

function verdictText(r) {
  const sig = r.significant;
  switch (r.test) {
    case "chi2": case "fisher": return sig ? "Related: a real association" : "No clear relationship";
    case "gof": return sig ? "Answers are not equally common" : "Answers are about equally common";
    case "correlation": return sig ? "A real relationship" : "No clear relationship";
    default: return sig ? "A real difference between groups" : "No clear difference between groups";
  }
}

function wireCards(area) {
  area.querySelectorAll("[data-include]").forEach((c) => c.onchange = () => {
    S.results[+c.dataset.include].exclude = !c.checked; renderResults();
  });
  area.querySelectorAll("[data-drop]").forEach((b) => b.onclick = () => {
    const t = S.results[+b.dataset.drop];
    S.results.splice(+b.dataset.drop, 1);
    if (t && S.rows.includes(t.row_var) && !S.results.some((x) => x.row_var === t.row_var)) S.rows = S.rows.filter((n) => n !== t.row_var);
    renderAnalyze(); renderVarList();
  });
  area.querySelectorAll("[data-test]").forEach((b) => b.onclick = async () => {
    const t = S.results[+b.dataset.test];
    const s = t.tests.find((x) => testKey(x) === b.dataset.key);
    b.classList.add("busy");
    try {
      const res = (await api("/api/test", { test: s.test, row: s.row, col: s.col })).result;
      res._key = testKey(s);
      S.testCache[res._key] = res;
      t.test_results = [...(t.test_results || []), res];
    } catch (e) { fail(e); }
    const card = area.querySelector(`[data-card="${b.dataset.test}"]`);
    if (card) { card.outerHTML = cardHTML(t, +b.dataset.test); wireCards(area); }
  });
}

// ---------------------------------------------------------------- export
function exportDialog() {
  const list = S.results.filter((t) => !t.exclude && t.kind !== "error");
  if (!list.length) return toast("There are no tables to export.", "error");
  let layout = "sheets";
  const shown = { both: "Counts and percentages", n: "Counts only", pct: "Percentages only" }[S.display];
  modal(`
    <h3>Export to Excel</h3>
    <p>${plural(list.length, "table")} with their explanations and any tests you ran. Shows: ${esc(shown)}.</p>
    <div class="choice-list">
      <label class="choice on"><input type="radio" name="layout" value="sheets" checked><span><b>One sheet per table</b><small>Plus a contents sheet with links to each table.</small></span></label>
      <label class="choice"><input type="radio" name="layout" value="single"><span><b>All tables on one sheet</b><small>Easy to scroll, print or copy into a report.</small></span></label>
    </div>
    <div class="actions"><button class="btn" data-close>Cancel</button><button class="btn btn-primary" id="do-export">${ICON.excel}<span>Save Excel file</span></button></div>`,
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
  const body = { tables: list, display: S.display, pct: S.pct, layout, filename };
  try {
    if (desktop()) {
      const path = await window.pywebview.api.save_path(filename);
      if (!path) return;
      await api("/api/export", { ...body, path });
      toast(`Saved ${path.split(/[\\/]/).pop()}`, "", { label: "Show in folder", run: () => window.pywebview.api.open_folder(path) });
    } else {
      const r = await api("/api/export", body, { raw: true });
      const blob = await r.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = filename; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      toast(`Exported ${plural(list.length, "table")} to ${filename}`);
    }
  } catch (e) { fail(e); }
}

// ---------------------------------------------------------------- modal
let onModalClose = null;
function modal(html, wire, onClose) {
  closeModal();
  onModalClose = onClose || null;
  const back = document.createElement("div");
  back.className = "modal-back";
  back.innerHTML = `<div class="modal" role="dialog" aria-modal="true">${html}</div>`;
  back.onclick = (e) => { if (e.target === back || e.target.closest("[data-close]")) { closeModal(true); } };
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
