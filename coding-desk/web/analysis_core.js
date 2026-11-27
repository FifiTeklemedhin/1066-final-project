/* Coding Desk: the analysis math, kept free of the page so it can be tested (tests/js/analysis_core.test.js).
   Used by analyze.js in the browser (window.AnalysisCore) and by Node tests (require). */
(function (root) {
  "use strict";

  /* ---------- codes ---------- */
  // The codes a note counts toward: the ones ticked, plus their ancestors when roll-up is on (Settings: "Count a
  // sub-code toward its parent code"). byId[id].ancestors lists a code's parents, nearest first.
  function effectiveCodes(codes, byId, rollup) {
    const s = new Set(codes);
    if (rollup) codes.forEach(id => ((byId[id] || {}).ancestors || []).forEach(a => s.add(a)));
    return s;
  }

  /* ---------- intercoder agreement ---------- */
  // Cohen's kappa for one code from a 2x2 table: a = both coders used it, b = only coder 1, c = only coder 2, d = neither.
  // k is null when there's no variation (pe = 1). The interval uses Cohen's (1960) approximate standard error.
  function cohenKappa(a, b, c, d) {
    const n = a + b + c + d;
    if (!n) return { n: 0, po: null, pe: null, k: null, se: null, lo: null, hi: null };
    const po = (a + d) / n, pe = ((a + b) * (a + c) + (c + d) * (b + d)) / (n * n);
    if (pe >= 1) return { n, po, pe, k: null, se: null, lo: null, hi: null };
    const k = (po - pe) / (1 - pe), se = Math.sqrt(po * (1 - po) / (n * (1 - pe) * (1 - pe)));
    return { n, po, pe, k, se, lo: Math.max(-1, k - 1.96 * se), hi: Math.min(1, k + 1.96 * se) };
  }

  /* ---------- co-occurrence ---------- */
  // units: one Set of code ids per note (or per video); ids: the codes to compare; skip(i, j): pairs to leave out
  // (a code with itself, or with its own sub-codes under roll-up). Returns how many units have each code (freq), and
  // for each pair the indices of the units that have both (null for skipped pairs). One pass over the units.
  function pairCounts(units, ids, skip) {
    const idx = new Map(ids.map((id, i) => [id, i])), freq = ids.map(() => 0);
    const both = ids.map((_, i) => ids.map((__, j) => (skip && skip(i, j)) || i === j ? null : []));
    units.forEach((set, u) => {
      const here = [];
      set.forEach(id => { const i = idx.get(id); if (i !== undefined) here.push(i); });
      here.forEach(i => { freq[i]++; });
      for (let x = 0; x < here.length; x++) for (let y = 0; y < here.length; y++) {
        const cell = both[here[x]][here[y]]; if (x !== y && cell) cell.push(u);
      }
    });
    return { freq, both };
  }
  const jaccard = (k, fa, fb) => (fa + fb - k ? k / (fa + fb - k) : 0);

  /* ---------- text ---------- */
  const STOP = new Set(("a about above after again against all almost also am an and any are aren't as at be because been before being below between both but by can can't cannot could couldn't did didn't do does doesn't doing don't down during each either else even ever every few for from further get gets getting go goes going gonna got gotta had hadn't has hasn't have haven't having he he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll i'm i've if in into is isn't it it'd it'll it's its itself just know let let's like lot many may me might more most much must mustn't my myself need no nor not now of off oh ok okay on once one only or other ought our ours ourselves out over own really right said same say says see shan't she she'd she'll she's should shouldn't so some something still such sure than that that's the their theirs then there there's these thing things think this those though through to too uh um under until up upon use very wanna want was wasn't way well went were weren't what what's when when's where where's whether which while who who's whom whose why why's will with won't would wouldn't yeah yes yet you you'd you'll you're you've your yours yourself yourselves don didn doesn isn wasn aren weren couldn wouldn shouldn ve ll re im dont thats youre theyre").split(" "));
  const PRON = new Set("we they us them our their ours theirs ourselves themselves we're they're we've they've we'll they'll".split(" "));
  // lowercase words; curly apostrophes straightened; possessive 's dropped
  const tokenize = t => (String(t).toLowerCase().replace(/[‘’]/g, "'").match(/[a-z0-9][a-z0-9']*/g) || [])
    .map(w => w.replace(/'s$/, "").replace(/^'+|'+$/g, ""));
  function isStop(w, dropPronouns) { return STOP.has(w) || (dropPronouns && PRON.has(w)) || w.length < 2 || /^\d+$/.test(w); }
  // content words (3+ letters) and, optionally, two-word phrases of content words ("voter id")
  function terms(text, opts) {
    const o = Object.assign({ phrases: true, dropPronouns: true }, opts || {}), t = tokenize(text), out = [];
    for (let i = 0; i < t.length; i++) {
      if (!isStop(t[i], o.dropPronouns) && t[i].length > 2) out.push(t[i]);
      if (o.phrases && i + 1 < t.length && !isStop(t[i], o.dropPronouns) && !isStop(t[i + 1], o.dropPronouns)) out.push(t[i] + " " + t[i + 1]);
    }
    return out;
  }
  function countTerms(termLists) { const c = new Map(); let n = 0; termLists.forEach(l => l.forEach(w => { c.set(w, (c.get(w) || 0) + 1); n++; })); return { c, n }; }
  // Weighted log-odds with an informative Dirichlet prior (Monroe, Colaresi & Quinn 2008), prior = pooled counts.
  // z > 0: more typical of group A. Terms seen fewer than minCount times in total are left out.
  function logOdds(A1, B1, minCount) {
    const min = minCount == null ? 3 : minCount, prior = new Map();
    A1.c.forEach((v, w) => prior.set(w, v)); B1.c.forEach((v, w) => prior.set(w, (prior.get(w) || 0) + v));
    const a0 = A1.n + B1.n, out = [];
    prior.forEach((a, w) => {
      if (a < min) return;
      const ya = A1.c.get(w) || 0, yb = B1.c.get(w) || 0;
      const d = Math.log((ya + a) / (A1.n + a0 - ya - a)) - Math.log((yb + a) / (B1.n + a0 - yb - a));
      out.push({ w, ya, yb, z: d / Math.sqrt(1 / (ya + a) + 1 / (yb + a)) });
    });
    return out;
  }
  // TF-IDF where each document is one video's term list; a group's score for a term = mean tf-idf over its documents.
  function tfidf(docsA, docsB, minCount) {
    const min = minCount == null ? 2 : minCount, all = [...docsA, ...docsB], df = new Map();
    const docs = all.map(t => { const c = new Map(); t.forEach(w => c.set(w, (c.get(w) || 0) + 1)); c.forEach((_, w) => df.set(w, (df.get(w) || 0) + 1)); return { c, n: t.length }; });
    const N = all.length, score = ds => { const s = new Map(); ds.forEach(d => { if (!d.n) return; d.c.forEach((v, w) => s.set(w, (s.get(w) || 0) + v / d.n * Math.log(N / df.get(w)))); });
      s.forEach((v, w) => s.set(w, v / Math.max(1, ds.length))); return s; };
    const dA = docs.slice(0, docsA.length), dB = docs.slice(docsA.length);
    const cnt = ds => { const c = new Map(); ds.forEach(d => d.c.forEach((v, w) => c.set(w, (c.get(w) || 0) + v))); return c; };
    const sa = score(dA), sb = score(dB), ca = cnt(dA), cb = cnt(dB);
    return { a: [...sa].filter(([w]) => (ca.get(w) || 0) >= min).map(([w, v]) => ({ w, s: v, ya: ca.get(w) || 0, yb: cb.get(w) || 0 })),
             b: [...sb].filter(([w]) => (cb.get(w) || 0) >= min).map(([w, v]) => ({ w, s: v, ya: ca.get(w) || 0, yb: cb.get(w) || 0 })) };
  }

  const API = { effectiveCodes, cohenKappa, pairCounts, jaccard, tokenize, terms, countTerms, logOdds, tfidf, STOP, PRON };
  if (typeof module !== "undefined" && module.exports) module.exports = API;
  else root.AnalysisCore = API;
})(typeof window !== "undefined" ? window : globalThis);
