/* Coding Desk: guided tour for first-time users.
   One feature at a time: everything else dims, the feature gets a pulsing outline and a short bubble with an arrow.
   Steps marked `click` wait for the person to click the highlighted thing (learning by doing); the rest use Next.
   Opens by itself the first time; the ? button in the header replays it. Add ?tour=1 to the URL to force it.
   Uses globals from the main page: $, setMode, S. */
(function () {
  "use strict";
  const STEPS = [
    { title: "Welcome to Coding Desk", text: "Collect videos, code them, see patterns.<br>A one-minute tour.", center: true },
    { el: "#modeCollect", title: "1 · Collect", text: () => canCollect() ? "Get videos from TikTok or YouTube." : "Get videos from TikTok or YouTube.<br><b>Not set up yet</b> on this computer: the Collect tab says how. Coding works anyway.", click: true, act: "Click Collect" },
    { el: "#collect .tabs", title: "Pick a platform", text: "TikTok or YouTube.", before: () => setMode("collect") },
    { el: () => document.querySelector('#collect [data-form]:not([hidden]) textarea'), title: "Paste links", text: "One per line: videos, profiles, playlists.", before: () => setMode("collect") },
    { el: "#cGo", title: "Press Start", text: () => canCollect() ? "Videos save to your computer." : "Videos save to your computer.<br>(Greyed out until collecting is set up.)", before: () => setMode("collect"), pos: "top" },
    { el: "#modeCode", title: "2 · Code", text: "Watch and take notes.", click: true, act: "Click Code" },
    { el: "#lib", title: "Pick a video", text: "Your collected videos.", click: ".vid", act: "Click any video", before: () => setMode("code"), pos: "right" },
    { el: "#stage .screen", title: "Play it", text: "<kbd>Space</kbd> plays and pauses.", before: () => setMode("code"), pos: "right" },
    { el: "#note", title: "See something?", text: "Press <kbd>N</kbd> or just type.<br>The time is saved for you.", before: () => setMode("code"), pos: "right" },
    { el: () => document.querySelector("#codeSearch").closest(".picker"), title: "Tag it with codes", text: "Search, or <kbd>▸</kbd> to open sub-codes.", before: () => setMode("code"), pos: "right" },
    { el: "#bSave", title: "Save", text: "<kbd>Enter</kbd> works too.", before: () => setMode("code"), pos: "top" },
    { el: "#right", title: "Your notes", text: "Click a time to jump back to it.", before: () => setMode("code"), pos: "left" },
    { el: "#btnSettings", title: "Your codes", text: "Settings > Annotations: create and nest them there.", before: () => setMode("code") },
    { el: "#modeAnalyze", title: "3 · Analyze", text: "See patterns across videos.", click: true, act: "Click Analyze" },
    { el: "#analyze .an-nav", title: "Pick a chart", text: "Click any number to read the moments behind it.", before: () => setMode("analyze"), pos: "right" },
    { el: "#dlMenu", title: "Export", text: "Spreadsheets for Excel, R or Stata." },
    { el: "#btnTour", title: "That's it!", text: "Replay the tour anytime.", last: true },
  ];
  const DONE_KEY = "cd_tour_done";
  // is the downloader installed? (the Collect tab is disabled without it; coding still works)
  const canCollect = () => { try { return Object.values(((S.info || {}).collect || {}).platforms || {}).some(Boolean); } catch (e) { return true; } };
  let i = -1, dir = 1, cur = null, block, ring, tip, busy = false;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const find = st => (typeof st.el === "function" ? st.el() : document.querySelector(st.el));
  const shown = el => { if (!el) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const remember = () => { try { localStorage.setItem(DONE_KEY, "1"); } catch (e) {} };

  function build() {
    block = document.createElement("div"); block.className = "tour-block";
    ring = document.createElement("div"); ring.className = "tour-ring";
    tip = document.createElement("div"); tip.className = "tour-tip"; tip.setAttribute("role", "dialog"); tip.setAttribute("aria-live", "polite");
    document.body.append(block, ring, tip);
    block.addEventListener("click", () => { tip.animate([{ transform: tip.classList.contains("center") ? "translate(-50%,-50%) scale(1.04)" : "scale(1.04)" }, { transform: tip.classList.contains("center") ? "translate(-50%,-50%)" : "none" }], { duration: 180 }); });
    tip.addEventListener("click", e => { const b = e.target.closest("[data-a]"); if (!b) return;
      ({ next: () => go(i + 1, 1), back: () => go(i - 1, -1), skip: () => end(), done: () => end() })[b.dataset.a](); });
    addEventListener("resize", place); document.addEventListener("scroll", place, true);
    document.addEventListener("keydown", onKey, true);
    document.addEventListener("click", onClick, true);
  }
  function onKey(e) {
    if (!tip) return;
    if (e.key === "Escape") { e.stopPropagation(); end(); }
    else if (e.key === "ArrowRight" && !isTyping(e)) { e.preventDefault(); e.stopPropagation(); if (!STEPS[i].click) go(i + 1, 1); }
    else if (e.key === "ArrowLeft" && !isTyping(e)) { e.preventDefault(); e.stopPropagation(); if (i > 1) go(i - 1, -1); }
  }
  const isTyping = e => /^(input|textarea|select)$/i.test(e.target.tagName || "");
  function onClick(e) {                                  // click-to-continue steps: let the app handle the click, then move on
    const st = STEPS[i]; if (!tip || !st || !st.click || !cur || busy) return;
    const hit = typeof st.click === "string" ? e.target.closest(st.click) : e.target.closest("*");
    if (hit && cur.contains(hit)) { busy = true; setTimeout(() => { busy = false; go(i + 1, 1); }, 380); }
  }

  async function go(n, d) {
    dir = d || 1;
    if (n < 0) n = 0;
    if (n >= STEPS.length) return end();
    i = n; const st = STEPS[i];
    if (st.before) st.before();
    cur = null;
    if (!st.center) {
      let el = null;
      for (let k = 0; k < 25 && !shown(el); k++) { el = find(st); if (!shown(el)) await sleep(80); }   // wait for the view to render
      if (!shown(el)) return go(i + dir, dir);          // feature not on screen (e.g. no videos yet): skip it
      cur = el;
      el.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    render(); place();
  }

  function render() {
    const st = STEPS[i], real = STEPS.length - 1, k = i;   // the welcome step isn't counted
    tip.className = "tour-tip" + (st.center ? " center" : "");
    const dots = Array.from({ length: real }, (_, j) => `<i class="${j === k - 1 ? "on" : ""}"></i>`).join("");
    const btns = st.center ? `<button type="button" class="skip" data-a="skip">Not now</button><button type="button" class="pri" data-a="next">Start tour</button>`
      : st.last ? `<button type="button" data-a="back">Back</button><button type="button" class="pri" data-a="done">Done</button>`
      : `<button type="button" class="skip" data-a="skip">Skip tour</button>${k > 1 ? `<button type="button" data-a="back">Back</button>` : ""}<button type="button" class="${st.click ? "" : "pri"}" data-a="next">Next</button>`;
    tip.innerHTML = `${st.center ? `<div class="big">\u{1F3AC}</div>` : ""}<div class="tt">${st.title}</div><p class="tx">${typeof st.text === "function" ? st.text() : st.text}</p>${st.act ? `<p class="do">${st.act}</p>` : ""}
      <div class="tour-bar"><span class="dots" aria-label="Step ${k} of ${real}">${dots}</span>${btns}</div>${st.center ? "" : `<div class="tour-arrow"></div>`}`;
    const pri = tip.querySelector(".pri"); if (pri) setTimeout(() => pri.focus({ preventScroll: true }), 50);
  }

  function place() {
    if (!tip) return;
    const st = STEPS[i];
    if (!cur) { block.style.clipPath = "none"; ring.style.display = "none"; return; }
    const r = cur.getBoundingClientRect(), pad = 6;
    const x1 = Math.max(0, r.left - pad), y1 = Math.max(0, r.top - pad), x2 = Math.min(innerWidth, r.right + pad), y2 = Math.min(innerHeight, r.bottom + pad);
    // dim everything except a hole over the feature (the hole stays clickable)
    block.style.clipPath = `polygon(evenodd, 0 0, 100% 0, 100% 100%, 0 100%, 0 0, ${x1}px ${y1}px, ${x1}px ${y2}px, ${x2}px ${y2}px, ${x2}px ${y1}px, ${x1}px ${y1}px)`;
    Object.assign(ring.style, { display: "block", left: x1 + "px", top: y1 + "px", width: (x2 - x1) + "px", height: (y2 - y1) + "px" });
    // bubble: on the preferred side if it fits, else wherever there is room
    const tw = tip.offsetWidth, th = tip.offsetHeight, gap = 16, m = 12;
    const room = { bottom: innerHeight - y2, top: y1, right: innerWidth - x2, left: x1 };
    const fits = { bottom: room.bottom > th + gap + m, top: room.top > th + gap + m, right: room.right > tw + gap + m, left: room.left > tw + gap + m };
    const side = (st.pos && fits[st.pos]) ? st.pos : ["bottom", "top", "right", "left"].find(s => fits[s]) || "bottom";
    let left, top;
    if (side === "bottom" || side === "top") { left = Math.min(Math.max(m, (x1 + x2) / 2 - tw / 2), innerWidth - tw - m); top = side === "bottom" ? y2 + gap : y1 - gap - th; }
    else { top = Math.min(Math.max(m, (y1 + y2) / 2 - th / 2), innerHeight - th - m); left = side === "right" ? x2 + gap : x1 - gap - tw; }
    top = Math.min(Math.max(m, top), innerHeight - th - m);
    tip.style.left = left + "px"; tip.style.top = top + "px";
    const a = tip.querySelector(".tour-arrow"); if (!a) return;
    const cx = Math.min(Math.max(14, (x1 + x2) / 2 - left - 7), tw - 28), cy = Math.min(Math.max(14, (y1 + y2) / 2 - top - 7), th - 28);
    Object.assign(a.style, side === "bottom" ? { top: "-7px", left: cx + "px", bottom: "", right: "" } : side === "top" ? { bottom: "-7px", left: cx + "px", top: "", right: "" }
      : side === "right" ? { left: "-7px", top: cy + "px", right: "", bottom: "" } : { right: "-7px", top: cy + "px", left: "", bottom: "" });
  }

  function end() {
    remember();
    removeEventListener("resize", place); document.removeEventListener("scroll", place, true);
    document.removeEventListener("keydown", onKey, true); document.removeEventListener("click", onClick, true);
    [block, ring, tip].forEach(x => x && x.remove()); block = ring = tip = null; cur = null; i = -1;
  }
  function start() { if (tip) end(); build(); go(0, 1); }

  // first visit: start once the page (and any first-run setup dialog) is out of the way
  async function auto() {
    let seen = false; try { seen = !!localStorage.getItem(DONE_KEY); } catch (e) {}
    const forced = /[?&]tour=1\b/.test(location.search);
    if (seen && !forced) return;
    for (let k = 0; k < 600; k++) {                      // up to 5 minutes for the welcome / setup dialog
      await sleep(500);
      const ready = typeof S !== "undefined" && S.settings && S.settings.setup_done !== undefined;   // the app has loaded its state
      if (ready && !document.querySelector("dialog[open]")) break;
    }
    if (!document.querySelector("dialog[open]")) start();
  }
  window.Tour = { start, end };
  const btn = document.getElementById("btnTour"); if (btn) btn.onclick = start;
  auto();
})();
