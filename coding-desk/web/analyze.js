/* Coding Desk: Analyze tab.
   Views for qualitative / mixed-methods analysis of coded video:
     frequencies, codes compared across groups, co-occurrence (matrix + network), codeline, intercoder reliability.
   Every chart drills down to the coded segments behind it, and every view downloads its table as CSV.
   Counting rule follows Settings > "Count a sub-code toward its parent code" (the same rule the CSV exports use):
   on, a parent code counts every note coded with it or any of its sub-codes (like MAXQDA / NVivo); off, exact codes only.
   Uses globals from the main page: api, esc, S, toast, openVideoAt. */
(function () {
  "use strict";
  const $a = sel => document.querySelector("#analyze " + sel);
  const VIEWS = [
    ["freq", "Code frequencies", "How widespread each code is"],
    ["compare", "Compare groups", "Codes across platform, lean, creator type..."],
    ["cooc", "Co-occurrence", "Which codes appear together"],
    ["network", "Code network", "Codes linked by co-occurrence"],
    ["codeline", "Codeline", "Where codes fall within videos"],
    ["irr", "Intercoder reliability", "Video-level agreement, two coders"],
    ["-", "Text"],
    ["words", "Distinctive words", "Words that set one group apart"],
    ["kwic", "Keyword in context", "Every use of a word, in its sentence"],
    ["codewords", "Words by code", "Vocabulary around coded moments"],
  ];
  const A = {
    data: null, view: "freq", built: false,
    f: { coder: "", platform: "", status: "", depth: 2 },
    o: { freqSort: "tree", group: "platform", measure: "videos", unit: "note", norm: "count", minEdge: 2,
         lineMode: "all", lineVideo: "", irrA: "", irrB: "", netParents: "hide",
         src: "transcripts", wGroup: "p:p_lean", wA: "", wB: "*", wMethod: "logodds", phrases: "on", pron: "drop",
         kwic: "", kwicSrc: "transcripts", kwicWin: 8, cwCode: "", cwWin: 10 },
  };
  try { Object.assign(A.o, JSON.parse(localStorage.getItem("cd_an_o") || "{}")); Object.assign(A.f, JSON.parse(localStorage.getItem("cd_an_f") || "{}")); A.view = localStorage.getItem("cd_an_view") || A.view; } catch (e) {}
  const persist = () => { try { localStorage.setItem("cd_an_o", JSON.stringify(A.o)); localStorage.setItem("cd_an_f", JSON.stringify(A.f)); localStorage.setItem("cd_an_view", A.view); } catch (e) {} };

  /* ---------------- helpers ---------------- */
  const pct = x => (x == null || isNaN(x)) ? "–" : Math.round(x * 100) + "%";
  const num = (x, d = 1) => (x == null || isNaN(x)) ? "–" : (+x).toFixed(d).replace(/\.0+$/, "");
  const fmtT = t => { const s = Math.max(0, Math.round(t)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); };
  const isDark = () => matchMedia("(prefers-color-scheme: dark)").matches;
  const RAMP_L = ["#cde2fb", "#b7d3f6", "#9ec5f4", "#86b6ef", "#6da7ec", "#5598e7", "#3987e5", "#2a78d6", "#256abf", "#1c5cab", "#184f95", "#104281", "#0d366b"];
  const RAMP_D = ["#0d366b", "#104281", "#184f95", "#1c5cab", "#256abf", "#2a78d6", "#3987e5", "#5598e7", "#6da7ec", "#86b6ef", "#9ec5f4", "#b7d3f6", "#cde2fb"];
  function seq(t) {                       // sequential blue: t in 0..1 -> [fill, text color]
    const r = isDark() ? RAMP_D : RAMP_L, i = Math.min(r.length - 1, Math.max(0, Math.round(t * (r.length - 1))));
    const strong = isDark() ? i >= 8 : i >= 6;
    return [r[i], strong ? (isDark() ? "#0b1220" : "#ffffff") : "var(--ink)"];
  }
  const rampCss = () => "linear-gradient(90deg," + (isDark() ? RAMP_D : RAMP_L).join(",") + ")";
  const css = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const coderColor = i => ["var(--s1)", "var(--s2)", "var(--s3)"][i] || "var(--muted)";
  function hash(s) { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return (h >>> 0) / 4294967295; }
  function csvDownload(name, head, rows) {
    const q = v => { let s = v == null ? "" : String(v);
      if (typeof v === "string" && /^[=+\-@\t\r]/.test(s) && !/^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(s.trim())) s = "'" + s;   // never runs as a formula in Excel
      return /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s; };
    const text = "﻿" + [head, ...rows].map(r => r.map(q).join(",")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" })); a.download = name; a.click(); URL.revokeObjectURL(a.href);
  }

  /* tooltip */
  let tipEl;
  function tip(e, html) { tipEl.innerHTML = html; tipEl.hidden = false; const pad = 14, w = tipEl.offsetWidth, h = tipEl.offsetHeight;
    let x = e.clientX + pad, y = e.clientY + pad; if (x + w > innerWidth - 8) x = e.clientX - w - pad; if (y + h > innerHeight - 8) y = e.clientY - h - pad;
    tipEl.style.left = x + "px"; tipEl.style.top = y + "px"; }
  const untip = () => { tipEl.hidden = true; };
  function bindTips(root, getHtml) {      // elements with data-tip index into getHtml
    root.addEventListener("mousemove", e => { const el = e.target.closest("[data-tip]"); if (el && root.contains(el)) tip(e, getHtml(el)); else untip(); });
    root.addEventListener("mouseleave", untip);
  }

  /* ---------------- data model ---------------- */
  let M = null;                           // derived each render: filtered videos/notes, code tree, lookups
  function derive() {
    const d = A.data, byId = {}, kids = {};
    d.codes.forEach(c => { byId[c.id] = c; (kids[c.parent || ""] = kids[c.parent || ""] || []).push(c); });
    const tree = [];
    (function walk(p) { (kids[p] || []).forEach(c => { tree.push(c); walk(c.id); }); })("");
    d.codes.forEach(c => { if (!tree.includes(c)) tree.push(c); });          // orphans, just in case
    const coderCount = {};
    d.notes.forEach(n => { coderCount[n.coder || "(no name)"] = (coderCount[n.coder || "(no name)"] || 0) + 1; });
    const coders = Object.keys(coderCount).sort((a, b) => coderCount[b] - coderCount[a]);
    if (A.f.coder && A.f.coder !== "*" && !coders.includes(A.f.coder)) A.f.coder = "";
    const coder = A.f.coder || coders[0] || "*";
    const vids = d.videos.filter(v => (!A.f.platform || v.platform === A.f.platform) && (!A.f.status || (A.f.status === "done" ? v.done : !v.done)));
    const vset = new Set(vids.map(v => v.key));
    const notes = d.notes.filter(n => vset.has(n.video) && (coder === "*" || (n.coder || "(no name)") === coder));
    const roll = d.rollup !== false;                     // Settings: count sub-codes toward their parents (as the exports do)
    d.notes.forEach(n => { delete n._eff; });
    const eff = n => { if (!n._eff) { const s = new Set(n.codes); if (roll) n.codes.forEach(id => (byId[id] ? byId[id].ancestors : []).forEach(a => s.add(a))); n._eff = s; } return n._eff; };
    const coded = vids.filter(v => notes.some(n => n.video === v.key));
    const visible = tree.filter(c => c.depth < A.f.depth);
    const vByKey = Object.fromEntries(d.videos.map(v => [v.key, v]));
    const related = (a, b) => roll && (byId[a].ancestors.includes(b) || byId[b].ancestors.includes(a));   // only always-together when rolled up
    M = { byId, tree, visible, coders, coderCount, coder, vids, coded, notes, eff, vByKey, related, roll };
  }
  const rollNote = () => M.roll ? "Counts include sub-codes." : "Exact codes only: sub-codes don't count toward their parents (Settings).";
  const notesWith = (id, notes = M.notes) => notes.filter(n => M.eff(n).has(id));
  const videosWith = (id, notes = M.notes) => new Set(notesWith(id, notes).map(n => n.video));
  const codeLabel = (c, extra = "") => `<span class="an-code d${c.depth}" style="--cc:${c.color || colorOf(c)};padding-left:${c.depth * 16}px" title="${esc(c.path + (c.definition ? " — " + c.definition : ""))}"><span class="dot"></span><span class="nm">${esc(c.name)}</span>${extra}</span>`;
  function colorOf(c) { let cur = c, n = 0; while (cur && n++ < 8) { if (cur.color) return cur.color; cur = M.byId[cur.parent]; } return "#7a8794"; }
  const coderLabel = c => c === "*" ? "all coders" : c;

  /* ---------------- shell ---------------- */
  function build() {
    const root = document.getElementById("analyze");
    root.innerHTML = `<div class="an">
      <nav class="an-nav" aria-label="Analyses">${VIEWS.map(([k, t, s]) => k === "-" ? `<div class="an-navh">${t}</div>` : `<button type="button" data-view="${k}"><b>${t}</b><small>${s}</small></button>`).join("")}</nav>
      <section class="an-main">
        <div class="an-filters">
          <label>Coder<select id="anCoder"></select></label>
          <label>Platform<select id="anPlat"><option value="">All platforms</option><option>TikTok</option><option>YouTube</option></select></label>
          <label>Videos<select id="anStatus"><option value="">Any status</option><option value="done">Finished only</option><option value="open">Not finished</option></select></label>
          <label>Code levels<select id="anDepth"><option value="1">Top-level codes</option><option value="2">Two levels</option><option value="3">Three levels</option><option value="9">All levels</option></select></label>
          <span class="sum" id="anSum"></span>
        </div>
        <div class="an-card">
          <div class="an-head"><h2 id="anTitle"></h2><p class="an-sub" id="anSubtitle"></p></div>
          <div class="an-ctrl" id="anCtrl"></div>
          <div class="an-chart" id="anChart"></div>
          <div class="an-foot" id="anFoot"></div>
        </div>
      </section>
      <aside class="an-drawer" id="anDrawer" hidden><div class="dh"><div><h3 id="anDTitle"></h3><p id="anDSub"></p></div><button type="button" id="anDClose">Close</button></div><div class="list" id="anDList"></div></aside>
      <div class="an-tip" id="anTip" hidden></div></div>`;
    tipEl = $a("#anTip");
    $a(".an-nav").onclick = e => { const b = e.target.closest("[data-view]"); if (b) { A.view = b.dataset.view; persist(); render(); } };
    const onF = (id, k, cast = String) => { $a(id).onchange = e => { A.f[k] = cast(e.target.value); persist(); render(); }; };
    onF("#anCoder", "coder"); onF("#anPlat", "platform"); onF("#anStatus", "status"); onF("#anDepth", "depth", Number);
    $a("#anDClose").onclick = () => { $a("#anDrawer").hidden = true; };
    document.addEventListener("keydown", e => { if (e.key === "Escape" && !$a("#anDrawer").hidden) $a("#anDrawer").hidden = true; });
    window.addEventListener("resize", () => { if (!document.getElementById("analyze").hidden && (A.view === "network" || A.view === "codeline")) render(); });
    A.built = true;
  }

  async function open() {
    if (!A.built) build();
    $a("#anChart").innerHTML = `<p class="an-empty">Loading your coding...</p>`;
    A.text = null;                                   // transcripts reload lazily (new videos may have been collected)
    try { A.data = await api("/api/analysis"); } catch (e) { $a("#anChart").innerHTML = `<p class="an-empty">Couldn't load the data: ${esc(e.message)}</p>`; return; }
    render();
  }

  function render() {
    untip();
    derive();
    document.querySelectorAll("#analyze .an-nav [data-view]").forEach(b => b.classList.toggle("on", b.dataset.view === A.view));
    $a("#anCoder").innerHTML = M.coders.map((c, i) => `<option value="${esc(c)}">${esc(c)}${i === 0 ? " (most notes)" : ""}</option>`).join("") + `<option value="*">All coders together</option>`;
    $a("#anCoder").value = A.f.coder || M.coders[0] || "*";
    $a("#anPlat").value = A.f.platform; $a("#anStatus").value = A.f.status; $a("#anDepth").value = String(A.f.depth);
    const irr = A.view === "irr";
    ["#anCoder"].forEach(s => { $a(s).disabled = irr; $a(s).title = irr ? "Reliability always compares two coders (choose them below)" : ""; });
    $a("#anSum").innerHTML = irr ? "" : `<b>${M.coded.length}</b> coded videos &middot; <b>${M.notes.length}</b> notes &middot; ${esc(coderLabel(M.coder))}`;
    $a("#anCtrl").innerHTML = ""; $a("#anFoot").innerHTML = "";
    const V = { freq: viewFreq, compare: viewCompare, cooc: viewCooc, network: viewNetwork, codeline: viewCodeline, irr: viewIrr,
                words: viewWords, kwic: viewKwic, codewords: viewCodeWords }[A.view] || viewFreq;
    if (["words", "kwic", "codewords"].includes(A.view) && !A.text) { $a("#anChart").innerHTML = `<p class="an-empty">Loading transcripts and comments...</p>`;
      api("/api/text").then(t => { A.text = t.videos; render(); }).catch(e => { $a("#anChart").innerHTML = `<p class="an-empty">Couldn't load transcripts: ${esc(e.message)}</p>`; }); setHead(VIEWS.find(x => x[0] === A.view)[1], ""); return; }
    if (!A.data.notes.length) { setHead("Nothing to analyze yet", "Code a few videos in the Code tab, then come back."); $a("#anChart").innerHTML = ""; return; }
    V();
  }
  function setHead(t, sub) { $a("#anTitle").textContent = t; $a("#anSubtitle").innerHTML = sub; }
  function foot(html, csv) {                       // csv: {name, head, rows}
    $a("#anFoot").innerHTML = `<span>${html}</span><span class="sp"></span>` + (csv ? `<button type="button" id="anCsv">Download table (CSV)</button>` : "");
    if (csv) $a("#anCsv").onclick = () => csvDownload(csv.name, csv.head, csv.rows);
  }
  function seg2(key, opts, label) {                // a small segmented control bound to A.o[key]
    return `<label>${label}<span class="seg2" data-o="${key}">${opts.map(([v, t]) => `<button type="button" data-v="${v}" class="${String(A.o[key]) === String(v) ? "on" : ""}">${t}</button>`).join("")}</span></label>`;
  }
  function bindCtrl() {
    $a("#anCtrl").querySelectorAll(".seg2").forEach(g => g.onclick = e => { const b = e.target.closest("[data-v]"); if (!b) return;
      const k = g.dataset.o, cur = A.o[k]; A.o[k] = typeof cur === "number" ? Number(b.dataset.v) : b.dataset.v; persist(); render(); });
    $a("#anCtrl").querySelectorAll("select[data-o]").forEach(s => s.onchange = () => { A.o[s.dataset.o] = s.value; persist(); render(); });
  }
  const noCoded = () => { $a("#anChart").innerHTML = `<p class="an-empty">No coded videos match these filters.</p>`; };

  /* ---------------- drill-down: the coded segments behind a number ---------------- */
  function segments(title, sub, notes) {
    const d = A.data, textFields = d.fields.filter(f => f.type === "text"), metaFields = d.fields.filter(f => f.type !== "text");
    const list = notes.slice().sort((a, b) => (a.video === b.video ? a.t - b.t : (M.vByKey[a.video].title || "").localeCompare(M.vByKey[b.video].title || "")));
    $a("#anDTitle").textContent = title;
    $a("#anDSub").innerHTML = `${list.length} coded segment${list.length === 1 ? "" : "s"} in ${new Set(list.map(n => n.video)).size} video${new Set(list.map(n => n.video)).size === 1 ? "" : "s"}` + (sub ? " &middot; " + sub : "");
    $a("#anDList").innerHTML = list.slice(0, 400).map((n, i) => {
      const v = M.vByKey[n.video], ci = M.coders.indexOf(n.coder);
      const quotes = textFields.map(f => n.fields[f.id]).filter(Boolean);
      const meta = metaFields.map(f => n.fields[f.id] != null ? `${esc(f.name)}: ${esc(n.fields[f.id])}` : "").filter(Boolean);
      const tags = n.codes.map(id => M.byId[id]).filter(Boolean).map(c => `<span class="tag" style="--cc:${colorOf(c)}" title="${esc(c.path)}">${esc(c.name)}</span>`).join("");
      return `<div class="an-seg"><div class="vt">${esc(v.title || v.key)}</div>
        <div class="meta"><span>@${esc(v.creator)}</span><span>${esc(v.platform)}</span><span>at ${fmtT(n.t)}</span><span class="cdr" style="--c:${coderColor(ci)}"><i></i>${esc(n.coder)}</span>${meta.map(m => `<span>${m}</span>`).join("")}</div>
        ${n.text ? `<div class="txt">${esc(n.text)}</div>` : ""}${quotes.map(q => `<div class="q">“${esc(q)}”</div>`).join("")}
        <div class="row2"><div class="tags">${tags}</div><span class="sp"></span><button type="button" class="go" data-i="${i}">Open at ${fmtT(n.t)}</button></div></div>`;
    }).join("") + (list.length > 400 ? `<p class="an-empty">Showing the first 400.</p>` : "") || `<p class="an-empty">No segments.</p>`;
    $a("#anDList").onclick = e => { const b = e.target.closest(".go"); if (b) { const n = list[+b.dataset.i]; $a("#anDrawer").hidden = true; openVideoAt(n.video, n.t); } };
    $a("#anDrawer").hidden = false; $a("#anDList").scrollTop = 0;
  }

  /* ---------------- 1. code frequencies ---------------- */
  function viewFreq() {
    setHead("Code frequencies", `How widespread each code is among the <b>${M.coded.length}</b> coded videos (${esc(coderLabel(M.coder))}). The bar is the share of videos where the code appears at least once; ${M.roll ? "a parent code includes its sub-codes" : "each code counts only where it was picked itself (sub-code roll-up is off in Settings)"}. Click a row to read the segments.`);
    $a("#anCtrl").innerHTML = seg2("freqSort", [["tree", "Codebook order"], ["freq", "Most widespread first"]], "Order");
    bindCtrl();
    if (!M.coded.length) return noCoded();
    let rows = M.visible.map(c => { const ns = notesWith(c.id); return { c, notes: ns.length, videos: new Set(ns.map(n => n.video)).size }; });
    if (A.o.freqSort === "freq") rows = rows.slice().sort((a, b) => b.videos - a.videos || b.notes - a.notes);
    const N = M.coded.length;
    $a("#anChart").innerHTML = `<div class="an-bars"><div class="hd">Code</div><div class="hd">Share of coded videos</div><div class="hd val">videos &middot; notes</div>` +
      rows.map((r, i) => { const c = r.c, ind = A.o.freqSort === "freq" ? { ...c, depth: c.depth } : c;
        return `<div data-i="${i}" data-tip="${i}">${codeLabel(A.o.freqSort === "freq" ? { ...ind, depth: 0, name: c.depth ? c.path.split(" > ").slice(-2).join(" › ") : c.name } : c)}</div>
          <div data-i="${i}" data-tip="${i}"><div class="track"><div class="bar" style="width:${N ? r.videos / N * 100 : 0}%"></div></div></div>
          <div class="val" data-i="${i}" data-tip="${i}"><b>${pct(r.videos / N)}</b>${r.videos} &middot; ${r.notes}</div>`; }).join("") + `</div>`;
    const box = $a(".an-bars");
    box.onclick = e => { const el = e.target.closest("[data-i]"); if (!el) return; const r = rows[+el.dataset.i]; segments(r.c.path, esc(coderLabel(M.coder)), notesWith(r.c.id)); };
    box.onmouseover = e => { const el = e.target.closest("[data-i]"); box.querySelectorAll(".hov").forEach(x => x.classList.remove("hov")); if (el) box.querySelectorAll(`[data-i="${el.dataset.i}"]`).forEach(x => x.classList.add("hov")); };
    bindTips(box, el => { const r = rows[+el.dataset.tip]; return `<b>${esc(r.c.path)}</b><br>${r.videos} of ${N} coded videos (${pct(r.videos / N)})<br>${r.notes} notes${r.c.definition ? `<br><span class="m">${esc(r.c.definition)}</span>` : ""}`; });
    foot(`${rollNote()} ${M.coded.length} videos, ${M.notes.length} notes.`,
      { name: "code_frequencies.csv", head: ["code", "level", "videos_with_code", "share_of_coded_videos", "notes_with_code"], rows: rows.map(r => [r.c.path, r.c.depth + 1, r.videos, (r.videos / N).toFixed(3), r.notes]) });
  }

  /* ---------------- 2. compare groups (code x group matrix) ---------------- */
  function groupings() {
    const g = [["platform", "Platform", v => v.platform || "(unknown)"]];
    A.data.properties.forEach(p => { if (p.type === "choice" || p.type === "bool" || p.type === "number")
      g.push(["p:" + p.id, p.name, v => { const x = v.props[p.id]; return x == null || x === "" ? "(not set)" : p.type === "bool" ? (x ? "Yes" : "No") : p.type === "number" ? num(x, 0) : String(x); }, p]); });
    g.push(["creator", "Creator", v => "@" + (v.creator || "unknown")]);
    if (M.coder === "*" && M.coders.length > 1) g.push(["coder", "Coder", null]);
    return g;
  }
  function viewCompare() {
    const gs = groupings(); if (!gs.some(g => g[0] === A.o.group)) A.o.group = "platform";
    const [gkey, gname, gfn, gprop] = gs.find(g => g[0] === A.o.group);
    setHead("Compare groups", `How often each code appears in different kinds of videos: the core comparison in mixed-methods content analysis (like MAXQDA's Code Matrix Browser). Darker = more. Click a cell to read its segments.`);
    $a("#anCtrl").innerHTML = `<label>Compare by<select data-o="group">${gs.map(g => `<option value="${g[0]}" ${g[0] === A.o.group ? "selected" : ""}>${esc(g[1])}</option>`).join("")}</select></label>` +
      seg2("measure", [["videos", "% of videos"], ["perVideo", "Notes per video"], ["share", "% of notes"]], "Measure");
    bindCtrl();
    if (!M.coded.length) return noCoded();
    // columns: each group value with the coded videos (or, for coder, notes) in it
    let cols;
    if (gkey === "coder") cols = M.coders.map(c => ({ name: c, notes: M.notes.filter(n => n.coder === c) })).map(c => ({ ...c, vids: new Set(c.notes.map(n => n.video)) }));
    else {
      const by = {};
      M.coded.forEach(v => { const k = gfn(v); (by[k] = by[k] || []).push(v.key); });
      let names = Object.keys(by);
      const order = gprop && gprop.type === "choice" ? gprop.choices : null;
      names.sort((a, b) => a === "(not set)" ? 1 : b === "(not set)" ? -1 : order ? order.indexOf(a) - order.indexOf(b) : gkey === "creator" ? by[b].length - by[a].length : a.localeCompare(b, undefined, { numeric: true }));
      if (gkey === "creator") names = names.slice(0, 16);
      cols = names.map(k => { const vids = new Set(by[k]); return { name: k, vids, notes: M.notes.filter(n => vids.has(n.video)) }; });
    }
    const val = (c, col) => { const ns = notesWith(c.id, col.notes);
      if (A.o.measure === "videos") return { v: col.vids.size ? new Set(ns.map(n => n.video)).size / col.vids.size : null, ns };
      if (A.o.measure === "perVideo") return { v: col.vids.size ? ns.length / col.vids.size : null, ns };
      return { v: col.notes.length ? ns.length / col.notes.length : null, ns }; };
    const grid = M.visible.map(c => cols.map(col => val(c, col)));
    const max = Math.max(1e-9, ...grid.flat().map(x => x.v || 0));
    const fmtV = x => A.o.measure === "perVideo" ? num(x, 1) : pct(x);
    const thin = col => col.vids.size < 5;
    $a("#anChart").innerHTML = `<table class="an-mx"><thead><tr><th></th>${cols.map(col => `<th class="${thin(col) ? "thin" : ""}" title="${esc(col.name)}">${esc(col.name.length > 22 ? col.name.slice(0, 21) + "…" : col.name)}<span class="n">n = ${col.vids.size}</span></th>`).join("")}</tr></thead><tbody>` +
      M.visible.map((c, i) => `<tr><th>${codeLabel(c)}</th>${grid[i].map((x, j) => { if (x.v == null) return `<td class="na"></td>`;
        const [bg, fg] = seq(x.v / max); return `<td class="${x.v === 0 ? "zero" : ""} ${thin(cols[j]) ? "thin" : ""}" data-r="${i}" data-c="${j}" data-tip="1" style="${x.v ? `background:${bg};color:${fg}` : ""}">${x.v ? fmtV(x.v) : "·"}</td>`; }).join("")}</tr>`).join("") + `</tbody></table>`;
    const tb = $a(".an-mx");
    tb.onclick = e => { const td = e.target.closest("td[data-r]"); if (!td) return; const c = M.visible[+td.dataset.r], col = cols[+td.dataset.c];
      segments(c.path, `${esc(gname)}: ${esc(col.name)}`, grid[+td.dataset.r][+td.dataset.c].ns); };
    bindTips(tb, td => { const c = M.visible[+td.dataset.r], col = cols[+td.dataset.c], x = grid[+td.dataset.r][+td.dataset.c];
      const nv = new Set(x.ns.map(n => n.video)).size;
      return `<b>${esc(c.path)}</b><br>${esc(gname)}: ${esc(col.name)}<br>${nv} of ${col.vids.size} videos &middot; ${x.ns.length} of ${col.notes.length} notes${thin(col) ? `<br><span class="m">Fewer than 5 videos: read with caution</span>` : ""}`; });
    foot(`<span class="an-legend">0 <span class="ramp" style="background:${rampCss()}"></span> ${fmtV(max)}</span> Faded columns have fewer than 5 videos. ${rollNote()}`,
      { name: `codes_by_${gname.toLowerCase().replace(/\W+/g, "_")}.csv`, head: ["code", ...cols.map(c => `${c.name} (n=${c.vids.size})`)],
        rows: M.visible.map((c, i) => [c.path, ...grid[i].map(x => x.v == null ? "" : (+x.v).toFixed(3))]) });
  }

  /* ---------------- 3. co-occurrence ---------------- */
  function coocModel() {                  // pairwise co-occurrence among visible codes
    const codes = M.visible, unit = A.o.unit;
    const units = unit === "note" ? M.notes.map(n => ({ key: n.id, set: M.eff(n), notes: [n] }))
      : M.coded.map(v => { const ns = M.notes.filter(n => n.video === v.key), s = new Set(); ns.forEach(n => M.eff(n).forEach(x => s.add(x))); return { key: v.key, set: s, notes: ns }; });
    // one pass over the units: each adds itself to every pair of codes it contains (fast with many codes and notes)
    const idx = new Map(codes.map((c, i) => [c.id, i])), freq = codes.map(() => 0);
    const both = codes.map((a, i) => codes.map((b, j) => (i === j || M.related(a.id, b.id)) ? null : []));
    units.forEach(u => {
      const here = []; u.set.forEach(id => { const i = idx.get(id); if (i !== undefined) here.push(i); });
      here.forEach(i => { freq[i]++; });
      for (let x = 0; x < here.length; x++) for (let y = 0; y < here.length; y++) { const cell = both[here[x]][here[y]]; if (x !== y && cell) cell.push(u); }
    });
    const value = (i, j) => { const u = both[i][j]; if (!u) return null; const k = u.length;
      return A.o.norm === "jaccard" ? (freq[i] + freq[j] - k ? k / (freq[i] + freq[j] - k) : 0) : k; };
    return { codes, units, freq, both, value };
  }
  const unitWord = () => A.o.unit === "note" ? "note" : "video";
  function coocDrill(m, i, j) {
    const a = m.codes[i], b = m.codes[j], us = m.both[i][j];
    const notes = A.o.unit === "note" ? us.map(u => u.notes[0]) : us.flatMap(u => u.notes.filter(n => M.eff(n).has(a.id) || M.eff(n).has(b.id)));
    segments(`${a.name} + ${b.name}`, `together in ${us.length} ${unitWord()}${us.length === 1 ? "" : "s"}`, notes);
  }
  function coocCtrls(extra = "") {
    $a("#anCtrl").innerHTML = seg2("unit", [["note", "Same note"], ["video", "Same video"]], "Together in the") +
      seg2("norm", [["count", "Count"], ["jaccard", "Jaccard"]], "Value") + extra;
    bindCtrl();
  }
  function viewCooc() {
    setHead("Code co-occurrence", `How often two codes are applied together, in the same note (the same moment) or anywhere in the same video. <b>Jaccard</b> divides by how often either code appears, so common codes don't dominate. ${M.roll ? "A code and its own sub-codes always overlap, so those cells are hatched." : "Sub-codes don't count toward their parents (Settings), so a parent and its sub-codes are compared like any other pair."} Click a cell to read the segments.`);
    coocCtrls();
    if (!M.coded.length) return noCoded();
    const m = coocModel(), n = m.codes.length;
    let max = 0; for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) { const x = m.value(i, j); if (x > max) max = x; }
    const fmtV = x => A.o.norm === "jaccard" ? num(x, 2).replace(/^0\./, ".") : String(x);
    $a("#anChart").innerHTML = (n > 40 ? `<p class="an-empty" style="padding:6px;text-align:left">${n} codes: choose fewer code levels for a readable matrix.</p>` : "") +
      `<table class="an-mx sq"><thead><tr><th></th>${m.codes.map(c => `<th class="rot"><div>${esc(c.name)}</div></th>`).join("")}</tr></thead><tbody>` +
      m.codes.map((a, i) => `<tr><th>${codeLabel(a, ` <small class="mut" style="color:var(--muted)">${m.freq[i]}</small>`)}</th>${m.codes.map((b, j) => { const x = m.value(i, j);
        if (x == null) return `<td class="na" title="${i === j ? "Same code" : "A code and its sub-code always appear together"}"></td>`;
        const [bg, fg] = seq(max ? x / max : 0); return `<td class="${x ? "" : "zero"}" data-r="${i}" data-c="${j}" data-tip="1" style="${x ? `background:${bg};color:${fg}` : ""}">${x ? fmtV(x) : "·"}</td>`; }).join("")}</tr>`).join("") + `</tbody></table>`;
    const tb = $a(".an-mx");
    tb.onclick = e => { const td = e.target.closest("td[data-r]"); if (td && m.both[+td.dataset.r][+td.dataset.c].length) coocDrill(m, +td.dataset.r, +td.dataset.c); };
    bindTips(tb, td => { const i = +td.dataset.r, j = +td.dataset.c, k = m.both[i][j].length;
      return `<b>${esc(m.codes[i].name)}</b> + <b>${esc(m.codes[j].name)}</b><br>together in ${k} ${unitWord()}${k === 1 ? "" : "s"}<br><span class="m">${esc(m.codes[i].name)}: ${m.freq[i]} &middot; ${esc(m.codes[j].name)}: ${m.freq[j]} &middot; Jaccard ${num(m.freq[i] + m.freq[j] - k ? k / (m.freq[i] + m.freq[j] - k) : 0, 2)}</span>`; });
    // strongest pairs, as a readable summary under the matrix
    const pairs = []; for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) { const x = m.value(i, j); if (x) pairs.push([i, j, x]); }
    pairs.sort((p, q) => q[2] - p[2]);
    $a("#anChart").insertAdjacentHTML("beforeend", pairs.length ? `<h3 style="font-size:14px;margin:18px 0 6px">Strongest pairs</h3><div class="an-pairs">${pairs.slice(0, 12).map(([i, j, x], k) =>
      `<button type="button" data-k="${k}">${codeLabel({ ...m.codes[i], depth: 0 })} <span style="color:var(--muted)">+</span> ${codeLabel({ ...m.codes[j], depth: 0 })}<span class="v">${fmtV(x)}</span></button>`).join("")}</div>` : "");
    const pl = $a(".an-pairs"); if (pl) pl.onclick = e => { const b = e.target.closest("[data-k]"); if (b) { const [i, j] = pairs[+b.dataset.k]; coocDrill(m, i, j); } };
    foot(`<span class="an-legend">0 <span class="ramp" style="background:${rampCss()}"></span> ${fmtV(max)}</span> Unit: each ${unitWord()} (${m.units.length}). Numbers by row labels are how many ${unitWord()}s have that code.`,
      { name: `cooccurrence_${A.o.unit}_${A.o.norm}.csv`, head: ["code", ...m.codes.map(c => c.path)], rows: m.codes.map((a, i) => [a.path, ...m.codes.map((b, j) => { const x = m.value(i, j); return x == null ? "" : A.o.norm === "jaccard" ? x.toFixed(3) : x; })]) });
  }

  /* ---------------- 4. code network ---------------- */
  function viewNetwork() {
    setHead("Code network", `Codes as nodes, linked when they are applied together. Bigger node = code used more; thicker line = stronger link. Codes that cluster tend to be used together, a starting point for themes. Hover a code to isolate its links; click a node or a line for the segments.`);
    coocCtrls(seg2("netParents", [["hide", "Hide"], ["show", "Show"]], "Parent codes") + `<label>Hide links weaker than<span style="display:flex;gap:8px;align-items:center"><input type="range" id="anMin" min="1" max="10" step="1" value="${A.o.minEdge}"><b id="anMinV" style="color:var(--ink)">${A.o.minEdge}</b></span></label>`);
    $a("#anMin").oninput = e => { $a("#anMinV").textContent = e.target.value; };
    $a("#anMin").onchange = e => { A.o.minEdge = +e.target.value; persist(); render(); };
    if (!M.coded.length) return noCoded();
    const m = coocModel();
    // parent codes include all their sub-codes, so they link to nearly everything; leave them out unless asked
    const isParent = new Set(m.codes.filter(c => m.codes.some(k => k.parent === c.id)).map(c => c.id));
    const cand = m.codes.map((c, i) => ({ c, i, f: m.freq[i] })).filter(x => x.f > 0 && (A.o.netParents === "show" || !isParent.has(x.c.id)));
    const raw = [];
    for (let a = 0; a < cand.length; a++) for (let b = a + 1; b < cand.length; b++) {
      const i = cand[a].i, j = cand[b].i, us = m.both[i][j]; if (!us || !us.length) continue;
      if (us.length >= A.o.minEdge) raw.push({ i, j, k: us.length, w: A.o.norm === "jaccard" ? m.value(i, j) : us.length });
    }
    const linked = new Set(raw.flatMap(e => [e.i, e.j]));
    const nodes = cand.filter(x => linked.has(x.i)), unlinked = cand.filter(x => !linked.has(x.i));
    const pos = new Map(nodes.map((x, k) => [x.i, k]));
    const edges = raw.map(e => ({ ...e, a: pos.get(e.i), b: pos.get(e.j) }));
    if (!nodes.length) { $a("#anChart").innerHTML = `<p class="an-empty">No links at this threshold. Lower "Hide links weaker than", or include parent codes.</p>`; return; }
    const W = Math.max(520, $a("#anChart").clientWidth - 4), H = Math.max(440, Math.min(680, nodes.length * 18 + 240));
    // force layout (deterministic): repulsion + springs + gravity, then fit to the box
    const P = nodes.map((x, k) => { const ang = 2 * Math.PI * k / nodes.length; return { x: Math.cos(ang) * 200 + hash(x.c.id) * 10, y: Math.sin(ang) * 200 + hash(x.c.id + "y") * 10, vx: 0, vy: 0 }; });
    const maxW = Math.max(...edges.map(e => e.w), 1e-9), maxF = Math.max(...nodes.map(x => x.f));
    for (let it = 0; it < 500; it++) {
      const cool = 1 - it / 500;
      for (let a = 0; a < P.length; a++) for (let b = a + 1; b < P.length; b++) {
        let dx = P[a].x - P[b].x, dy = P[a].y - P[b].y, d2 = dx * dx + dy * dy + 0.01, f = 16000 / d2;
        const d = Math.sqrt(d2); dx /= d; dy /= d; P[a].vx += dx * f; P[a].vy += dy * f; P[b].vx -= dx * f; P[b].vy -= dy * f;
      }
      edges.forEach(e => { const p = P[e.a], q = P[e.b]; let dx = q.x - p.x, dy = q.y - p.y; const d = Math.sqrt(dx * dx + dy * dy) + 0.01;
        const s = 0.02 + 0.06 * (e.w / maxW), f = (d - 120) * s; dx /= d; dy /= d; p.vx += dx * f; p.vy += dy * f; q.vx -= dx * f; q.vy -= dy * f; });
      P.forEach(p => { p.vx -= p.x * 0.012; p.vy -= p.y * 0.012; p.x += Math.max(-30, Math.min(30, p.vx)) * cool; p.y += Math.max(-30, Math.min(30, p.vy)) * cool; p.vx *= 0.5; p.vy *= 0.5; });
    }
    const xs = P.map(p => p.x), ys = P.map(p => p.y), padL = 40, padR = 170, padY = 36;      // room on the right for labels
    const sx = (W - padL - padR) / Math.max(1, Math.max(...xs) - Math.min(...xs)), sy = (H - 2 * padY) / Math.max(1, Math.max(...ys) - Math.min(...ys));
    const X = x => padL + (x - Math.min(...xs)) * sx, Y = y => padY + (y - Math.min(...ys)) * sy;
    const R = x => 6 + 16 * Math.sqrt(x.f / maxF);
    $a("#anChart").innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Network of codes linked by co-occurrence">
      <g>${edges.map((e, k) => `<line class="edge" data-e="${k}" data-tip="e${k}" x1="${X(P[e.a].x)}" y1="${Y(P[e.a].y)}" x2="${X(P[e.b].x)}" y2="${Y(P[e.b].y)}" stroke-width="${1 + 7 * e.w / maxW}"/>`).join("")}</g>
      ${nodes.map((x, k) => `<g class="nd" data-n="${k}"><circle class="node" data-n="${k}" data-tip="n${k}" cx="${X(P[k].x)}" cy="${Y(P[k].y)}" r="${R(x)}" fill="${colorOf(x.c)}"/>
        <text class="lbl d${x.c.depth}" x="${X(P[k].x) + R(x) + 4}" y="${Y(P[k].y) + 4}">${esc(x.c.name)}</text></g>`).join("")}</svg>`;
    const svg = $a("#anChart svg");
    const nbr = k => new Set(edges.filter(e => e.a === k || e.b === k).flatMap(e => [e.a, e.b]));
    svg.addEventListener("mouseover", e => { const t = e.target.closest("[data-n]"); if (!t) return; const k = +t.dataset.n, s = nbr(k); s.add(k);
      svg.querySelectorAll("g.nd").forEach(g => g.classList.toggle("fade", !s.has(+g.dataset.n)));
      svg.querySelectorAll(".edge").forEach(l => { const ed = edges[+l.dataset.e], on = ed.a === k || ed.b === k; l.classList.toggle("fade", !on); l.classList.toggle("hi", on); }); });
    svg.addEventListener("mouseout", e => { if (e.target.closest("[data-n]")) { svg.querySelectorAll(".fade,.hi").forEach(x => x.classList.remove("fade", "hi")); } });
    svg.addEventListener("click", e => { const t = e.target;
      if (t.dataset.e != null) { const ed = edges[+t.dataset.e]; coocDrill(m, ed.i, ed.j); }
      else if (t.dataset.n != null) { const x = nodes[+t.dataset.n]; segments(x.c.path, esc(coderLabel(M.coder)), notesWith(x.c.id)); } });
    bindTips(svg, el => { const id = el.dataset.tip;
      if (id[0] === "e") { const ed = edges[+id.slice(1)]; return `<b>${esc(m.codes[ed.i].name)}</b> + <b>${esc(m.codes[ed.j].name)}</b><br>together in ${ed.k} ${unitWord()}${ed.k === 1 ? "" : "s"}${A.o.norm === "jaccard" ? ` &middot; Jaccard ${num(ed.w, 2)}` : ""}`; }
      const x = nodes[+id.slice(1)], deg = edges.filter(e => e.a === +id.slice(1) || e.b === +id.slice(1)).length;
      return `<b>${esc(x.c.path)}</b><br>in ${x.f} ${unitWord()}s &middot; linked to ${deg} code${deg === 1 ? "" : "s"}`; });
    if (unlinked.length) $a("#anChart").insertAdjacentHTML("beforeend", `<p style="font-size:12.5px;color:var(--muted);margin:4px 0 0">Not linked at this threshold: ${unlinked.map(x => `<span style="color:var(--ink)">${esc(x.c.name)}</span> (${x.f})`).join(", ")}</p>`);
    foot(`${nodes.length} linked codes, ${edges.length} links (shown when codes share at least ${A.o.minEdge} ${unitWord()}${A.o.minEdge === 1 ? "" : "s"}).${A.o.netParents === "hide" ? " Parent codes are hidden." : ""} Node color is the code's color.`,
      { name: `code_network_edges_${A.o.unit}.csv`, head: ["code_a", "code_b", "together", "jaccard"], rows: edges.map(e => [m.codes[e.i].path, m.codes[e.j].path, e.k, num(m.freq[e.i] + m.freq[e.j] - e.k ? e.k / (m.freq[e.i] + m.freq[e.j] - e.k) : 0, 3)]) });
  }

  /* ---------------- 5. codeline ---------------- */
  function viewCodeline() {
    const codedAll = A.data.videos.filter(v => A.data.notes.some(n => n.video === v.key));
    if (A.o.lineMode === "one" && !codedAll.some(v => v.key === A.o.lineVideo)) A.o.lineVideo = (codedAll[0] || {}).key || "";
    const one = A.o.lineMode === "one";
    setHead("Codeline", one
      ? `Every coded moment in one video, by code and coder: see where the rhetoric shifts, and where two coders saw the same moment differently. Click a dot to read it.`
      : `Where in the video each code tends to appear (0% = start, 100% = end), across all coded videos: for example, whether calls to action come at the end. Each dot is a note; the black tick is the median. Click a dot to read it.`);
    $a("#anCtrl").innerHTML = seg2("lineMode", [["all", "All videos"], ["one", "One video"]], "Show") +
      (one ? `<label>Video<select data-o="lineVideo">${codedAll.map(v => `<option value="${esc(v.key)}" ${v.key === A.o.lineVideo ? "selected" : ""}>${esc((v.title || v.key).slice(0, 70))} (@${esc(v.creator)})</option>`).join("")}</select></label>` : "");
    bindCtrl();
    const W = Math.max(520, $a("#anChart").clientWidth - 4), left = 230, right = 24, top = 26, rowH = 26;
    if (one) {
      const v = M.vByKey[A.o.lineVideo]; if (!v) return noCoded();
      const ns = A.data.notes.filter(n => n.video === v.key);
      const dur = v.duration || Math.max(10, ...ns.map(n => n.t)) * 1.05;
      const rows = M.visible.filter(c => ns.some(n => M.eff(n).has(c.id)));
      const coders = [...new Set(ns.map(n => n.coder))].sort((a, b) => M.coders.indexOf(a) - M.coders.indexOf(b));
      const H = top + rows.length * rowH + 30, x = t => left + (W - left - right) * Math.min(1, t / dur);
      const ticks = []; const step = dur > 90 ? 30 : dur > 40 ? 10 : 5; for (let t = 0; t <= dur; t += step) ticks.push(t);
      const pts = [];
      rows.forEach((c, r) => ns.filter(n => M.eff(n).has(c.id)).forEach(n => { const ci = coders.indexOf(n.coder); pts.push({ n, c, cx: x(n.t), cy: top + r * rowH + rowH / 2 + (coders.length > 1 ? (ci - (coders.length - 1) / 2) * 7 : 0), color: coderColor(M.coders.indexOf(n.coder)) }); }));
      $a("#anChart").innerHTML = !rows.length ? `<p class="an-empty">No codes at these levels in this video.</p>` :
        `<div class="an-legend" style="margin-bottom:6px">${coders.map(cd => `<span><span class="sw" style="background:${coderColor(M.coders.indexOf(cd))};border-radius:50%"></span> ${esc(cd)} (${ns.filter(n => n.coder === cd).length} notes)</span>`).join(" &nbsp; ")}</div>
        <svg width="${W}" height="${H}" role="img" aria-label="Codeline for one video">
        <g class="ax">${ticks.map(t => `<line class="gl" x1="${x(t)}" x2="${x(t)}" y1="${top - 6}" y2="${H - 24}"/><text x="${x(t)}" y="${H - 8}" text-anchor="middle">${fmtT(t)}</text>`).join("")}</g>
        ${rows.map((c, r) => `<line class="gl" x1="${left}" x2="${W - right}" y1="${top + r * rowH + rowH}" y2="${top + r * rowH + rowH}"/><foreignObject x="0" y="${top + r * rowH}" width="${left - 10}" height="${rowH}">${codeLabel(c)}</foreignObject>`).join("")}
        ${pts.map((p, k) => `<circle class="pt" data-p="${k}" data-tip="${k}" cx="${p.cx}" cy="${p.cy}" r="5" fill="${p.color}"/>`).join("")}</svg>`;
      wirePts(pts, p => `<b>${esc(p.c.path)}</b> at ${fmtT(p.n.t)} &middot; ${esc(p.n.coder)}<br>${esc((p.n.text || "").slice(0, 160))}`);
      foot(`${esc(v.title || v.key)} &middot; ${fmtT(dur)} long &middot; all coders shown.`, { name: "codeline_video.csv", head: ["code", "coder", "time_sec", "note"], rows: pts.map(p => [p.c.path, p.n.coder, p.n.t, p.n.text]) });
      return;
    }
    if (!M.coded.length) return noCoded();
    const withDur = M.notes.filter(n => (M.vByKey[n.video] || {}).duration);
    const rows = M.visible.map(c => ({ c, ns: withDur.filter(n => M.eff(n).has(c.id)) })).filter(r => r.ns.length);
    const H = top + rows.length * rowH + 30, x = p => left + (W - left - right) * Math.min(1, p);
    const pts = [];
    rows.forEach((r, i) => r.ns.forEach(n => { const p = n.t / M.vByKey[n.video].duration; pts.push({ n, c: r.c, cx: x(p), cy: top + i * rowH + 5 + hash(n.id) * (rowH - 10), color: colorOf(r.c), p }); }));
    const median = a => { const s = a.slice().sort((p, q) => p - q), h = s.length >> 1; return s.length % 2 ? s[h] : (s[h - 1] + s[h]) / 2; };
    $a("#anChart").innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Where codes appear within videos">
      <g class="ax">${[0, .25, .5, .75, 1].map(t => `<line class="gl" x1="${x(t)}" x2="${x(t)}" y1="${top - 6}" y2="${H - 24}"/><text x="${x(t)}" y="${H - 8}" text-anchor="middle">${t === 0 ? "start" : t === 1 ? "end" : Math.round(t * 100) + "%"}</text>`).join("")}</g>
      ${rows.map((r, i) => `<line class="gl" x1="${left}" x2="${W - right}" y1="${top + i * rowH + rowH}" y2="${top + i * rowH + rowH}"/><foreignObject x="0" y="${top + i * rowH}" width="${left - 10}" height="${rowH}">${codeLabel(r.c, ` <small style="color:var(--muted)">${r.ns.length}</small>`)}</foreignObject>`).join("")}
      ${pts.map((p, k) => `<circle class="pt" data-p="${k}" data-tip="${k}" cx="${p.cx}" cy="${p.cy}" r="4" fill="${p.color}" fill-opacity=".8"/>`).join("")}
      ${rows.map((r, i) => { const md = median(r.ns.map(n => n.t / M.vByKey[n.video].duration)); return `<line class="med" x1="${x(md)}" x2="${x(md)}" y1="${top + i * rowH + 3}" y2="${top + i * rowH + rowH - 3}"><title>median ${pct(md)}</title></line>`; }).join("")}</svg>`;
    wirePts(pts, p => `<b>${esc(p.c.path)}</b> at ${pct(p.p)} of the video<br>${esc((M.vByKey[p.n.video].title || "").slice(0, 70))} &middot; ${fmtT(p.n.t)}<br><span class="m">${esc((p.n.text || "").slice(0, 140))}</span>`);
    const missing = M.notes.length - withDur.length;
    foot(`Position = note time ÷ video length.${missing ? ` ${missing} notes from videos with unknown length are left out.` : ""} ${rollNote()}`,
      { name: "codeline_positions.csv", head: ["code", "video", "time_sec", "position_0_to_1", "coder"], rows: pts.map(p => [p.c.path, p.n.video, p.n.t, p.p.toFixed(3), p.n.coder]) });
  }
  function wirePts(pts, html) {
    const svg = $a("#anChart svg"); if (!svg) return;
    svg.addEventListener("click", e => { const t = e.target.closest("[data-p]"); if (t) { const p = pts[+t.dataset.p]; segments(p.c.path, `one note at ${fmtT(p.n.t)}`, [p.n]); } });
    bindTips(svg, el => html(pts[+el.dataset.tip]));
  }

  /* ---------------- 6. intercoder reliability ---------------- */
  function kappaLabel(k) {                // Landis & Koch (1977)
    if (k == null || isNaN(k)) return "no variation";
    return k < 0 ? "poor" : k <= .2 ? "slight" : k <= .4 ? "fair" : k <= .6 ? "moderate" : k <= .8 ? "substantial" : "almost perfect";
  }
  function viewIrr() {
    const d = A.data, coders = M.coders;
    setHead("Video-level agreement", `Do two coders apply the codebook the same way? For each code: did both coders use it somewhere in a video, or both not? This is <b>video-level</b> agreement, not agreement on <i>which moments</i> were coded. Reported as percent agreement and <b>Cohen's kappa</b> (corrects for chance agreement), with an approximate 95% interval. Treat it as an exploratory check, not a quality verdict. Click a code to compare the two coders' segments.`);
    if (coders.length < 2) { $a("#anChart").innerHTML = `<p class="an-empty">Only one coder so far. Have a second person code some of the same videos (each with their own name under "Coding as"), then come back.</p>`; return; }
    if (!coders.includes(A.o.irrA)) A.o.irrA = coders[0];
    if (!coders.includes(A.o.irrB) || A.o.irrB === A.o.irrA) A.o.irrB = coders.find(c => c !== A.o.irrA);
    const cA = A.o.irrA, cB = A.o.irrB;
    $a("#anCtrl").innerHTML = `<label>Coder 1<select data-o="irrA">${coders.map(c => `<option ${c === cA ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
      <label>Coder 2<select data-o="irrB">${coders.filter(c => c !== cA).map(c => `<option ${c === cB ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>`;
    bindCtrl();
    const all = d.notes.filter(n => M.vids.some(v => v.key === n.video));
    const shared = M.vids.filter(v => all.some(n => n.video === v.key && n.coder === cA) && all.some(n => n.video === v.key && n.coder === cB));
    if (!shared.length) { $a("#anChart").innerHTML = `<p class="an-empty">${esc(cA)} and ${esc(cB)} haven't coded any of the same videos (with these filters).</p>`; return; }
    const sk = new Set(shared.map(v => v.key)), nA = all.filter(n => sk.has(n.video) && n.coder === cA), nB = all.filter(n => sk.has(n.video) && n.coder === cB);
    const has = (ns, id) => new Set(ns.filter(n => M.eff(n).has(id)).map(n => n.video));
    const rows = M.visible.map(c => { const sa = has(nA, c.id), sb = has(nB, c.id); let a = 0, b = 0, cc = 0, dd = 0;
      shared.forEach(v => { const x = sa.has(v.key), y = sb.has(v.key); if (x && y) a++; else if (x) b++; else if (y) cc++; else dd++; });
      const n = shared.length, po = (a + dd) / n, pe = ((a + b) * (a + cc) + (cc + dd) * (b + dd)) / (n * n), k = pe === 1 ? null : (po - pe) / (1 - pe);
      // approximate standard error (Cohen 1960): with few videos the interval is wide, which is the point of showing it
      const se = k == null ? null : Math.sqrt(po * (1 - po) / (n * (1 - pe) * (1 - pe)));
      return { c, a, b, cc, dd, po, k, used: (a + b + cc) / n, lo: k == null ? null : Math.max(-1, k - 1.96 * se), hi: k == null ? null : Math.min(1, k + 1.96 * se) }; });
    const defined = rows.filter(r => r.k != null), good = defined.filter(r => r.k >= .6).length, flat = rows.length - defined.length;
    // video properties: exact agreement (and mean difference for numbers)
    const propsOf = (v, coder) => v.props_by === coder ? v.props : (v.other_props || {})[coder] || null;
    const prow = d.properties.map(p => { let n = 0, same = 0, diff = 0;
      shared.forEach(v => { const pa = propsOf(v, cA), pb = propsOf(v, cB); if (!pa || !pb) return; const x = pa[p.id], y = pb[p.id];
        if (x == null && y == null) return; n++; if (p.type === "bool" ? !!x === !!y : x === y) same++; if (p.type === "number" && x != null && y != null) diff += Math.abs(x - y); });
      return { p, n, same, diff: p.type === "number" && n ? diff / n : null }; }).filter(r => r.n);
    const kx = k => 8 + 186 * (Math.max(-0.2, Math.min(1, k)) + 0.2) / 1.2;           // kappa scale -0.2..1, leaving room for the label
    const zero = kx(0);
    const fewWarn = shared.length < 20 ? `<div class="an-warn">Only <b>${shared.length}</b> video${shared.length === 1 ? "" : "s"} were coded by both. With so few, kappa can swing a lot from one video to the next (see the wide intervals), and codes that are very common or very rare get extreme values. Double-code more videos (20+ is a common minimum) before reporting these numbers.</div>` : "";
    $a("#anChart").innerHTML = fewWarn + `<div class="an-tiles">
        <div class="an-tile"><b>${shared.length}</b><span>videos coded by both</span></div>
        <div class="an-tile"><b>${good} of ${defined.length}</b><span>codes with kappa .60 or higher</span></div>
        <div class="an-tile"><b>${flat}</b><span>codes with no variation (kappa can't be computed)</span></div>
        <div class="an-tile"><b>${num(nA.length / shared.length, 1)} / ${num(nB.length / shared.length, 1)}</b><span>notes per video: ${esc(cA)} / ${esc(cB)}</span></div></div>
      <table class="an-irr" style="margin-top:14px"><thead><tr><th>Code</th><th title="Videos where both coders used it">Both</th><th>Only ${esc(cA)}</th><th>Only ${esc(cB)}</th><th title="Videos where neither used it">Neither</th><th title="Share of shared videos where at least one coder used the code">Used in</th><th>Agreement</th><th style="text-align:left">Cohen's kappa <span style="font-weight:400">(line = 95% interval)</span></th><th style="text-align:left" title="Landis &amp; Koch (1977) labels: a rough convention, not a standard">Rough band</th></tr></thead><tbody>
      ${rows.map((r, i) => `<tr class="row" data-i="${i}"><td>${codeLabel(r.c)}</td><td>${r.a}</td><td>${r.b}</td><td>${r.cc}</td><td>${r.dd}</td><td>${pct(r.used)}</td><td>${pct(r.po)}</td>
        <td class="kbar"><svg width="230" height="18"><line class="gl" x1="${kx(.6)}" x2="${kx(.6)}" y1="0" y2="18" stroke-dasharray="2 2"/><line class="gl" x1="${kx(.8)}" x2="${kx(.8)}" y1="0" y2="18" stroke-dasharray="2 2"/><line x1="${zero}" x2="${zero}" y1="0" y2="18" stroke="var(--muted)"/>
          ${r.k == null ? "" : `<rect x="${Math.min(zero, kx(r.k))}" y="4" width="${Math.max(2, Math.abs(kx(r.k) - zero))}" height="10" rx="2" fill="var(--s1)"/><line x1="${kx(r.lo)}" x2="${kx(r.hi)}" y1="9" y2="9" stroke="var(--ink)" stroke-width="1.5"/><line x1="${kx(r.lo)}" x2="${kx(r.lo)}" y1="5" y2="13" stroke="var(--ink)" stroke-width="1.5"/><line x1="${kx(r.hi)}" x2="${kx(r.hi)}" y1="5" y2="13" stroke="var(--ink)" stroke-width="1.5"/>`}<title>${r.k == null ? "no variation" : `kappa ${num(r.k, 2)}, approx. 95% interval ${num(r.lo, 2)} to ${num(r.hi, 2)}`}</title><text x="${r.k == null ? zero + 6 : Math.max(kx(r.k), zero) + 5}" y="13" class="mut" style="font-size:11px">${r.k == null ? "–" : num(r.k, 2)}</text></svg></td>
        <td class="kl">${kappaLabel(r.k)}</td></tr>`).join("")}</tbody></table>
      <p style="color:var(--muted);font-size:12px;margin:6px 0 0">Dashed lines mark .60 and .80. "No variation": both coders used the code in every shared video, or in none, so kappa can't be computed. Bands are Landis &amp; Koch's (1977) rough labels, not a standard. Intervals are approximate.</p>
      ${prow.length ? `<h3 style="font-size:14px;margin:18px 0 6px">Video properties</h3><table class="an-irr"><thead><tr><th>Property</th><th>Videos compared</th><th>Exact agreement</th><th>Mean difference</th></tr></thead><tbody>
        ${prow.map(r => `<tr><td>${esc(r.p.name)}</td><td>${r.n}</td><td>${r.same} of ${r.n} (${pct(r.same / r.n)})</td><td>${r.diff == null ? "–" : num(r.diff, 2) + " points"}</td></tr>`).join("")}</tbody></table>` : ""}`;
    $a(".an-irr").onclick = e => { const tr = e.target.closest("tr.row"); if (!tr) return; const r = rows[+tr.dataset.i];
      segments(r.c.path, `${esc(cA)} vs ${esc(cB)} in ${shared.length} shared videos`, [...nA, ...nB].filter(n => M.eff(n).has(r.c.id))); };
    foot(`Video-level: did each coder use the code anywhere in the video? Notes are moments, not time spans, so agreement on <i>which moments</i> isn't measured. Nested codes are related, so don't average their kappas into one score. ${rollNote()}`,
      { name: `video_level_agreement_${cA}_vs_${cB}.csv`.replace(/\s+/g, "_"), head: ["code", "both", "only_" + cA, "only_" + cB, "neither", "shared_videos", "used_in_share", "percent_agreement", "cohens_kappa", "kappa_95ci_low", "kappa_95ci_high", "landis_koch_band"],
        rows: rows.map(r => [r.c.path, r.a, r.b, r.cc, r.dd, shared.length, r.used.toFixed(3), r.po.toFixed(3), r.k == null ? "" : r.k.toFixed(3), r.lo == null ? "" : r.lo.toFixed(3), r.hi == null ? "" : r.hi.toFixed(3), kappaLabel(r.k)]) });
  }


  /* ================= text analysis ================= */
  const STOP = new Set(("a about above after again against all almost also am an and any are aren't as at be because been before being below between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each either else even ever every few for from further get gets getting go goes going gonna got gotta had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll i'm i've if in into is isn't it it'd it'll it's its itself just know let let's like lot many may me might more most much must mustn't my myself need no nor not now of off oh ok okay on once one only or other ought our ours ourselves out over own really right said same say says see shan't she she'd she'll she's should shouldn't so some something still such sure than that that's the their theirs then there there's these thing things think this those though through to too uh um under until up upon use very wanna want was wasn't way well went were weren't what what's when when's where where's whether which while who who's whom whose why why's will with won't would wouldn't yeah yes yet you you'd you'll you're you've your yours yourself yourselves don didn doesn isn wasn aren weren couldn wouldn shouldn ve ll re im dont thats youre theyre").split(" "));
  const PRON = new Set("we they us them our their ours theirs ourselves themselves we're they're we've they've we'll they'll".split(" "));
  const SRC = [["transcripts", "Transcripts"], ["comments", "Comments"], ["notes", "Your notes"]];
  const tokenize = t => (String(t).toLowerCase().replace(/[‘’]/g, "'").match(/[a-z0-9][a-z0-9']*/g) || []).map(w => w.replace(/'s$/, "").replace(/^'+|'+$/g, ""));
  const isStop = w => (STOP.has(w) || (A.o.pron === "drop" && PRON.has(w)) || w.length < 2 || /^\d+$/.test(w));
  function termsOf(text) {
    const t = tokenize(text), out = [];
    for (let i = 0; i < t.length; i++) {
      if (!isStop(t[i]) && t[i].length > 2) out.push(t[i]);
      if (A.o.phrases === "on" && i + 1 < t.length && !isStop(t[i]) && !isStop(t[i + 1])) out.push(t[i] + " " + t[i + 1]);
    }
    return out;
  }
  const noteText = n => [n.text, ...A.data.fields.filter(f => f.type === "text").map(f => n.fields[f.id])].filter(Boolean).join(" ");
  function docOf(key, src) {                // all text of one video in a source
    const tv = A.text[key] || { cues: [], comments: [] };
    if (src === "transcripts") return tv.cues.map(c => c[1]).join(" ");
    if (src === "comments") return tv.comments.map(c => c[0]).join(" ");
    return M.notes.filter(n => n.video === key).map(noteText).join(" ");
  }
  function countTerms(keys, src) { const c = new Map(); let n = 0; keys.forEach(k => termsOf(docOf(k, src)).forEach(w => { c.set(w, (c.get(w) || 0) + 1); n++; })); return { c, n }; }
  // Weighted log-odds with an informative Dirichlet prior (Monroe, Colaresi & Quinn 2008). The z-score ranks words;
  // it isn't corrected for testing many words at once, so the UI presents results as leads, not significance tests.
  function logOdds(A1, B1) {
    const prior = new Map(); A1.c.forEach((v, w) => prior.set(w, v)); B1.c.forEach((v, w) => prior.set(w, (prior.get(w) || 0) + v));
    const a0 = A1.n + B1.n, out = [];
    prior.forEach((a, w) => { if (a < 3) return; const ya = A1.c.get(w) || 0, yb = B1.c.get(w) || 0;
      const d = Math.log((ya + a) / (A1.n + a0 - ya - a)) - Math.log((yb + a) / (B1.n + a0 - yb - a));
      out.push({ w, ya, yb, z: d / Math.sqrt(1 / (ya + a) + 1 / (yb + a)) }); });
    return out;
  }
  function tfidf(keysA, keysB, src) {       // each video is a document; a group's score = mean tf-idf over its videos
    const all = [...keysA, ...keysB], docs = new Map(), df = new Map();
    all.forEach(k => { const t = termsOf(docOf(k, src)), c = new Map(); t.forEach(w => c.set(w, (c.get(w) || 0) + 1)); docs.set(k, { c, n: t.length }); c.forEach((_, w) => df.set(w, (df.get(w) || 0) + 1)); });
    const N = all.length, score = keys => { const s = new Map(); keys.forEach(k => { const d = docs.get(k); if (!d.n) return; d.c.forEach((v, w) => s.set(w, (s.get(w) || 0) + v / d.n * Math.log(N / df.get(w)))); }); s.forEach((v, w) => s.set(w, v / Math.max(1, keys.length))); return s; };
    const sa = score(keysA), sb = score(keysB), cnt = keys => { const c = new Map(); keys.forEach(k => docs.get(k).c.forEach((v, w) => c.set(w, (c.get(w) || 0) + v))); return c; };
    const ca = cnt(keysA), cb = cnt(keysB);
    return { a: [...sa].filter(([w]) => (ca.get(w) || 0) >= 2).map(([w, v]) => ({ w, s: v, ya: ca.get(w) || 0, yb: cb.get(w) || 0 })),
             b: [...sb].filter(([w]) => (cb.get(w) || 0) >= 2).map(([w, v]) => ({ w, s: v, ya: ca.get(w) || 0, yb: cb.get(w) || 0 })) };
  }
  const hasText = (k, src) => src === "notes" ? M.notes.some(n => n.video === k) : src === "transcripts" ? (A.text[k] || {}).cues && A.text[k].cues.length > 0 : (A.text[k] || {}).comments && A.text[k].comments.length > 0;
  function textOpts() {
    return seg2("phrases", [["on", "Words + 2-word phrases"], ["off", "Single words"]], "Terms") +
      seg2("pron", [["drop", "Ignore"], ["keep", "Keep"]], "We / they / us / them");
  }
  function wordList(title, rows, val, maxV, color, sigLine) {   // a ranked list of clickable terms with bars
    return `<div class="an-wcol"><h3>${title}</h3>${rows.length ? rows.map((r, i) => `<button type="button" class="an-wrow" data-w="${esc(r.w)}" data-tip="${esc(r.w)}">
      <span class="w">${esc(r.w)}</span><span class="track"><span class="bar" style="width:${Math.max(2, val(r) / maxV * 100)}%;background:${color}"></span>${sigLine ? `<span class="sig" style="left:${1.96 / maxV * 100}%"></span>` : ""}</span>
      <span class="n">${r.ya} &middot; ${r.yb}</span></button>`).join("") : `<p class="an-empty" style="padding:10px 0">Nothing distinctive.</p>`}</div>`;
  }
  function toKwic(term, scope) { A.o.kwic = term; A.o.kwicSrc = A.o.src === "notes" ? "notes" : A.o.src; A.kwicScope = scope || null; A.view = "kwic"; persist(); render(); }

  /* ---------------- 7. distinctive words ---------------- */
  function viewWords() {
    const gs = groupings().filter(g => g[0] !== "coder" || A.o.src === "notes");
    if (!gs.some(g => g[0] === A.o.wGroup)) A.o.wGroup = "platform";
    const [gkey, gname, gfn] = gs.find(g => g[0] === A.o.wGroup);
    const keys = M.coded.map(v => v.key).filter(k => hasText(k, A.o.src));
    const groupOf = k => gkey === "coder" ? null : gfn(M.vByKey[k]);
    const counts = {}; keys.forEach(k => { const g = groupOf(k); counts[g] = (counts[g] || 0) + 1; });
    const names = Object.keys(counts).filter(x => x !== "null").sort((a, b) => counts[b] - counts[a]);
    if (!names.includes(A.o.wA)) A.o.wA = names[0] || "";
    if (A.o.wB !== "*" && (!names.includes(A.o.wB) || A.o.wB === A.o.wA)) A.o.wB = "*";
    setHead("Distinctive words", `Which words and phrases set one group's ${A.o.src === "transcripts" ? "transcripts" : A.o.src === "comments" ? "comments" : "notes"} apart from another's? <b>Log-odds</b> (weighted, with an informative prior; Monroe, Colaresi &amp; Quinn 2008) is the standard for comparing two groups and doesn't over-reward rare words; the dashed line is z = 1.96, which would be p &lt; .05 for one word tested alone; with hundreds of words compared at once, some cross it by chance, and words within a video aren't independent, so treat these as leads to read, not evidence of a group difference. <b>TF-IDF</b> ranks words that are common in a group's videos but rare across the rest. Click a word to see it in context.`);
    $a("#anCtrl").innerHTML = seg2("src", SRC, "Text") +
      `<label>Compare by<select data-o="wGroup">${gs.map(g => `<option value="${g[0]}" ${g[0] === A.o.wGroup ? "selected" : ""}>${esc(g[1])}</option>`).join("")}</select></label>
       <label>Group<select data-o="wA">${names.map(x => `<option ${x === A.o.wA ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>
       <label>versus<select data-o="wB"><option value="*">Everything else</option>${names.filter(x => x !== A.o.wA).map(x => `<option ${x === A.o.wB ? "selected" : ""}>${esc(x)}</option>`).join("")}</select></label>` +
      seg2("wMethod", [["logodds", "Log-odds"], ["tfidf", "TF-IDF"]], "Method") + textOpts();
    bindCtrl();
    if (!keys.length) { $a("#anChart").innerHTML = `<p class="an-empty">No ${A.o.src} for the coded videos under these filters.</p>`; return; }
    const kA = keys.filter(k => groupOf(k) === A.o.wA), kB = keys.filter(k => A.o.wB === "*" ? groupOf(k) !== A.o.wA : groupOf(k) === A.o.wB);
    const labA = A.o.wA, labB = A.o.wB === "*" ? "everything else" : A.o.wB;
    if (!kA.length || !kB.length) { $a("#anChart").innerHTML = `<p class="an-empty">Both sides need at least one video with ${A.o.src}.</p>`; return; }
    let left, right, val, maxV, sig = false, csvRows;
    if (A.o.wMethod === "logodds") {
      const lo = logOdds(countTerms(kA, A.o.src), countTerms(kB, A.o.src));
      left = lo.filter(r => r.z > 0).sort((a, b) => b.z - a.z).slice(0, 20); right = lo.filter(r => r.z < 0).sort((a, b) => a.z - b.z).slice(0, 20).map(r => ({ ...r, z: -r.z }));
      val = r => r.z; maxV = Math.max(2.5, ...left.map(val), ...right.map(val)); sig = true;
      csvRows = lo.sort((a, b) => b.z - a.z).map(r => [r.w, r.ya, r.yb, r.z.toFixed(3)]);
    } else {
      const t = tfidf(kA, kB, A.o.src);
      left = t.a.sort((a, b) => b.s - a.s).slice(0, 20); right = t.b.sort((a, b) => b.s - a.s).slice(0, 20).map(r => ({ ...r }));
      val = r => r.s; maxV = Math.max(1e-9, ...left.map(val), ...right.map(val));
      csvRows = [...left.map(r => [r.w, r.ya, r.yb, r.s.toFixed(5), labA]), ...right.map(r => [r.w, r.ya, r.yb, r.s.toFixed(5), labB])];
    }
    const nA = kA.length, nB = kB.length;
    $a("#anChart").innerHTML = `<div class="an-words">${wordList(`More in <b>${esc(labA)}</b> <small>${nA} video${nA === 1 ? "" : "s"}</small>`, left, val, maxV, "var(--s1)", sig)}
      ${wordList(`More in <b>${esc(labB)}</b> <small>${nB} video${nB === 1 ? "" : "s"}</small>`, right, val, maxV, "var(--s2)", sig)}</div>`;
    const box = $a(".an-words"), all = [...left, ...right];
    box.onclick = e => { const b = e.target.closest("[data-w]"); if (!b) return; const inA = left.some(r => r.w === b.dataset.w);
      toKwic(b.dataset.w, { label: `${gname}: ${inA ? labA : labB}`, keys: new Set(inA ? kA : kB) }); };
    bindTips(box, el => { const r = all.find(x => x.w === el.dataset.tip); return `<b>${esc(r.w)}</b><br>${r.ya} times in ${esc(labA)} &middot; ${r.yb} in ${esc(labB)}<br><span class="m">${A.o.wMethod === "logodds" ? `log-odds z = ${num(r.z, 2)}` : `tf-idf ${r.s.toExponential(2)}`} &middot; click to read it in context</span>`; });
    foot(`Numbers are how often each term appears in ${esc(labA)} &middot; ${esc(labB)}. ${A.o.src === "transcripts" ? "Auto-captions are noisy; " : ""}Common words (the, and, gonna...) are ignored${A.o.pron === "drop" ? ", and so are we/they/us/them" : ""}. Only coded videos are included, so group properties are known. Terms seen only a few times are leads to read, not findings.`,
      { name: `distinctive_${A.o.src}_${A.o.wMethod}.csv`, head: A.o.wMethod === "logodds" ? ["term", "count_" + labA, "count_" + labB, "log_odds_z (positive = more in " + labA + ")"] : ["term", "count_" + labA, "count_" + labB, "tfidf", "group"], rows: csvRows });
  }

  /* ---------------- 8. keyword in context ---------------- */
  function kwicMatcher(q) {                 // words, a phrase, or a prefix with * (vot* matches vote, voters, voting)
    const parts = tokenize(q.replace(/\*/g, "STARMARK")).map(w => w.replace(/starmark/g, "*"));
    if (!parts.length) return null;
    const res = parts.map(p => p.endsWith("*") ? (w => w.startsWith(p.slice(0, -1))) : (w => w === p));
    return words => { const hits = []; for (let i = 0; i + res.length <= words.length; i++) if (res.every((f, j) => f(words[i + j].n))) hits.push(i); return { hits, len: res.length }; };
  }
  const wordsOf = text => (String(text).match(/\S+/g) || []).map(raw => ({ raw, n: tokenize(raw)[0] || "" }));
  function viewKwic() {
    setHead("Keyword in context", `Every use of a word or phrase, with the words around it: the classic way to see how a term is actually used before coding it. Use * for word endings (<code>vot*</code> finds vote, voters, voting) and type a phrase for exact wording. Click a transcript or note hit to jump to that moment.`);
    $a("#anCtrl").innerHTML = `<label>Search for<span style="display:flex;gap:6px"><input type="text" id="anQ" value="${esc(A.o.kwic)}" placeholder="e.g. rigged, vot*, voter id" style="width:220px"><button type="button" id="anGo">Search</button></span></label>` +
      seg2("kwicSrc", SRC, "In") + seg2("kwicWin", [[5, "5 words"], [8, "8"], [14, "14"]], "Context") +
      (A.kwicScope ? `<label>Only<span class="seg2"><button type="button" class="on" id="anScope" title="Clear">${esc(A.kwicScope.label)} &times;</button></span></label>` : "");
    bindCtrl();
    const go = () => { A.o.kwic = $a("#anQ").value.trim(); persist(); render(); };
    $a("#anGo").onclick = go; $a("#anQ").onkeydown = e => { if (e.key === "Enter") go(); };
    if (A.kwicScope) $a("#anScope").onclick = () => { A.kwicScope = null; render(); };
    setTimeout(() => { const q = $a("#anQ"); if (q && !A.o.kwic) q.focus(); }, 0);
    const match = kwicMatcher(A.o.kwic);
    if (!match) { $a("#anChart").innerHTML = `<p class="an-empty">Type a word or phrase to search ${A.o.kwicSrc === "notes" ? "your notes" : "the " + A.o.kwicSrc}.</p>`; return; }
    const src = A.o.kwicSrc, W = +A.o.kwicWin, hits = [];
    const keys = M.vids.map(v => v.key).filter(k => !A.kwicScope || A.kwicScope.keys.has(k));
    keys.forEach(k => {
      const v = M.vByKey[k], tv = A.text[k] || { cues: [], comments: [] };
      const add = (words, i, len, extra) => hits.push({ v, left: words.slice(Math.max(0, i - W), i).map(x => x.raw).join(" "), kw: words.slice(i, i + len).map(x => x.raw).join(" "),
        right: words.slice(i + len, i + len + W).map(x => x.raw).join(" "), ...extra });
      if (src === "transcripts") {
        const words = []; tv.cues.forEach(c => wordsOf(c[1]).forEach(w => words.push({ ...w, t: c[0] })));
        const m = match(words); m.hits.forEach(i => add(words, i, m.len, { t: words[i].t }));
      } else if (src === "comments") {
        tv.comments.forEach(c => { const words = wordsOf(c[0]), m = match(words); m.hits.forEach(i => add(words, i, m.len, { likes: c[1] })); });
      } else {
        M.notes.filter(n => n.video === k).forEach(n => { const words = wordsOf(noteText(n)), m = match(words); m.hits.forEach(i => add(words, i, m.len, { t: n.t, note: n })); });
      }
    });
    const vids = new Set(hits.map(h => h.v.key)), byPlat = {};
    hits.forEach(h => { byPlat[h.v.platform || "?"] = (byPlat[h.v.platform || "?"] || 0) + 1; });
    const shown = hits.slice(0, 500);
    $a("#anChart").innerHTML = `<p style="margin:0 0 8px;font-size:13px"><b>${hits.length}</b> hit${hits.length === 1 ? "" : "s"} in <b>${vids.size}</b> video${vids.size === 1 ? "" : "s"}${Object.keys(byPlat).length ? " &middot; " + Object.entries(byPlat).map(([p, n]) => `${esc(p)} ${n}`).join(" &middot; ") : ""}${A.kwicScope ? ` &middot; only ${esc(A.kwicScope.label)}` : ""} <span style="color:var(--muted)">(${src === "notes" ? "notes by " + esc(coderLabel(M.coder)) : "all " + M.vids.length + " videos under the filters, coded or not"})</span></p>` +
      (hits.length ? `<table class="an-kwic"><tbody>${shown.map((h, i) => `<tr data-i="${i}" class="${h.t != null ? "go" : ""}"><td class="l">${esc(h.left)}</td><td class="k">${esc(h.kw)}</td><td class="r">${esc(h.right)}</td>
        <td class="src"><b>${esc((h.v.title || h.v.key).slice(0, 48))}</b><br>@${esc(h.v.creator)} &middot; ${esc(h.v.platform)}${h.t != null ? " &middot; " + fmtT(h.t) : ""}${h.likes != null ? " &middot; " + h.likes + " likes" : ""}${h.note ? " &middot; " + esc(h.note.coder) : ""}</td></tr>`).join("")}</tbody></table>` +
        (hits.length > 500 ? `<p class="an-empty">Showing the first 500.</p>` : "") : `<p class="an-empty">No matches.</p>`);
    const tb = $a(".an-kwic");
    if (tb) tb.onclick = e => { const tr = e.target.closest("tr.go"); if (tr) { const h = shown[+tr.dataset.i]; openVideoAt(h.v.key, h.t); } };
    foot(`Matching ignores capitals and punctuation.${src === "comments" ? " Comments have no timestamps, so they can't jump to a moment." : ""}`,
      { name: `kwic_${A.o.kwic.replace(/\W+/g, "_")}_${src}.csv`, head: ["video", "creator", "platform", "time_sec", "left", "keyword", "right", "likes"], rows: hits.map(h => [h.v.key, h.v.creator, h.v.platform, h.t ?? "", h.left, h.kw, h.right, h.likes ?? ""]) });
  }

  /* ---------------- 9. words by code ---------------- */
  function viewCodeWords() {
    const all = M.tree;
    if (!all.some(c => c.id === A.o.cwCode)) A.o.cwCode = (all.find(c => c.depth > 0) || all[0] || {}).id || "";
    const code = M.byId[A.o.cwCode];
    setHead("Words by code", `Which words are spoken around the moments coded with a code, compared with the rest of the transcripts? It shows the vocabulary a code tends to capture: useful for sharpening its definition, finding uncoded moments that sound similar (click a word), and checking that a code isn't too vague (no distinctive words). Uses ${esc(coderLabel(M.coder))}'s coding.`);
    $a("#anCtrl").innerHTML = `<label>Code<select data-o="cwCode">${all.map(c => `<option value="${c.id}" ${c.id === A.o.cwCode ? "selected" : ""}>${" ".repeat(c.depth)}${esc(c.name)}</option>`).join("")}</select></label>` +
      seg2("cwWin", [[5, "5 s"], [10, "10 s"], [20, "20 s"]], "Transcript after each moment") + textOpts();
    bindCtrl();
    if (!code || !M.coded.length) return noCoded();
    const W = +A.o.cwWin, inside = [], outside = [], moments = notesWith(code.id);
    const winByVideo = {}; moments.forEach(n => (winByVideo[n.video] = winByVideo[n.video] || []).push([n.t - 1, n.t + W]));
    let covered = 0;
    M.coded.forEach(v => { const cues = (A.text[v.key] || {}).cues || [], wins = winByVideo[v.key] || [];
      cues.forEach(c => (wins.some(([a, b]) => c[0] >= a && c[0] <= b) ? inside : outside).push(c[1])); });
    moments.forEach(n => { const cues = (A.text[n.video] || {}).cues || []; if (cues.some(c => c[0] >= n.t - 1 && c[0] <= n.t + W)) covered++; });
    if (!inside.length) { $a("#anChart").innerHTML = `<p class="an-empty">None of the ${moments.length} moments coded "${esc(code.name)}" have transcript text nearby (their videos may have no captions).</p>`; return; }
    const cnt = texts => { const c = new Map(); let n = 0; texts.forEach(t => termsOf(t).forEach(w => { c.set(w, (c.get(w) || 0) + 1); n++; })); return { c, n }; };
    const lo = logOdds(cnt(inside), cnt(outside)), top = lo.filter(r => r.z > 0).sort((a, b) => b.z - a.z).slice(0, 25);
    const maxV = Math.max(2.5, ...top.map(r => r.z));
    $a("#anChart").innerHTML = `<p style="margin:0 0 8px;font-size:13px">${codeLabel({ ...code, depth: 0 })}<span style="color:var(--muted)">${moments.length} coded moments, ${covered} with transcript text within ${W} s &middot; compared with the rest of the transcripts of the ${M.coded.length} coded videos</span></p>
      <div class="an-words one">${wordList(`Words around "${esc(code.name)}" moments`, top, r => r.z, maxV, colorOf(code), true)}</div>`;
    const box = $a(".an-words");
    box.onclick = e => { const b = e.target.closest("[data-w]"); if (b) { A.o.src = "transcripts"; toKwic(b.dataset.w, null); } };
    bindTips(box, el => { const r = top.find(x => x.w === el.dataset.tip); return `<b>${esc(r.w)}</b><br>${r.ya} times near "${esc(code.name)}" moments &middot; ${r.yb} elsewhere<br><span class="m">log-odds z = ${num(r.z, 2)} &middot; click to find every use</span>`; });
    foot(`Numbers: times near coded moments &middot; elsewhere. A moment's text is the transcript from 1 s before the note to ${W} s after. ${rollNote()} With few moments, treat these words as leads to read, not findings.`,
      { name: `words_by_code_${code.name.replace(/\W+/g, "_")}.csv`, head: ["term", "near_code", "elsewhere", "log_odds_z"], rows: lo.sort((a, b) => b.z - a.z).map(r => [r.w, r.ya, r.yb, r.z.toFixed(3)]) });
  }

  window.Analyze = { open, render, _debug: () => ({ A, M }) };   // _debug: read-only access for checks and tests
})();
