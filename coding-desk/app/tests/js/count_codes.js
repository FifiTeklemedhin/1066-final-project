// Used by tests/test_analysis_js.py: count notes per code from an /api/analysis payload, the way the Analyze tab does.
// Usage: node count_codes.js payload.json  ->  {"code_id": count, ...}
const fs = require("fs");
const C = require("../../web/analysis_core.js");
const d = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const byId = Object.fromEntries(d.codes.map(c => [c.id, c]));
const counts = Object.fromEntries(d.codes.map(c => [c.id, 0]));
d.notes.forEach(n => C.effectiveCodes(n.codes, byId, d.rollup).forEach(id => { if (id in counts) counts[id]++; }));
process.stdout.write(JSON.stringify(counts));
