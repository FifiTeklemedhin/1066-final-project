// Tests for web/analysis_core.js (run: node --test tests/js). Hand-worked values where possible.
const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../../web/analysis_core.js");
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);

test("Cohen's kappa matches hand-worked values", () => {
  const k = C.cohenKappa(20, 5, 10, 15);            // n=50, po=.70, pe=(25*30+25*20)/2500=.50 -> kappa=.40
  near(k.po, 0.7); near(k.pe, 0.5); near(k.k, 0.4);
  assert.ok(k.lo < 0.4 && k.hi > 0.4 && k.lo >= -1 && k.hi <= 1, "interval brackets kappa");
  near(C.cohenKappa(7, 0, 0, 3).k, 1);               // perfect agreement
  const f = C.cohenKappa(9, 0, 1, 0);               // 90% agreement but kappa 0: agreement no better than chance
  near(f.po, 0.9); near(f.k, 0);
  assert.equal(C.cohenKappa(10, 0, 0, 0).k, null, "no variation -> undefined");
  assert.equal(C.cohenKappa(0, 0, 0, 0).n, 0);
  assert.ok(C.cohenKappa(0, 5, 5, 0).k < 0, "systematic disagreement is negative");
});

test("roll-up adds ancestors only when on", () => {
  const byId = { a: { ancestors: [] }, b: { ancestors: ["a"] }, c: { ancestors: ["b", "a"] } };
  assert.deepEqual([...C.effectiveCodes(["c"], byId, true)].sort(), ["a", "b", "c"]);
  assert.deepEqual([...C.effectiveCodes(["c"], byId, false)], ["c"]);
});

test("pair counts and Jaccard", () => {
  const units = [new Set(["x", "y"]), new Set(["x", "y", "z"]), new Set(["x"]), new Set(["z"])];
  const { freq, both } = C.pairCounts(units, ["x", "y", "z"], (i, j) => (i === 1 && j === 2) || (i === 2 && j === 1));
  assert.deepEqual(freq, [3, 2, 2]);
  assert.deepEqual(both[0][1], [0, 1]);              // x and y together in units 0 and 1
  assert.deepEqual(both[0][2], [1]);
  assert.equal(both[1][2], null, "skipped pair");
  assert.equal(both[0][0], null, "a code with itself");
  near(C.jaccard(2, 3, 2), 2 / 3);
  near(C.jaccard(0, 0, 0), 0);
});

test("tokenizing and terms", () => {
  assert.deepEqual(C.tokenize("Voter ID’s RIGGED!"), ["voter", "id", "rigged"]);
  assert.deepEqual(C.terms("they rigged the voter id rules", { phrases: false }), ["rigged", "voter", "rules"]);
  assert.ok(C.terms("they rigged the voter id rules", { phrases: true }).includes("voter id"));
  assert.ok(C.terms("we said they lie", { dropPronouns: false }).includes("they"));
  assert.ok(!C.terms("we said they lie", { dropPronouns: true }).includes("they"));
});

test("log-odds points the right way and respects the minimum count", () => {
  const A = C.countTerms([["fraud", "fraud", "fraud", "fraud", "ballot"], ["fraud", "ballot"]]);
  const B = C.countTerms([["ballot", "ballot", "ballot", "ballot", "access"], ["access", "access", "fraud"]]);
  const lo = Object.fromEntries(C.logOdds(A, B).map(r => [r.w, r]));
  assert.ok(lo.fraud.z > 0, "fraud is typical of A");
  assert.ok(lo.ballot.z < 0, "ballot is typical of B");
  assert.equal(lo.fraud.ya, 5); assert.equal(lo.fraud.yb, 1);
  assert.ok(!("rare" in lo));
  const swapped = Object.fromEntries(C.logOdds(B, A).map(r => [r.w, r]));
  near(swapped.fraud.z, -lo.fraud.z, 1e-9);
});

test("TF-IDF favors words concentrated in one group", () => {
  const r = C.tfidf([["border", "wall", "border"], ["border", "wall"]], [["ballot", "id"], ["ballot", "mail"]]);
  const a = r.a.sort((x, y) => y.s - x.s).map(x => x.w), b = r.b.map(x => x.w);
  assert.equal(a[0], "border");
  assert.ok(b.includes("ballot") && !b.includes("id"), "words seen once are below the minimum");
});
